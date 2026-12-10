"""Punto de entrada conservado para la anotación 3D con μSAM."""

from .datos.archivos import verificar
from .microsam.anotacion3d import ejecutar, principal
from .microsam.interfaz import abrir
from .microsam.preparacion import modelo_preparacion, preparar, revisar_cache
from .microsam.sesiones import (
    ErrorAdmision, carpeta_nucleo, guardar, importar_corte, iniciar, leer_guardado,
    recuperar, resumir_nucleos, siguiente_nucleo, vista,
)

__all__ = [
    "ErrorAdmision", "abrir", "carpeta_nucleo", "ejecutar", "guardar", "importar_corte",
    "iniciar", "leer_guardado", "modelo_preparacion", "preparar", "principal",
    "recuperar", "resumir_nucleos", "revisar_cache", "siguiente_nucleo", "verificar", "vista",
]


if __name__ == "__main__":
    principal()
