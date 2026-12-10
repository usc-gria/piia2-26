"""Actualizar la comparación RAW y HDF con tramos de 7 µm en Z."""

import argparse
import csv
from collections import defaultdict
from pathlib import Path
from shutil import copyfile
from statistics import median
from tempfile import TemporaryDirectory

import numpy as np

from ..configuracion import PROYECTO, SALIDAS


SERIES = (
    (7, "RAW", "volumen-tramos-7um.csv"),
    (30, "HDF", "volumen-tramos-serie-30um.csv"),
)
CONDICIONES = ("controles", "surcos")
PROFUNDIDAD_UM = 7
COLORES = {"controles": "#245B84", "surcos": "#AA4A24"}
TEXTO = "#14283C"
SECUNDARIO = "#445970"
REJILLA = "#DEE5EC"
DPI = 200


def resumir_serie(ruta: Path, anchura: int, serie: str) -> tuple[dict, list[dict], dict]:
    """Resumir por pila y dar el mismo peso a cada imagen de una condición."""
    pilas = defaultdict(list)
    with ruta.open(newline="", encoding="utf-8") as archivo:
        for fila in csv.DictReader(archivo):
            if float(fila["profundidad_um"]) != PROFUNDIDAD_UM:
                raise ValueError(f"La tabla {ruta} contiene un espesor distinto de 7 µm.")
            pilas[fila["condicion"], fila["pila"]].append(fila)

    adquisiciones = []
    mediciones = defaultdict(list)
    resumen = {"anchura_surco_um": anchura, "serie": serie, "profundidad_z_um": PROFUNDIDAD_UM}
    for condicion in CONDICIONES:
        for (tipo, pila), filas in sorted(pilas.items()):
            if tipo != condicion:
                continue
            medibles = [fila for fila in filas
                        if fila["revision"] == "admitida" and fila["estado"] == "medido"]
            volumenes = [float(fila["volumen_tramo_um3"]) for fila in medibles]
            cambios = [float(fila["cambio_max_desplazamiento_pct"]) for fila in medibles
                       if fila["cambio_max_desplazamiento_pct"]]
            adquisiciones.append({
                "serie": f"{anchura} µm · {serie}", "condicion": condicion, "pila": pila,
                "n_guardados": len(filas), "n_medibles": len(volumenes),
                "mediana_um3": round(median(volumenes), 2) if volumenes else "",
                "min_um3": round(min(volumenes), 2) if volumenes else "",
                "max_um3": round(max(volumenes), 2) if volumenes else "",
                "n_desplazamiento_bilateral": sum(bool(fila["volumen_z_menos_1_um3"]
                                                       and fila["volumen_z_mas_1_um3"])
                                                   for fila in medibles),
                "max_cambio_pct": round(max(cambios), 2) if cambios else "",
            })
            if volumenes:
                mediciones[condicion].append(volumenes)
        imagenes = mediciones[condicion]
        if not imagenes:
            raise ValueError(f"Faltan volúmenes admitidos de {condicion} para {serie}.")
        resumen[f"n_imagenes_{condicion}"] = len(imagenes)
        resumen[f"n_nucleos_{condicion}"] = sum(map(len, imagenes))
        resumen[f"mediana_por_imagen_{condicion}_um3"] = median(median(v) for v in imagenes)
    control = resumen["mediana_por_imagen_controles_um3"]
    surcos = resumen["mediana_por_imagen_surcos_um3"]
    resumen["diferencia_surcos_vs_control_pct"] = 100 * (surcos / control - 1)
    return resumen, adquisiciones, mediciones


def guardar_tabla(ruta: Path, filas: list[dict]) -> None:
    with ruta.open("w", newline="", encoding="utf-8") as archivo:
        tabla = csv.DictWriter(archivo, fieldnames=list(filas[0]))
        tabla.writeheader()
        tabla.writerows(filas)


def cifra(valor: float, decimales: int = 0) -> str:
    return f"{valor:,.{decimales}f}".replace(",", " ").replace(".", ",").replace("-", "−")


def preparar_eje(eje) -> None:
    eje.grid(axis="y", color=REJILLA, linewidth=.85)
    eje.set_axisbelow(True)
    eje.spines[["top", "right"]].set_visible(False)
    eje.spines[["bottom", "left"]].set_color("#A5B1BE")
    eje.tick_params(axis="both", colors=SECUNDARIO, labelsize=12, length=0, pad=8)
    eje.yaxis.set_major_formatter(lambda valor, _: cifra(valor))


def dibujar(ruta: Path, comparaciones: list[tuple[dict, dict]]) -> None:
    """Mostrar los núcleos individuales y la mediana agrupada por imagen."""
    import matplotlib.pyplot as plt
    from matplotlib.lines import Line2D

    figura, paneles = plt.subplots(1, 2, figsize=(12.8, 7.2))
    figura.subplots_adjust(left=.10, right=.965, bottom=.24, top=.73, wspace=.23)
    figura.text(.055, .93, "Volumen del tramo nuclear en control y surcos",
                fontsize=25, color=TEXTO, weight="bold", va="top")
    figura.text(.055, .857, "Ventana de 7 µm en Z · comparaciones dentro de cada serie",
                fontsize=15, color=SECUNDARIO, va="top")
    figura.supylabel("Volumen del tramo (µm³)", x=.034, y=.49, color=TEXTO, fontsize=14)
    rng = np.random.default_rng(7)
    for eje, (resumen, mediciones) in zip(paneles, comparaciones, strict=True):
        cambio = cifra(resumen["diferencia_surcos_vs_control_pct"], 1)
        eje.set_title(f'{resumen["serie"]} · surcos de {resumen["anchura_surco_um"]} µm',
                      loc="left", fontsize=17, color=TEXTO, weight="bold", pad=27)
        eje.text(0, 1.035, f"{cambio} % frente al control", transform=eje.transAxes,
                 color=COLORES["surcos"], fontsize=13, weight="bold")
        preparar_eje(eje)
        etiquetas = []
        for x, condicion in enumerate(CONDICIONES):
            grupos = mediciones[condicion]
            if len(grupos) == 1:
                offsets = [0]
            else:
                offsets = np.linspace(-.105, .105, len(grupos))
            for i, (valores, offset) in enumerate(zip(grupos, offsets, strict=True)):
                dispersion = rng.permutation(np.linspace(-.068, .068, len(valores))) if len(valores) > 1 else 0
                eje.scatter(x + offset + dispersion, valores,
                            marker=("o", "D")[i % 2], s=56, alpha=.86,
                            color=COLORES[condicion], edgecolors="white", linewidths=.65, zorder=3)
            central = resumen[f"mediana_por_imagen_{condicion}_um3"]
            eje.hlines(central, x - .25, x + .25, color=TEXTO, linewidth=2.6, zorder=2)
            cantidad = "1 imagen" if len(grupos) == 1 else f"{len(grupos)} imágenes"
            etiquetas.append(f"{condicion.capitalize()}\n{cantidad} · {sum(map(len, grupos))} núcleos")
        eje.set_xticks((0, 1), etiquetas)
        eje.set_xlim(-.5, 1.5)
        eje.set_ylim(bottom=0)
    figura.legend(handles=[
        Line2D([], [], color=SECUNDARIO, marker="o", linestyle="", label="Núcleo de la primera imagen"),
        Line2D([], [], color=SECUNDARIO, marker="D", linestyle="", label="Núcleo de la segunda imagen"),
        Line2D([], [], color=TEXTO, linewidth=2.6, label="Mediana de las medianas por imagen"),
    ], frameon=False, fontsize=11, labelcolor=TEXTO, ncols=3,
        loc="lower center", bbox_to_anchor=(.5, .091))
    figura.text(.5, .065, "Escala vertical propia en cada panel · resultados descriptivos",
                ha="center", color=SECUNDARIO, fontsize=11)
    figura.savefig(ruta, dpi=DPI)
    plt.close(figura)


def dibujar_ampliacion_hdf(ruta: Path, tabla: Path) -> None:
    """Representar los dos recuentos documentados de la misma imagen de surcos."""
    import matplotlib.pyplot as plt
    from matplotlib.ticker import MaxNLocator

    with tabla.open(newline="", encoding="utf-8") as archivo:
        recuentos = {fila["momento"]: fila for fila in csv.DictReader(archivo)}
    inicial, ampliado = recuentos["Antes"], recuentos["Ahora"]
    filas = (inicial, ampliado)

    figura, eje = plt.subplots(figsize=(12.8, 7.2))
    figura.subplots_adjust(left=.115, right=.95, bottom=.235, top=.76)
    titulo = (f"HDF · De {inicial['n_nucleos_surcos']} a "
              f"{ampliado['n_nucleos_surcos']} núcleos en la misma imagen")
    figura.text(.055, .93, titulo,
                fontsize=25, color=TEXTO, weight="bold", va="top")
    subtitulo = (f"Surcos de {ampliado['anchura_surco_um']} µm · "
                 f"ventana de {ampliado['profundidad_z_um']} µm en Z")
    figura.text(.055, .857, subtitulo,
                fontsize=15, color=SECUNDARIO, va="top")
    preparar_eje(eje)
    eje.set_ylabel("Volumen del tramo (µm³)", color=TEXTO, fontsize=14, labelpad=15)
    eje.yaxis.set_major_locator(MaxNLocator(nbins=5, steps=[1, 2, 2.5, 5, 10]))
    eje.set_xticks(
        (0, 1), [f"{nombre}\n{fila['n_nucleos_surcos']} núcleos de surcos"
                 for nombre, fila in zip(("Recuento inicial", "Recuento ampliado"), filas, strict=True)]
    )
    eje.set_xlim(-.36, 1.36)
    for condicion in CONDICIONES:
        color = COLORES[condicion]
        volumenes = [float(fila[f"mediana_por_imagen_{condicion}_um3"]) for fila in filas]
        control = condicion == "controles"
        eje.plot((0, 1), volumenes, color=color, linewidth=2, marker="D" if control else "o",
                 markersize=9, linestyle="--" if control else "-", zorder=3)
        for x, (volumen, fila) in enumerate(zip(volumenes, filas, strict=True)):
            eje.annotate(f"{cifra(volumen, 1)}", (x, volumen), xytext=(0, 13),
                         textcoords="offset points", ha="center", color=color, fontsize=15,
                         weight="bold")
            if not control:
                diferencia = cifra(float(fila["diferencia_surcos_vs_control_pct"]), 1)
                eje.annotate(f"{diferencia} % frente al control", (x, volumen), xytext=(0, -26),
                             textcoords="offset points", ha="center", color=TEXTO, fontsize=12)
    eje.margins(y=.27)
    figura.text(.5, .105,
                f"Control · {ampliado['n_imagenes_controles']} imágenes y "
                f"{ampliado['n_nucleos_controles']} núcleos en ambos recuentos",
                color=COLORES["controles"], ha="center", fontsize=12)
    figura.text(.5, .065, "Cada condición se resume con la mediana de las medianas por imagen",
                color=SECUNDARIO, ha="center", fontsize=11)
    figura.savefig(ruta, dpi=DPI)
    plt.close(figura)


def principal() -> None:
    interfaz = argparse.ArgumentParser(description=__doc__)
    interfaz.add_argument("--tramos", type=Path, default=SALIDAS / "datos" / "tramos",
                          help="Carpeta con las tablas de tramos RAW y HDF ya exportadas.")
    interfaz.add_argument("--presentacion", action="store_true",
                          help="Exportar las dos figuras finales a presentacion/figuras/resultados.")
    opciones = interfaz.parse_args()
    carpeta = opciones.tramos
    adquisiciones = []
    comparaciones = []
    for anchura, serie, nombre in SERIES:
        resumen, detalle, mediciones = resumir_serie(carpeta / nombre, anchura, serie)
        adquisiciones.extend(detalle)
        comparaciones.append((resumen, mediciones))
    with TemporaryDirectory(dir=carpeta) as temporal:
        raiz = Path(temporal)
        guardar_tabla(raiz / "resumen-por-adquisicion.csv", adquisiciones)
        guardar_tabla(raiz / "resumen-controles-y-surcos-7um-z.csv", [r for r, _ in comparaciones])
        dibujar(raiz / "comparacion-volumen-tramos.png", comparaciones)
        for archivo in raiz.iterdir():
            archivo.replace(carpeta / archivo.name)
    print(f"Comparación RAW y HDF actualizada en {carpeta.resolve()}")
    if opciones.presentacion:
        destino = PROYECTO / "presentacion" / "figuras" / "resultados"
        destino.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=destino) as temporal:
            raiz = Path(temporal)
            copyfile(carpeta / "comparacion-volumen-tramos.png",
                     raiz / "volumen-raw-hdf.png")
            dibujar_ampliacion_hdf(raiz / "ampliacion-recuento-hdf.png",
                                  carpeta / "comparacion-hdf-antes-y-despues.csv")
            for archivo in raiz.iterdir():
                archivo.replace(destino / archivo.name)
        print(f"Figuras de presentación actualizadas en {destino}")


if __name__ == "__main__":
    principal()
