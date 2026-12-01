"""Progreso de segmentación a partir de las etapas efectivas de Cellpose."""

from contextlib import contextmanager
import logging
import os
import sys
from threading import get_ident


VARIABLE_PROGRESO = "TOPOGRAFIA_PROGRESO_EN_LINEAS"


class SalidaPorLineas:
    """Terminar cada actualización para que otro proceso pueda leerla al instante."""

    def write(self, texto: str) -> None:
        linea = texto.strip("\r\n")
        if linea:
            sys.stderr.write(linea + "\n")

    def flush(self) -> None:
        sys.stderr.flush()


def salida_progreso() -> SalidaPorLineas | None:
    return SalidaPorLineas() if os.environ.get(VARIABLE_PROGRESO) == "1" else None


@contextmanager
def barra_segmentacion(nombre: str, mostrar: bool):
    """Contar tres orientaciones, el cálculo de máscaras y el guardado."""
    if not mostrar:
        yield lambda paso, etapa: None
        return

    from tqdm import tqdm

    logger = logging.getLogger("cellpose.core")
    nivel = logger.level
    hilo = get_ident()
    pasos = {"YX": 0, "ZY": 1, "ZX": 2}
    formato = "{desc}: {percentage:3.0f}%|{bar}| {n_fmt}/{total_fmt} [{elapsed}{postfix}]"
    with tqdm(total=5, desc=nombre, dynamic_ncols=True, bar_format=formato, file=salida_progreso()) as barra:
        def actualizar(paso, etapa):
            barra.set_postfix_str(etapa, refresh=False)
            if paso <= barra.n or not barra.update(paso - barra.n):
                barra.refresh()

        class Orientaciones(logging.Handler):
            def emit(self, registro):
                # Cellpose 4.2.1.1 anuncia el inicio de cada red ortogonal.
                partes = registro.getMessage().split(maxsplit=2)
                if registro.thread != hilo or len(partes) < 2 or partes[0] != "running":
                    return
                orientacion = partes[1].rstrip(":")
                if orientacion in pasos:
                    actualizar(pasos[orientacion], f"inferencia {orientacion}")

        eventos = Orientaciones()
        logger.addHandler(eventos)
        logger.setLevel(logging.INFO)
        try:
            actualizar(0, "cargando modelo")
            yield actualizar
        finally:
            logger.removeHandler(eventos)
            logger.setLevel(nivel)
            eventos.close()
