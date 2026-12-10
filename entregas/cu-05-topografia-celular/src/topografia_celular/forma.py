"""Punto de entrada conservado para el comando existente."""

from .medicion.forma import aproximar, contradicciones, ejecutar, principal

__all__ = ["aproximar", "contradicciones", "ejecutar", "principal"]


if __name__ == "__main__":
    principal()
