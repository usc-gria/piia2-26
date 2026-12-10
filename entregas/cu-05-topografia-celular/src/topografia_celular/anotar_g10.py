"""Punto de entrada conservado para el comando existente."""

from .microsam.anotar_g10 import actualizar_indice, anotar_pila, ejecutar, principal

__all__ = ["actualizar_indice", "anotar_pila", "ejecutar", "principal"]


if __name__ == "__main__":
    principal()
