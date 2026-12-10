"""Punto de entrada conservado para el comando existente."""

from .cellpose.postproceso import ejecutar, principal, procesar_3d

__all__ = ["ejecutar", "principal", "procesar_3d"]


if __name__ == "__main__":
    principal()
