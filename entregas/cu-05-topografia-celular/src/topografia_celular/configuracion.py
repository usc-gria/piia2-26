"""Configuración compartida por la interfaz y el procesamiento."""

from dataclasses import dataclass
from pathlib import Path


PROYECTO = Path(__file__).resolve().parents[2]
DATOS = PROYECTO / "data"
SALIDAS = PROYECTO / "output"
TEMPORALES = PROYECTO / "tmp"
CACHE_MODELOS = TEMPORALES / "modelos" / "cellpose"

ROI = tuple[int, int, int, int]

# Tipo celular de cada serie (carpeta de `output/datos/`). Cada tipo tiene un
# único ancho de surco, así que tipo celular y ancho van confundidos: la
# comparación válida es surco frente a control dentro de cada serie, nunca
# entre series. Fuentes: artículo de referencia (hMSC en G10/G80, ATCC
# PCS-500-012) y nombres de las adquisiciones (RAW con iNOS, HDF con α-SMA y YAP).
TIPOS_CELULARES = {
    "7-um": "macrófago murino RAW 264.7",
    "10-um": "célula madre mesenquimal humana (hMSC)",
    "30-um": "fibroblasto dérmico humano (HDF)",
}


def segmentacion_conservada(salidas: Path, ruta: Path) -> Path:
    """Localizar un resultado anterior aunque se haya movido a descartados."""
    ruta = ruta.absolute()
    salidas = salidas.absolute()
    if not ruta.exists() and ruta.is_relative_to(salidas / "segmentacion"):
        archivada = salidas / "descartados" / ruta.relative_to(salidas)
        if archivada.exists():
            return archivada
    return ruta


@dataclass(frozen=True)
class Configuracion:
    datos: Path = DATOS
    paso_xy: int = 2
    z_inicio: int = 0
    z_fin: int | None = None
    modelo: str = "cpsam_v2"
    diametro: float | None = None
    umbral_probabilidad: float = 1.1
    umbral_flujo: float = 0.4
    normalizacion: str = "global"
    area_minima_um2: float = 5.0
    roi: ROI | None = None
    sin_exclusion: bool = False
    permitir_cpu: bool = False
