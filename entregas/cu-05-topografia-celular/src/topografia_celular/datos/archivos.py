"""Huellas y escritura de manifiestos compartidas por los dos flujos."""

import hashlib
import json
from pathlib import Path


def huella(ruta: Path) -> str:
    resumen = hashlib.sha256()
    with ruta.open("rb") as archivo:
        for bloque in iter(lambda: archivo.read(1024 * 1024), b""):
            resumen.update(bloque)
    return resumen.hexdigest()


def ruta_local(raiz: Path, nombre: str) -> Path:
    ruta = (raiz / nombre).resolve()
    if not ruta.is_relative_to(raiz.resolve()):
        raise ValueError(f"Ruta fuera de la carpeta esperada: {nombre}")
    return ruta


def verificar(carpeta: Path, archivos: dict) -> None:
    """Rechazar entradas o guardados que ya no coinciden con su procedencia."""
    for nombre, resumen in archivos.items():
        ruta = ruta_local(carpeta, nombre)
        if not ruta.is_file() or huella(ruta) != resumen:
            raise ValueError(f"El archivo falta o ha cambiado: {ruta}")


def guardar_json(ruta: Path, valor: dict | list) -> None:
    """Sustituir el registro completo para no dejar JSON truncado al interrumpir."""
    temporal = ruta.with_suffix(ruta.suffix + ".tmp")
    temporal.write_text(json.dumps(valor, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                         encoding="utf-8")
    temporal.replace(ruta)
