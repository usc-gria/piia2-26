"""Volumen observado y elipsoide equivalente en coordenadas físicas."""

import numpy as np
from scipy import ndimage as ndi

from ..medicion.geometria import geometria
from .asociacion import Asociacion


def medir(asociacion: Asociacion, espaciado, origen, exclusion: np.ndarray) -> list[dict]:
    """Exportar candidatos con incidencias; ninguno queda admitido sin revisión."""
    espaciado = np.asarray(espaciado, dtype=float)
    origen = np.asarray(origen, dtype=float)
    if (espaciado.shape != (3,) or origen.shape != (3,) or not np.isfinite(espaciado).all()
            or not np.isfinite(origen).all() or np.any(espaciado <= 0)):
        raise ValueError("Se requieren tres espaciados positivos y un origen finito en Z/Y/X.")
    etiquetas = asociacion.etiquetas
    if exclusion.shape != etiquetas.shape[1:]:
        raise ValueError("La exclusión no coincide con el tamaño Y/X de las máscaras.")
    cerca_exclusion = ndi.binary_dilation(exclusion, iterations=2)
    filas = []
    for identificador, region in enumerate(ndi.find_objects(etiquetas), 1):
        if region is None:
            continue
        coordenadas = np.argwhere(etiquetas[region] == identificador)
        coordenadas += np.array([r.start for r in region])
        incidencias = set(asociacion.incidencias.get(identificador, set()))
        zs = np.unique(coordenadas[:, 0])
        if len(zs) == 1:
            incidencias.add("un_solo_plano")
        if region[0].start == 0 or region[0].stop == etiquetas.shape[0]:
            incidencias.add("borde_z")
        if any(region[eje].start == 0 or region[eje].stop == etiquetas.shape[eje] for eje in (1, 2)):
            incidencias.add("borde_xy")
        if cerca_exclusion[coordenadas[:, 1], coordenadas[:, 2]].any():
            incidencias.add("anotacion_excluida")
        for z in zs:
            if ndi.label(etiquetas[z, region[1], region[2]] == identificador)[1] > 1:
                incidencias.add("region_discontinua")
                break

        filas.append({
            "id_objeto": identificador, **geometria(coordenadas, espaciado, origen),
            "n_planos": len(zs), "z_inicial": int(zs[0]), "z_final": int(zs[-1]),
            "incidencias": "|".join(sorted(incidencias)),
            "revision": "pendiente", "admitido_analisis": False,
        })
    return filas
