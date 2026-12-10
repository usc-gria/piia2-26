"""Exportar volúmenes a profundidad común desde las paradas de μSAM."""

import argparse
import csv
import json
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np

from ..microsam.sesiones import leer_guardado


CAMPOS = (
    "condicion", "pila", "id_nucleo", "propuesta", "sha256_mascara",
    "revision", "estado", "motivo", "paso_z_um", "profundidad_um",
    "z_fiable_inicio", "z_fiable_fin", "z_centro",
    "z_ventana_inicio_um", "z_ventana_fin_um", "volumen_tramo_um3",
    "volumen_z_menos_1_um3", "volumen_z_mas_1_um3", "cambio_max_desplazamiento_pct",
)


def intervalo_fiable(sesion: dict, n_planos: int) -> tuple[int, int]:
    """Deducir los cortes incluidos entre dos negativos aislados de propagación."""
    puntos = sesion.get("puntos", {})
    por_z = {}
    for punto, etiqueta in zip(puntos.get("coordenadas", []), puntos.get("etiquetas", []), strict=True):
        z = punto[0]
        if z != int(z) or not 0 <= z < n_planos:
            raise ValueError("Hay un punto fuera de los cortes de la pila.")
        por_z.setdefault(int(z), []).append(etiqueta)
    z_cajas = {int(vertice[0]) for caja in sesion.get("cajas", []) for vertice in caja["vertices"]}
    paradas = sorted(z for z, etiquetas in por_z.items() if etiquetas == ["negative"] and z not in z_cajas)
    if len(paradas) != 2:
        raise ValueError("Se requieren exactamente dos marcas de parada aisladas.")
    inferior, superior = paradas
    z_prompts = (por_z.keys() | z_cajas) - set(paradas)
    if not z_prompts or any(not inferior < z < superior for z in z_prompts):
        raise ValueError("Las paradas deben quedar a ambos lados de todas las indicaciones.")
    if not z_cajas and not any("positive" in etiquetas for etiquetas in por_z.values()):
        raise ValueError("Falta una indicación positiva entre las paradas.")
    if superior - inferior < 2:
        raise ValueError("Las paradas no dejan cortes interiores.")
    return inferior + 1, superior - 1


def medir_tramo(mascara: np.ndarray, espaciado, intervalo: tuple[int, int], profundidad: float,
                origen_z: float = 0.0, *, desplazamiento_z: int = 0) -> dict:
    """Integrar áreas con el espesor efectivo de cada vóxel dentro de la ventana."""
    dz, dy, dx = np.asarray(espaciado, dtype=float)
    if not np.isfinite([dz, dy, dx, profundidad, origen_z]).all() or min(dz, dy, dx, profundidad) <= 0:
        raise ValueError("La calibración y la profundidad deben ser positivas y finitas.")
    inicio, fin = intervalo
    centros = np.arange(inicio, fin + 1)
    ocupados = np.flatnonzero(mascara.any(axis=(1, 2)))
    if not np.array_equal(ocupados, centros):
        raise ValueError("La máscara tiene huecos o no coincide con los cortes entre las paradas.")
    if profundidad > len(centros) * dz + 1e-9:
        raise ValueError("El intervalo fiable es más corto que la profundidad solicitada.")

    centro = (inicio + fin) / 2 + desplazamiento_z
    posiciones = (centros - centro) * dz
    pesos = np.maximum(0, np.minimum(posiciones + dz / 2, profundidad / 2)
                       - np.maximum(posiciones - dz / 2, -profundidad / 2))
    if not np.isclose(pesos.sum(), profundidad, atol=1e-9, rtol=0):
        raise ValueError("No se puede cubrir la ventana completa con los cortes fiables.")
    volumen = 0.0
    for z, peso in zip(centros, pesos):
        if peso <= 1e-12:
            continue
        plano = mascara[z]
        if (plano[0].any() or plano[-1].any() or plano[:, 0].any() or plano[:, -1].any()):
            raise ValueError("La máscara toca un borde XY dentro de la ventana.")
        volumen += np.count_nonzero(plano) * dy * dx * peso
    centro_um = origen_z + centro * dz
    return {
        "z_centro": centro,
        "z_ventana_inicio_um": float(centro_um - profundidad / 2),
        "z_ventana_fin_um": float(centro_um + profundidad / 2),
        "volumen_tramo_um3": float(volumen),
    }


def filas_serie(serie: Path, profundidad: float) -> list[dict]:
    """Tomar la última revisión de cada núcleo y conservar las causas de descarte."""
    filas = []
    manifiestos = sorted(p for condicion in ("controles", "surcos")
                         for p in (serie / condicion).glob("*/version-2.json"))
    if not manifiestos:
        raise ValueError("No se encontraron pilas preparadas en surcos/ o controles/.")
    for manifiesto in manifiestos:
        pila = manifiesto.parent
        informe = json.loads(manifiesto.read_text())
        if not informe.get("seleccion_nucleos") and not (pila / "nucleos").is_dir():
            raise ValueError(f"La pila no usa guardados individuales: {pila}.")
        espaciado = informe["espaciado_um_zyx"]
        for carpeta in sorted((pila / "nucleos").glob("nucleo-*")):
            propuestas = sorted(carpeta.glob("propuesta-*/sesion.json"))
            if not propuestas:
                continue
            ruta = propuestas[-1]
            mascara, sesion = leer_guardado(pila, ruta)
            if mascara.shape != tuple(informe["forma_zyx"]):
                raise ValueError(f"La forma de la máscara no coincide con la pila: {ruta}.")
            fila = {
                "condicion": pila.parent.name, "pila": informe["pila"], "id_nucleo": sesion["id_nucleo"],
                "propuesta": str(ruta.parent.relative_to(serie)),
                "sha256_mascara": sesion["archivos"]["mascara.tif"],
                "revision": sesion["estado_revision"], "paso_z_um": espaciado[0],
                "profundidad_um": profundidad,
            }
            try:
                if fila["revision"] == "excluida":
                    raise ValueError("Núcleo excluido durante la revisión.")
                intervalo = intervalo_fiable(sesion, mascara.shape[0])
                fila.update(z_fiable_inicio=intervalo[0], z_fiable_fin=intervalo[1])
                origen_z = informe["origen_um_zyx"][0]
                fila.update(medir_tramo(mascara, espaciado, intervalo, profundidad, origen_z))
                fila["estado"] = "medido"
            except ValueError as error:
                fila.update(estado="no_medible", motivo=str(error))
            else:
                cambios = []
                for paso, campo in ((-1, "volumen_z_menos_1_um3"), (1, "volumen_z_mas_1_um3")):
                    try:
                        volumen = medir_tramo(mascara, espaciado, intervalo, profundidad,
                                              origen_z, desplazamiento_z=paso)["volumen_tramo_um3"]
                    except ValueError:
                        continue
                    fila[campo] = volumen
                    cambios.append(abs(volumen / fila["volumen_tramo_um3"] - 1) * 100)
                if cambios:
                    fila["cambio_max_desplazamiento_pct"] = max(cambios)
            filas.append(fila)
            del mascara
    return filas


def ejecutar(argumentos: list[str] | None = None) -> int:
    interfaz = argparse.ArgumentParser(description=__doc__)
    interfaz.add_argument("--serie", type=Path, required=True, help="Carpeta con surcos/ y controles/.")
    interfaz.add_argument("--profundidad-um", type=float, required=True, help="Espesor común en micrómetros.")
    interfaz.add_argument("--salida", type=Path, required=True, help="Ruta del CSV de volúmenes.")
    opciones = interfaz.parse_args(argumentos)
    profundidad = opciones.profundidad_um
    if not np.isfinite(profundidad) or profundidad <= 0:
        interfaz.error("La profundidad debe ser positiva y finita.")
    serie, salida = opciones.serie.resolve(), opciones.salida.resolve()
    if salida.suffix.lower() != ".csv" or salida.is_relative_to(serie):
        interfaz.error("La salida debe ser un CSV fuera de la carpeta de las máscaras.")
    filas = filas_serie(serie, profundidad)
    salida.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", encoding="utf-8", newline="", dir=salida.parent, delete=False) as archivo:
        temporal = Path(archivo.name)
        try:
            tabla = csv.DictWriter(archivo, fieldnames=CAMPOS)
            tabla.writeheader()
            tabla.writerows(filas)
        except BaseException:
            temporal.unlink(missing_ok=True)
            raise
    temporal.replace(salida)
    medidos = sum(fila["estado"] == "medido" for fila in filas)
    print(f"{medidos}/{len(filas)} núcleos medidos a {profundidad:g} µm. Tabla: {salida}")
    return 0


def principal() -> None:
    try:
        raise SystemExit(ejecutar())
    except ValueError as error:
        raise SystemExit(str(error)) from error


if __name__ == "__main__":
    principal()
