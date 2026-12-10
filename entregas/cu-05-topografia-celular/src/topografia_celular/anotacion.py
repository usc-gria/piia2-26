"""Punto de entrada conservado para el comando existente."""

from .microsam.anotacion2d import abrir, ejecutar, guardar_propuesta, preparar, principal

__all__ = ["abrir", "ejecutar", "guardar_propuesta", "preparar", "principal"]


if __name__ == "__main__":
    principal()
