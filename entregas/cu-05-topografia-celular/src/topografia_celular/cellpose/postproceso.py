"""Comprobar un lote guardado, asociar instancias y exportar medidas provisionales."""

import argparse
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

import numpy as np
import tifffile

from ..configuracion import DATOS, SALIDAS
from ..datos.archivos import guardar_json, ruta_local
from .asociacion import asociar
from .medidas import medir
from .revision import cargar_pila, dibujar


COLUMNAS = [
    "pila", "id_objeto", "n_voxeles", "volumen_um3", "eje_a_um", "eje_b_um", "eje_c_um",
    "relacion_ab", "relacion_bc", "centro_z_um", "centro_y_um", "centro_x_um",
    "n_planos", "z_inicial", "z_final", "incidencias", "revision", "admitido_analisis",
]


def guardar_tabla(ruta: Path, filas: list[dict], columnas: list[str]) -> None:
    with ruta.open("w", encoding="utf-8", newline="") as archivo:
        tabla = csv.DictWriter(archivo, fieldnames=columnas)
        tabla.writeheader()
        tabla.writerows(filas)


def procesar_3d(resultado, salida: Path, umbral: float, huecos: int,
                datos: Path | None = None, superficies: bool = False) -> list[dict]:
    procedencia = resultado.procedencia
    asociacion = asociar(resultado.etiquetas, umbral, huecos)
    filas = medir(asociacion, procedencia["spacing_mascara_um_zyx"],
                  procedencia["origen_mascara_um_zyx"], resultado.exclusion)
    inicio = procedencia["rango_z_exclusivo"][0]
    for fila in filas:
        fila["pila"] = procedencia["pila"]
        fila["z_inicial"] += inicio
        fila["z_final"] += inicio
    correspondencias = [
        {"z_original": registro["z"] + inicio, "id_local": registro["id_local"],
         "id_objeto": registro["id_objeto"]} for registro in asociacion.correspondencias
    ]
    eventos = []
    for evento in asociacion.eventos:
        evento = dict(evento)
        evento["z_original"] = evento.pop("z") + inicio
        if "planos_ausentes" in evento:
            evento["planos_ausentes"] = [z + inicio for z in evento["planos_ausentes"]]
        eventos.append(evento)

    tifffile.imwrite(salida / "mascaras-asociadas.tif", asociacion.etiquetas,
                     photometric="minisblack", metadata={
                         "axes": "ZYX", "espaciado_um_zyx": procedencia["spacing_mascara_um_zyx"],
                         "origen_um_zyx": procedencia["origen_mascara_um_zyx"],
                         "estado": "asociacion_automatica_pendiente_revision",
                     })
    guardar_tabla(salida / "medidas.csv", filas, COLUMNAS)
    guardar_tabla(salida / "asociaciones.csv", correspondencias, ["z_original", "id_local", "id_objeto"])
    guardar_json(salida / "asociacion.json", {
        "estado": "pendiente_revision", "metodo": "solapamiento_unico_entre_planos",
        "umbral_solapamiento": umbral, "huecos_maximos": huecos,
        "relleno_de_voxeles": False, "eventos": eventos,
        "calculo_ejes": "Diametros 2*sqrt(5*lambda) de covarianza fisica, incluyendo varianza del voxel.",
        "origen": str(resultado.carpeta.resolve()), "verificacion": resultado.informe,
    })
    if datos is not None:
        dibujar(resultado, asociacion.etiquetas, datos, salida / "revision-3d.png")
    if superficies:
        from ..medicion.superficies import guardar
        guardar(asociacion.etiquetas, procedencia, salida)
    return filas


def ejecutar(argumentos: list[str] | None = None) -> int:
    interfaz = argparse.ArgumentParser(description=__doc__)
    interfaz.add_argument("--entrada", type=Path, required=True, help="Carpeta del lote segmentado.")
    interfaz.add_argument("--datos", type=Path, default=DATOS)
    interfaz.add_argument("--pila", help="Nombre o carpeta de una pila; por defecto se procesan todas.")
    interfaz.add_argument("--salida", type=Path)
    interfaz.add_argument("--umbral", type=float, default=0.25, help="Solapamiento mínimo respecto al área menor.")
    interfaz.add_argument("--huecos", type=int, default=1, help="Planos sin detección que pueden enlazarse sin rellenar.")
    interfaz.add_argument("--solo-comprobar", action="store_true")
    interfaz.add_argument("--figuras", action="store_true", help="Guardar vistas físicas XY/XZ/YZ.")
    interfaz.add_argument("--superficies", action="store_true",
                          help="Guardar superficie 3D interactiva y PNG de las máscaras; requiere [revision].")
    opciones = interfaz.parse_args(argumentos)
    entrada, datos = opciones.entrada.resolve(), opciones.datos.resolve()
    resumen_origen = json.loads((entrada / "resumen.json").read_text())
    if resumen_origen.get("estado") != "completado" or resumen_origen.get("solo_validacion"):
        raise ValueError("La entrada debe ser un lote de segmentación completado, no una validación.")
    if not np.isfinite(opciones.umbral) or not 0 < opciones.umbral <= 1 or opciones.huecos < 0:
        interfaz.error("Se requiere 0 < umbral <= 1 y huecos >= 0.")
    pilas = [p for p in resumen_origen["pilas"] if opciones.pila is None
             or opciones.pila in (p["pila"], p["carpeta"])]
    if not pilas or any(p["estado"] != "completada" for p in pilas):
        raise ValueError("No hay pilas completadas que coincidan con la selección.")
    fecha = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    salida = (opciones.salida.resolve() if opciones.salida else
              SALIDAS / "datos" / "revision-3d" / f"revision-{fecha}")
    if salida.is_relative_to(entrada) or salida.is_relative_to(datos):
        raise ValueError("Las medidas deben guardarse fuera del lote original y de los datos.")
    salida.mkdir(parents=True, exist_ok=False)
    resumen = {"estado": "en_curso", "entrada": str(entrada), "pilas": [],
               "solo_comprobacion": opciones.solo_comprobar, "revision_medidas": "pendiente",
               "superficies_solicitadas": opciones.superficies}
    guardar_json(salida / "resumen.json", resumen)
    todas_las_filas = []
    try:
        for entrada_pila in pilas:
            resultado = cargar_pila(ruta_local(entrada, entrada_pila["carpeta"]), datos)
            carpeta = salida / Path(entrada_pila["carpeta"]).name
            carpeta.mkdir(exist_ok=False)
            guardar_json(carpeta / "verificacion.json", resultado.informe)
            filas = [] if opciones.solo_comprobar else procesar_3d(
                resultado, carpeta, opciones.umbral, opciones.huecos,
                datos if opciones.figuras else None, superficies=opciones.superficies,
            )
            todas_las_filas.extend(filas)
            resumen["pilas"].append({
                "pila": resultado.procedencia["pila"], "estado": "completada",
                "carpeta": carpeta.name,
                "planos": len(resultado.etiquetas), "objetos_asociados": len(filas),
                "objetos_con_incidencias": sum(bool(f["incidencias"]) for f in filas),
                "planos_sin_mascara": resultado.informe["planos_sin_mascara"],
            })
            guardar_json(salida / "resumen.json", resumen)
            print(f"{entrada_pila['pila']}: {len(resultado.etiquetas)} planos comprobados; "
                  f"{len(filas)} objetos asociados, pendientes de revisión.", flush=True)
            del resultado
        if not opciones.solo_comprobar:
            guardar_tabla(salida / "medidas.csv", todas_las_filas, COLUMNAS)
            if opciones.superficies:
                from ..medicion.superficies import indice
                indice(salida, resumen["pilas"])
        resumen["estado"] = "completado"
    except BaseException as error:
        resumen["estado"] = "interrumpido" if isinstance(error, KeyboardInterrupt) else "error"
        resumen["error"] = f"{type(error).__name__}: {error}"
        raise
    finally:
        guardar_json(salida / "resumen.json", resumen)
    print(f"Resultados: {salida}")
    return 0


def principal() -> None:
    try:
        codigo = ejecutar()
    except KeyboardInterrupt:
        codigo = 130
    except Exception as error:
        print(f"Error: {error}", file=sys.stderr)
        codigo = 1
    raise SystemExit(codigo)


if __name__ == "__main__":
    principal()
