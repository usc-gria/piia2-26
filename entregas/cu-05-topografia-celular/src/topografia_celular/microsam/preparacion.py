"""Prepara la referencia Cellpose para μSAM y gestiona la caché de embeddings."""

import json
from pathlib import Path

import numpy as np
import tifffile

from ..cellpose.revision import cargar_pila
from ..configuracion import SALIDAS, segmentacion_conservada
from ..datos.archivos import guardar_json, huella, ruta_local, verificar
from ..datos.entrada import leer_plano_dapi
from ..datos.preprocesado import mascara_exclusion


MODELOS = ("vit_b_lm", "vit_l_lm")


def modelo_preparacion(destino: Path, modelo: str | None = None) -> str:
    """Conservar el modelo de una sesión al retomarla sin una elección explícita."""
    manifiesto = destino / "version-2.json"
    if modelo is None:
        modelo = json.loads(manifiesto.read_text())["modelo"] if manifiesto.exists() else "vit_b_lm"
    if modelo not in MODELOS:
        raise ValueError(f"Modelo esperado: {', '.join(MODELOS)}.")
    return modelo


def preparar(entrada: Path, datos: Path, destino: Path, nativa: bool = False,
             modelo: str | None = None, *, seleccion_nucleos: bool = False) -> dict:
    """Preparar el volumen sin modificar el lote de referencia ni sus vistas."""
    resultado = cargar_pila(entrada, datos)
    origen = resultado.procedencia
    paso = 1 if nativa else origen["paso_xy"]
    exclusion = resultado.exclusion
    referencia = resultado.etiquetas
    espaciado = origen["spacing_mascara_um_zyx"]
    if nativa:
        ny, nx = origen["forma_nativa_zyx"][1:]
        exclusion = mascara_exclusion((ny, nx), origen["roi_excluida_px_nativos_y0y1x0x1"], 1)
        espaciado = [origen["spacing_nativo_um_xyz"][eje] for eje in ("Z", "Y", "X")]
        # Esta copia solo permite comparar con V1 en la misma rejilla. Repetir
        # etiquetas no recupera detalle ni equivale a una nueva segmentación.
        referencia = np.repeat(np.repeat(referencia, origen["paso_xy"], axis=1),
                               origen["paso_xy"], axis=2)[:, :ny, :nx]
        referencia[:, exclusion] = 0
    informe = {
        "version": 2, "metodo": "microsam_interactivo_3d", "modelo": modelo_preparacion(destino, modelo),
        "pila": origen["pila"], "entrada": str(entrada.resolve()),
        "sha256_procedencia": huella(entrada / "procedencia.json"),
        "huellas_mascaras_v1": resultado.informe["huellas_mascaras"],
        "forma_zyx": list(referencia.shape),
        "espaciado_um_zyx": espaciado,
        "origen_um_zyx": origen["origen_mascara_um_zyx"],
        "z_originales": [r["z_original"] for r in origen["planos"]],
        "paso_xy": paso, "parametros_cellpose_v1": origen["parametros_cellpose"],
        "estado_revision": "pendiente", "incorporado_a_v1": False,
    }
    if nativa:
        informe.update(resolucion="nativa", paso_xy_cellpose_v1=origen["paso_xy"],
                       referencia_v1="Etiquetas repetidas por vecino próximo para comparar; sin detalle nuevo.")
    if seleccion_nucleos:
        informe["seleccion_nucleos"] = True
    manifiesto = destino / "version-2.json"
    if manifiesto.exists():
        anterior = json.loads(manifiesto.read_text())
        comparable = {k: v for k, v in anterior.items() if k != "archivos"}
        # Las revisiones conservan la huella del manifiesto original.
        entrada_anterior = segmentacion_conservada(SALIDAS, Path(comparable["entrada"]))
        if entrada_anterior.resolve() == entrada.resolve():
            comparable["entrada"] = str(entrada.resolve())
        if seleccion_nucleos:
            # Las primeras sesiones G10 se guardaron por núcleo antes de registrar este modo.
            comparable.setdefault("seleccion_nucleos", True)
        if comparable != informe:
            raise ValueError("La versión 2 existente procede de otros datos; usa otra carpeta.")
        verificar(destino, anterior["archivos"])
        return anterior
    if destino.exists() and any(destino.iterdir()):
        raise ValueError("La salida contiene otros archivos; usa una carpeta nueva para la versión 2.")

    imagenes = []
    for registro in origen["planos"]:
        imagen, _ = leer_plano_dapi(ruta_local(datos, registro["archivo_entrada"]))
        imagen = imagen[::paso, ::paso].copy()
        imagen[exclusion] = 0
        imagenes.append(imagen)
    destino.mkdir(parents=True, exist_ok=True)
    for nombre, contenido in (("dapi.tif", np.stack(imagenes)),
                              ("cellpose-v1.tif", referencia),
                              ("exclusion.tif", exclusion.astype(np.uint8))):
        tifffile.imwrite(destino / nombre, contenido, photometric="minisblack",
                         metadata={"axes": "ZYX" if contenido.ndim == 3 else "YX"})
    informe["archivos"] = {nombre: huella(destino / nombre)
                           for nombre in ("dapi.tif", "cellpose-v1.tif", "exclusion.tif")}
    guardar_json(manifiesto, informe)
    return informe


def revisar_cache(ruta: Path) -> Path | None:
    """Apartar embeddings incompletos sin tocar máscaras ni sesiones guardadas."""
    if not ruta.exists():
        return None
    # μSAM 1.8.14 intenta concatenar un lote vacío al saltar un corte ya
    # calculado de una caché parcial. No modificar la dependencia: conservar
    # esa caché aparte y recalcular hasta que escriba su firma de finalización.
    atributos = {}
    try:
        if (ruta / "zarr.json").is_file():
            atributos = json.loads((ruta / "zarr.json").read_text()).get("attributes", {})
        elif (ruta / ".zattrs").is_file():
            atributos = json.loads((ruta / ".zattrs").read_text())
    except json.JSONDecodeError:
        pass
    if (atributos.get("input_size") and atributos.get("original_size")
            and atributos.get("data_signature")):
        return None

    archivo = ruta.parent / "incompletas"
    archivo.mkdir(exist_ok=True)
    numero = 1
    while (archivo / f"embeddings-{numero:03d}.zarr").exists():
        numero += 1
    destino = archivo / f"embeddings-{numero:03d}.zarr"
    ruta.rename(destino)
    return destino
