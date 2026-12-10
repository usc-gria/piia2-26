"""Piloto interactivo de μSAM sobre un corte, sin sustituir la segmentación original."""

import argparse
from importlib import metadata
import json
import os
from pathlib import Path

import numpy as np
import tifffile

from ..cellpose.revision import cargar_pila
from ..configuracion import DATOS, SALIDAS, TEMPORALES, segmentacion_conservada
from ..datos.archivos import guardar_json, huella, ruta_local
from ..datos.entrada import leer_plano_dapi
from .interfaz import alternar


def preparar(entrada: Path, datos: Path, z: int, destino: Path) -> dict:
    """Preparar señal y máscara de comparación en una carpeta de ensayo reutilizable."""
    resultado = cargar_pila(entrada, datos)
    procedencia = resultado.procedencia
    registro = next((r for r in procedencia["planos"] if r["z_original"] == z), None)
    if registro is None:
        raise ValueError(f"El plano Z={z} no pertenece a la pila.")
    ruta_imagen = ruta_local(datos, registro["archivo_entrada"])
    ruta_mascara = ruta_local(entrada, registro["archivo_mascara"])
    informe = {
        "estado": "ensayo_pendiente", "pila": procedencia["pila"], "z_original": z,
        "imagen_origen": str(ruta_imagen), "sha256_imagen": huella(ruta_imagen),
        "mascara_origen": str(ruta_mascara), "sha256_mascara": huella(ruta_mascara),
        "espaciado_um_yx": procedencia["spacing_mascara_um_yx"],
        "paso_xy": procedencia["paso_xy"], "modelo": "vit_b_lm",
        "parametros_cellpose": procedencia["parametros_cellpose"],
        "estado_revision": "pendiente", "incorporado_al_lote": False,
    }
    if (destino / "ensayo.json").exists():
        anterior = json.loads((destino / "ensayo.json").read_text())
        comparable = {k: v for k, v in anterior.items() if k != "hashes_ensayo"}
        for campo in ("imagen_origen", "mascara_origen"):
            if Path(comparable[campo]).resolve() == Path(informe[campo]).resolve():
                comparable[campo] = informe[campo]
        if comparable != informe:
            raise ValueError("El ensayo existente procede de otros datos; usa otra carpeta.")
        for nombre in ("dapi.tif", "cellpose.tif", "exclusion.tif"):
            if not (destino / nombre).is_file() or huella(destino / nombre) != anterior["hashes_ensayo"][nombre]:
                raise ValueError(f"El ensayo está incompleto o ha cambiado: {nombre}.")
        return anterior
    if destino.exists() and any(destino.iterdir()):
        raise ValueError("La carpeta del ensayo contiene archivos ajenos; usa otra carpeta.")

    imagen, _ = leer_plano_dapi(ruta_imagen)
    imagen = imagen[::procedencia["paso_xy"], ::procedencia["paso_xy"]].copy()
    imagen[resultado.exclusion] = 0
    destino.mkdir(parents=True, exist_ok=True)
    for nombre, contenido in (("dapi.tif", imagen), ("cellpose.tif", tifffile.imread(ruta_mascara)),
                              ("exclusion.tif", resultado.exclusion.astype(np.uint8))):
        tifffile.imwrite(destino / nombre, contenido, photometric="minisblack",
                         metadata={"axes": "YX", "espaciado_um_yx": informe["espaciado_um_yx"]})
    informe["hashes_ensayo"] = {nombre: huella(destino / nombre)
                                for nombre in ("dapi.tif", "cellpose.tif", "exclusion.tif")}
    guardar_json(destino / "ensayo.json", informe)
    return informe


def guardar_propuesta(destino: Path, mascara: np.ndarray, puntos: dict, cajas: list,
                     versiones: dict, pesos: dict | None = None) -> Path:
    """Guardar una propuesta por objeto con sus indicaciones, sin confirmar su exactitud."""
    original = tifffile.imread(destino / "cellpose.tif")
    exclusion = tifffile.imread(destino / "exclusion.tif").astype(bool)
    mascara = np.asarray(mascara)
    if (mascara.shape != original.shape or not np.isin(mascara, (0, 1)).all()
            or not mascara.any()):
        raise ValueError("Segmenta un único objeto antes de guardar la propuesta.")
    if np.any(mascara[exclusion]):
        raise ValueError("La propuesta alcanza la anotación excluida; revisa el contorno.")
    numero = 1
    while (destino / f"propuesta-{numero:03d}.tif").exists() or (destino / f"propuesta-{numero:03d}.json").exists():
        numero += 1
    ruta = destino / f"propuesta-{numero:03d}.tif"
    ensayo = json.loads((destino / "ensayo.json").read_text())
    tifffile.imwrite(ruta, mascara.astype(np.uint32), photometric="minisblack",
                     metadata={"axes": "YX", "espaciado_um_yx": ensayo["espaciado_um_yx"]})
    guardar_json(ruta.with_suffix(".json"), {
        **ensayo, "estado": "propuesta_interactiva_pendiente_revision",
        "archivo_propuesta": ruta.name, "sha256_propuesta": huella(ruta),
        "puntos": puntos, "cajas": cajas, "coordenadas_indicaciones": "YX en píxeles de trabajo",
        "versiones": versiones, "pesos_modelo": pesos, "incorporado_al_lote": False,
    })
    return ruta


def abrir(destino: Path, informe: dict) -> None:
    """Abrir μSAM con la máscara previa como comparación y guardado independiente."""
    os.environ["MICROSAM_CACHEDIR"] = str(TEMPORALES / "modelos" / "micro-sam")
    try:
        import napari
        from napari.utils.notifications import show_info, show_warning
        from magicgui import magicgui
        from micro_sam.sam_annotator import annotator_2d
    except ImportError as error:
        raise RuntimeError(
            f"No se pudo cargar μSAM ({error}). Activa topografia-microsam; "
            "consulta docs/anotacion-microsam.md."
        ) from error

    imagen = tifffile.imread(destino / "dapi.tif")
    # No cargar el original en committed_objects: Commit conserva objetos previos
    # por defecto y puede mantener precisamente la prolongación que queremos quitar.
    visor = annotator_2d(
        imagen, embedding_path=str(destino / "embeddings.zarr"), model_type=informe["modelo"],
        return_viewer=True, prefer_decoder=False,
    )
    visor.title = f"μSAM · {informe['pila']} · Z={informe['z_original']}"
    visor.add_labels(tifffile.imread(destino / "cellpose.tif"),
                     name="Cellpose original (comparación)", opacity=0.35, visible=False)
    for capa in visor.layers:
        capa.scale = tuple(informe["espaciado_um_yx"])
    visor.layers.selection.active = visor.layers["point_prompts"]
    visor.layers["point_prompts"].mode = "add"

    @visor.bind_key("t", overwrite=True)
    @visor.layers["point_prompts"].bind_key("t", overwrite=True)
    def cambiar_tipo(evento):
        alternar(visor.layers["point_prompts"])

    ruta_pesos = TEMPORALES / "modelos" / "micro-sam" / "models" / informe["modelo"]
    pesos = ({"ruta": str(ruta_pesos), "sha256": huella(ruta_pesos)}
             if ruta_pesos.is_file() else None)

    @magicgui(call_button="Guardar propuesta")
    def guardar():
        puntos = visor.layers["point_prompts"]
        formas = visor.layers["prompts"]
        try:
            ruta = guardar_propuesta(
                destino, visor.layers["current_object"].data,
                {"coordenadas": puntos.data.tolist(),
                 "etiquetas": np.asarray(puntos.properties["label"]).tolist()},
                [{"tipo": tipo, "vertices": np.asarray(vertices).tolist()}
                 for tipo, vertices in zip(formas.shape_type, formas.data)],
                {nombre: metadata.version(nombre) for nombre in ("micro_sam", "napari", "torch")},
                pesos=pesos,
            )
            show_info(f"Guardado: {ruta}. El lote original no se ha modificado.")
        except ValueError as error:
            show_warning(str(error))

    visor.window.add_dock_widget(guardar, name="Guardar ensayo", area="right")
    napari.run()


def ejecutar(argumentos: list[str] | None = None) -> int:
    interfaz = argparse.ArgumentParser(description=__doc__)
    interfaz.add_argument("--entrada", type=Path,
                          default=segmentacion_conservada(
                              SALIDAS, SALIDAS / "segmentacion" / "cellpose" / "umbral-1-1" / "canales-g10"))
    interfaz.add_argument("--datos", type=Path, default=DATOS)
    interfaz.add_argument("--z", type=int, default=18)
    interfaz.add_argument("--salida", type=Path)
    interfaz.add_argument("--solo-preparar", action="store_true")
    opciones = interfaz.parse_args(argumentos)
    entrada, datos = opciones.entrada.resolve(), opciones.datos.resolve()
    destino = (opciones.salida.resolve() if opciones.salida else
               TEMPORALES / "experimentos" / "micro-sam" / entrada.name / f"z{opciones.z:03d}")
    if destino.is_relative_to(datos) or destino.is_relative_to(entrada):
        raise ValueError("El ensayo debe estar separado de las imágenes y máscaras de origen.")
    informe = preparar(entrada, datos, opciones.z, destino)
    print(f"Ensayo: {destino}", flush=True)
    if not opciones.solo_preparar:
        abrir(destino, informe)
    return 0


def principal() -> None:
    try:
        raise SystemExit(ejecutar())
    except (ValueError, RuntimeError) as error:
        raise SystemExit(str(error)) from error


if __name__ == "__main__":
    principal()
