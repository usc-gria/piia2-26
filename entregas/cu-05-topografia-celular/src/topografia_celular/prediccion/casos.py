"""Exportar las medianas por imagen desde las tablas de tramos revisados."""

import argparse
import csv
from pathlib import Path, PurePosixPath
import re
from statistics import median

from ..configuracion import SALIDAS, TIPOS_CELULARES
from ..datos.archivos import guardar_json
from .few_shot import positivo


SERIES = (
    ("7-um", 7, "raw-7um", "volumen-tramos-7um.csv"),
    ("10-um", 10, "g10-10um", "volumen-tramos-10um-profundidad-2p5um.csv"),
    ("30-um", 30, "hdf-30um", "volumen-tramos-serie-30um.csv"),
)
CARPETAS_BASE = {
    "7-um": {"control raw", "7 um surcos raw"},
    "10-um": {"canales g10"},
    "30-um": {"control 30 um HDF", "30 um HDF"},
}


def grupo_por_carpeta(pila: str, carpeta_serie: str) -> str | None:
    """Leer el grupo del nombre de la pila y asignar 1 a las carpetas base conocidas."""
    numero = re.search(r" (\d+)(?: raw)?$", pila, flags=re.IGNORECASE)
    if numero:
        return numero.group(1)
    if pila in CARPETAS_BASE.get(carpeta_serie, ()):
        return "1"
    return None


def resumir_serie(ruta: Path, carpeta_serie: str, serie_um: int, bloque: str) -> list[dict]:
    """Agrupar por carpeta de la pila y tomar solo volúmenes admitidos y medibles."""
    imagenes = {}
    with ruta.open(encoding="utf-8", newline="") as archivo:
        for fila in csv.DictReader(archivo):
            propuesta = PurePosixPath(fila["propuesta"])
            condicion = fila["condicion"]
            if (len(propuesta.parts) != 5 or propuesta.parts[0] != condicion
                    or propuesta.parts[2] != "nucleos" or condicion not in ("controles", "surcos")):
                raise ValueError(f"No se puede identificar la pila de {propuesta} en {ruta}.")
            imagen = str(PurePosixPath(carpeta_serie) / propuesta.parents[2])
            imagenes.setdefault(imagen, []).append(fila)

    casos = []
    for imagen, filas in sorted(imagenes.items()):
        pila = filas[0]["pila"]
        condicion = filas[0]["condicion"]
        profundidad = float(filas[0]["profundidad_um"])
        if not positivo(profundidad) or any(
            fila["pila"] != pila or float(fila["profundidad_um"]) != profundidad for fila in filas
        ):
            raise ValueError(f"Hay descriptores o profundidades incompatibles para {imagen}.")

        identificadores = [int(fila["id_nucleo"]) for fila in filas]
        if len(set(identificadores)) != len(identificadores):
            raise ValueError(f"Hay un núcleo repetido en {imagen}.")

        nucleos = []
        for fila, identificador in zip(filas, identificadores):
            if fila["revision"] != "admitida" or fila["estado"] != "medido":
                continue
            volumen = float(fila["volumen_tramo_um3"])
            if not positivo(volumen):
                raise ValueError(f"Volumen inválido en {imagen}, núcleo {identificador}.")
            nucleos.append({
                "id_nucleo": identificador,
                "propuesta": str(PurePosixPath(carpeta_serie) / fila["propuesta"]),
                "sha256_mascara": fila["sha256_mascara"],
                "volumen_tramo_um3": volumen,
            })
        if not nucleos:
            continue

        # El número de carpeta identifica el grupo dentro del bloque. Cada
        # captura conserva su propia mediana y su condición.
        casos.append({
            "id_muestra": imagen,
            "pila": pila,
            "grupo": grupo_por_carpeta(pila, carpeta_serie),
            "bloque": bloque,
            "tipo_celular": TIPOS_CELULARES[carpeta_serie],
            "serie_um": serie_um,
            "condicion": condicion,
            "patron": {
                "tipo": "surcos" if condicion == "surcos" else "liso",
                "dimension": "anchura" if condicion == "surcos" else None,
                "medida_um": serie_um if condicion == "surcos" else None,
            },
            "profundidad_um": profundidad,
            "volumen_tramo_um3": median(nucleo["volumen_tramo_um3"] for nucleo in nucleos),
            "n_nucleos": len(nucleos),
            "n_nucleos_en_tabla": len(filas),
            "csv_origen": ruta.name,
            "nucleos": nucleos,
        })
    return casos


def principal() -> None:
    interfaz = argparse.ArgumentParser(description=__doc__)
    interfaz.add_argument("--tramos", type=Path, default=SALIDAS / "datos" / "tramos",
                          help="Carpeta que contiene los tres CSV de volúmenes por núcleo.")
    interfaz.add_argument("--salida", type=Path,
                          default=SALIDAS / "datos" / "few-shot" / "casos-por-imagen.json")
    opciones = interfaz.parse_args()
    casos = []
    for carpeta, serie_um, bloque, nombre in SERIES:
        casos.extend(resumir_serie(opciones.tramos / nombre, carpeta, serie_um, bloque))
    opciones.salida.parent.mkdir(parents=True, exist_ok=True)
    guardar_json(opciones.salida, {
        "unidad_caso": "imagen",
        "clave_grupo": ["bloque", "grupo"],
        "resumen": "mediana_del_volumen_de_tramo_por_imagen",
        "casos": casos,
    })
    print(f"{len(casos)} casos por imagen exportados a {opciones.salida.resolve()}")


if __name__ == "__main__":
    principal()
