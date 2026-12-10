"""Punto de entrada conservado para el comando existente."""

from .medicion.tramos import ejecutar, filas_serie, intervalo_fiable, medir_tramo, principal

__all__ = ["ejecutar", "filas_serie", "intervalo_fiable", "medir_tramo", "principal"]


if __name__ == "__main__":
    principal()
