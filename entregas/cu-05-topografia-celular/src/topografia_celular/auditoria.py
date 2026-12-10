"""Punto de entrada conservado para el comando existente."""

from .datos.auditoria import auditar, auditar_pila, principal

__all__ = ["auditar", "auditar_pila", "principal"]


if __name__ == "__main__":
    principal()
