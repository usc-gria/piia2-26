"""Identidad entre planos con solapamiento y registro de ambigüedades."""

from dataclasses import dataclass, field

import numpy as np


@dataclass
class Trayectoria:
    identificador: int
    ultimo_z: int
    mascara: np.ndarray
    incidencias: set[str] = field(default_factory=set)


@dataclass
class Asociacion:
    etiquetas: np.ndarray
    correspondencias: list[dict]
    eventos: list[dict]
    incidencias: dict[int, set[str]]


def candidatos(activas: list[Trayectoria], plano: np.ndarray, ids: np.ndarray,
               umbral: float) -> np.ndarray:
    """Aceptar solapamiento respecto al área menor, también en extremos pequeños."""
    relaciones = np.zeros((len(activas), len(ids)), dtype=bool)
    areas = {int(i): int(np.count_nonzero(plano == i)) for i in ids}
    posiciones = {int(i): j for j, i in enumerate(ids)}
    for fila, trayectoria in enumerate(activas):
        etiquetas, cantidades = np.unique(plano[trayectoria.mascara], return_counts=True)
        area_anterior = int(trayectoria.mascara.sum())
        for etiqueta, interseccion in zip(etiquetas, cantidades):
            if etiqueta == 0:
                continue
            proporcion = int(interseccion) / min(area_anterior, areas[int(etiqueta)])
            relaciones[fila, posiciones[int(etiqueta)]] = proporcion >= umbral
    return relaciones


def asociar(mascaras: np.ndarray, umbral: float = 0.25, huecos: int = 1) -> Asociacion:
    """Vincular coincidencias únicas; los huecos conservan fondo, nunca se rellenan."""
    if mascaras.ndim != 3 or min(mascaras.shape) < 1:
        raise ValueError("Se esperaba una pila Z/Y/X no vacía.")
    if not np.issubdtype(mascaras.dtype, np.integer) or np.any(mascaras < 0):
        raise ValueError("Las máscaras deben tener etiquetas enteras no negativas.")
    if not np.isfinite(umbral) or not 0 < umbral <= 1 or huecos < 0:
        raise ValueError("El umbral debe estar en (0, 1] y los huecos deben ser >= 0.")

    salida = np.zeros(mascaras.shape, dtype=np.uint32)
    trayectorias: dict[int, Trayectoria] = {}
    activas: list[Trayectoria] = []
    correspondencias, eventos = [], []
    siguiente = 1

    for z, plano in enumerate(mascaras):
        activas = [t for t in activas if z - t.ultimo_z <= huecos + 1]
        ids = np.unique(plano)
        ids = ids[ids != 0]
        relaciones = candidatos(activas, plano, ids, umbral)
        cerradas = [t for t in trayectorias.values() if huecos + 1 < z - t.ultimo_z <= huecos + 2]
        relaciones_cerradas = candidatos(cerradas, plano, ids, umbral)
        por_fila, por_columna = relaciones.sum(axis=1), relaciones.sum(axis=0)
        ambiguas_previas, ambiguas_actuales = set(), set()

        # Las divisiones y fusiones no se resuelven eligiendo una identidad a ciegas.
        for fila, columna in zip(*np.nonzero(relaciones)):
            if por_fila[fila] > 1 or por_columna[columna] > 1:
                ambiguas_previas.add(fila)
                ambiguas_actuales.add(columna)
        if ambiguas_previas:
            anteriores = sorted(activas[i].identificador for i in ambiguas_previas)
            actuales = sorted(int(ids[j]) for j in ambiguas_actuales)
            eventos.append({"z": z, "tipo": "asociacion_ambigua",
                            "ids_anteriores": anteriores, "ids_locales": actuales})
            for i in ambiguas_previas:
                activas[i].incidencias.add("asociacion_ambigua")

        nuevas = []
        for columna, id_local in enumerate(ids):
            filas = np.flatnonzero(relaciones[:, columna])
            unica = (len(filas) == 1 and por_fila[filas[0]] == 1
                     and columna not in ambiguas_actuales and filas[0] not in ambiguas_previas)
            if unica:
                trayectoria = activas[int(filas[0])]
                if z - trayectoria.ultimo_z > 1:
                    trayectoria.incidencias.add("hueco_z")
                    eventos.append({"z": z, "tipo": "hueco_z", "id": trayectoria.identificador,
                                    "planos_ausentes": list(range(trayectoria.ultimo_z + 1, z))})
            else:
                trayectoria = Trayectoria(siguiente, z, plano == id_local)
                trayectorias[siguiente] = trayectoria
                siguiente += 1
                nuevas.append(trayectoria)
                if columna in ambiguas_actuales:
                    trayectoria.incidencias.add("asociacion_ambigua")
                anteriores = np.flatnonzero(relaciones_cerradas[:, columna])
                if len(anteriores):
                    trayectoria.incidencias.add("posible_fragmentacion")
                    for fila in anteriores:
                        cerradas[int(fila)].incidencias.add("posible_fragmentacion")
                    eventos.append({"z": z, "tipo": "posible_fragmentacion",
                                    "ids_anteriores": [cerradas[int(i)].identificador for i in anteriores],
                                    "id_nuevo": trayectoria.identificador})

            trayectoria.ultimo_z = z
            trayectoria.mascara = plano == id_local
            salida[z, trayectoria.mascara] = trayectoria.identificador
            correspondencias.append({"z": z, "id_local": int(id_local),
                                     "id_objeto": trayectoria.identificador})

        activas = [t for i, t in enumerate(activas) if i not in ambiguas_previas] + nuevas

    return Asociacion(salida, correspondencias, eventos,
                      {i: t.incidencias for i, t in trayectorias.items()})
