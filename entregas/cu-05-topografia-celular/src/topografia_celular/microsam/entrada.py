"""Preparar señal TIFF directa para μSAM sin exigir un lote Cellpose previo."""

from pathlib import Path
import json
import re
import xml.etree.ElementTree as ET

import numpy as np
import tifffile

from ..datos.archivos import guardar_json, huella, verificar
from ..datos.preprocesado import mascara_exclusion, proponer_exclusion
from .preparacion import modelo_preparacion
from .sesiones import resumir_nucleos


def nombre_pila(carpeta: Path) -> str:
    """Aplicar la identificación de 7 µm confirmada por el usuario el 23/11/2026."""
    nombres = {"8 um surcos raw": "7 um surcos raw", "8 um surcos raw 2": "7 um surcos raw 2"}
    return nombres.get(carpeta.name, carpeta.name)


def describir(carpeta: Path, senal: str = "ch00") -> tuple[dict, list[tuple[int, Path]]]:
    """Validar la secuencia elegida y conservar el fluoróforo declarado, sin renombrarlo."""
    if senal not in ("ch00", "azul-overlay"):
        raise ValueError("Señal esperada: ch00 o azul-overlay.")
    xmls = list(carpeta.rglob("*.xml"))
    numericos = [p for p in xmls if not p.name.endswith("_Properties.xml")]
    propiedades = [p for p in xmls if p.name.endswith("_Properties.xml")]
    if len(numericos) != 1 or len(propiedades) != 1:
        raise ValueError("Se requiere un par de XML Leica por pila.")
    ET.parse(propiedades[0])
    raiz = ET.parse(numericos[0]).getroot()
    dimensiones = {d.get("DimID"): d for d in raiz.iter("DimensionDescription")}
    forma, espaciado = [], []
    for eje in ("3", "2", "1"):
        d = dimensiones.get(eje)
        if d is None or d.get("Unit") != "m":
            raise ValueError("Se requieren las dimensiones Z/Y/X calibradas en metros.")
        n = int(d.get("NumberOfElements", "0"))
        if n < 2:
            raise ValueError("El anotador 3D requiere al menos dos elementos por eje.")
        paso = float(d.get("Length", "nan")) * 1e6 / (n - 1)
        if not np.isfinite(paso) or paso <= 0:
            raise ValueError("Calibración física inválida.")
        forma.append(n)
        espaciado.append(paso)
    canales = []
    for canal in raiz.iter("ChannelDescription"):
        valores = {p.findtext("Key"): p.findtext("Value") for p in canal.findall("ChannelProperty")}
        canales.append({"tag": canal.get("ChannelTag"), "grupo": valores.get("ChannelGroup"),
                        "fluoroforo": valores.get("DyeName"), "lut": canal.get("LUTName")})
    sufijo = r"ch00(?:_SV)?" if senal == "ch00" else "overlay"
    patron = re.compile(rf"_z(\d+)_{sufijo}\.tif$", re.IGNORECASE)
    planos = sorted((int(m[1]), p) for p in carpeta.glob("*.tif") if (m := patron.search(p.name)))
    if [z for z, _ in planos] != list(range(forma[0])):
        raise ValueError(f"La señal {senal} no contiene exactamente Z=0..{forma[0]-1}; "
                         "si solo hay overlays, indica --senal azul-overlay.")
    for _, ruta in planos:
        with tifffile.TiffFile(ruta) as tif:
            pagina = tif.pages[0]
            valido = (pagina.shape == tuple(forma[1:]) if senal == "ch00" else
                      pagina.shape == (*forma[1:], 3) and pagina.photometric.name == "RGB")
            if len(tif.pages) != 1 or not valido or pagina.dtype != np.dtype("uint8"):
                raise ValueError(f"Se esperaba TIFF uint8 {'monocromo' if senal == 'ch00' else 'RGB'}: {ruta.name}")
    return {"forma_zyx": forma, "espaciado_um_zyx": espaciado,
            "origen_um_zyx": [0., 0., 0.], "canales_xml": canales,
            "xmls": numericos + propiedades}, planos


def preparar(carpeta: Path, destino: Path, senal: str = "ch00", z: int | None = None,
             modelo: str | None = None) -> dict:
    """Conservar señal nativa, exclusión y huellas; reutilizar solo entradas idénticas."""
    carpeta, destino = carpeta.resolve(), destino.resolve()
    if destino.is_relative_to(carpeta) or carpeta.is_relative_to(destino):
        raise ValueError("La preparación debe quedar separada de los originales.")
    descripcion, planos = describir(carpeta, senal)
    if z is not None and z not in range(descripcion["forma_zyx"][0]):
        raise ValueError(f"El corte Z={z} no pertenece a esta pila.")
    fuentes = {str(p.relative_to(carpeta)): huella(p) for p in
               [*descripcion.pop("xmls"), *(p for _, p in planos)]}
    informe = {"version": 2, "metodo": "microsam_interactivo_3d",
               "modelo": modelo_preparacion(destino, modelo),
               "pila": nombre_pila(carpeta), "entrada": str(carpeta), "origen_entrada": "tiff_directo",
               "archivo_senal": "senal.tif", "senal": senal, "huellas_originales": fuentes,
               **descripcion, "z_originales": [z for z, _ in planos], "paso_xy": 1,
               "resolucion": "nativa", "seleccion_nucleos": True,
               "estado_revision": "pendiente", "incorporado_a_v1": False,
               "medida_patron_um": None, "estado_medida_patron": "pendiente_confirmacion",
               "identidad_senal": "Conservar fluoróforo XML; identidad nuclear pendiente de confirmación.",
               "referencia_coordenadas": "Origen relativo al campo, sin coordenadas de platina."}
    manifiesto = destino / "version-2.json"
    if manifiesto.exists():
        anterior = json.loads(manifiesto.read_text())
        if any(anterior.get(k) != v for k, v in informe.items()):
            raise ValueError("La preparación existente procede de otras entradas, señal o modelo; usa otra salida.")
        verificar(destino, anterior["archivos"])
        return anterior
    if destino.exists() and any(destino.iterdir()):
        raise ValueError("La salida contiene otros archivos; elige una carpeta nueva.")
    roi = proponer_exclusion(planos, tuple(descripcion["forma_zyx"][1:])) if senal == "azul-overlay" else None
    exclusion = mascara_exclusion(tuple(descripcion["forma_zyx"][1:]), roi, 1)
    volumen = np.empty(descripcion["forma_zyx"], dtype=np.uint8)
    for indice, ruta in planos:
        imagen = tifffile.imread(ruta)
        volumen[indice] = imagen[..., 2] if senal == "azul-overlay" else imagen
        volumen[indice, exclusion] = 0
    if not volumen.any():
        raise ValueError("La señal elegida está vacía.")
    destino.mkdir(parents=True, exist_ok=True)
    tifffile.imwrite(destino / "senal.tif", volumen, photometric="minisblack", metadata={"axes": "ZYX"})
    tifffile.imwrite(destino / "exclusion.tif", exclusion.astype(np.uint8), photometric="minisblack")
    informe.update(roi_excluida_y0y1x0x1=roi,
                   z_referencia=int(volumen.mean(axis=(1, 2)).argmax()),
                   archivos={p: huella(destino / p) for p in ("senal.tif", "exclusion.tif")})
    guardar_json(manifiesto, informe)
    resumir_nucleos(destino)
    return informe
