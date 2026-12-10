"""Punto de entrada conservado para el comando existente."""

from .cellpose.cli import ejecutar, principal

__all__ = ["ejecutar", "principal"]


if __name__ == "__main__":
    principal()
