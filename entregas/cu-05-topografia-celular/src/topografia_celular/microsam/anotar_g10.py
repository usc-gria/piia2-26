"""Abrir las pilas G10 y sus controles en μSAM, una ventana cada vez."""

import argparse
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from ..configuracion import DATOS, SALIDAS
from .interfaz import abrir
from .preparacion import preparar
from .sesiones import resumir_nucleos


PILAS = {
    "canales-g10": "surcos",
    "canales-g10-2": "surcos",
    "canales-g10-3": "surcos",
    "control-1": "controles",
    "control-2": "controles",
    "control-3": "controles",
}


def actualizar_indice(serie: Path) -> None:
    """Enlazar los índices de pila disponibles y mostrar las que quedan por preparar."""
    secciones = []
    for condicion in ("surcos", "controles"):
        filas = []
        for pila, grupo in PILAS.items():
            if grupo != condicion:
                continue
            nombre = pila.replace("-", " ").replace("g10", "G10")
            enlace = f"{grupo}/{pila}/indice-3d.html"
            if (serie / enlace).is_file():
                filas.append(f'<li><a href="{enlace}">{nombre}</a></li>')
            else:
                filas.append(f"<li>{nombre} · pendiente de preparar</li>")
        secciones.append(f"<h2>{condicion.capitalize()}</h2><ul>{''.join(filas)}</ul>")

    pagina = (
        '<!doctype html>\n<html lang="es"><meta charset="utf-8"><title>Serie G10 de 10 µm</title>\n'
        '<style>body{font:18px system-ui;max-width:760px;margin:50px auto;padding:0 20px;line-height:1.6}'
        'li{margin:12px 0}</style>\n<h1>Serie G10 de 10 µm</h1>\n'
        + "\n".join(secciones)
        + '\n<p><a href="../indice.html">Volver al índice de datos</a></p>\n</html>\n'
    )
    with TemporaryDirectory(dir=serie) as temporal:
        indice = Path(temporal) / "indice.html"
        indice.write_text(pagina, encoding="utf-8")
        indice.replace(serie / "indice.html")


def anotar_pila(pila: str, solo_preparar: bool) -> None:
    entrada = SALIDAS / "descartados/segmentacion/cellpose/umbral-1-1" / pila
    serie = SALIDAS / "datos/10-um"
    destino = serie / PILAS[pila] / pila
    modelo = None if (destino / "version-2.json").is_file() else "vit_l_lm"
    informe = preparar(entrada, DATOS, destino, nativa=True, modelo=modelo, seleccion_nucleos=True)
    if not (destino / "indice-3d.html").is_file():
        resumir_nucleos(destino)
    actualizar_indice(serie)
    cortes = informe["z_originales"]
    z = cortes[len(cortes) // 2]
    print(f"μSAM preparado en {destino} · Z={z}", flush=True)
    if not solo_preparar:
        abrir(destino, informe, z, nucleo=1)


def ejecutar(argumentos: list[str] | None = None) -> int:
    interfaz = argparse.ArgumentParser(description=__doc__)
    interfaz.add_argument("--pila", choices=tuple(PILAS), help="Abrir solo la pila indicada.")
    interfaz.add_argument("--solo-preparar", action="store_true", help="Preparar las pilas sin abrir el visor.")
    opciones = interfaz.parse_args(argumentos)

    if opciones.pila:
        anotar_pila(opciones.pila, opciones.solo_preparar)
    elif opciones.solo_preparar:
        for pila in PILAS:
            anotar_pila(pila, solo_preparar=True)
    else:
        # Cerrar el proceso entre ventanas libera la memoria de Napari y de la GPU.
        for pila in PILAS:
            proceso = subprocess.run([sys.executable, "-m", "topografia_celular.anotar_g10", "--pila", pila])
            if proceso.returncode:
                return proceso.returncode
    return 0


def principal() -> None:
    try:
        raise SystemExit(ejecutar())
    except (OSError, ValueError, RuntimeError, ImportError) as error:
        raise SystemExit(str(error)) from error


if __name__ == "__main__":
    principal()
