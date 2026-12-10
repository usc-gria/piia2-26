"""Punto de entrada conservado para el comando existente."""

from .prediccion.few_shot import demo, preparar_solicitud, principal, validar_respuesta

__all__ = ["demo", "preparar_solicitud", "principal", "validar_respuesta"]


if __name__ == "__main__":
    principal()
