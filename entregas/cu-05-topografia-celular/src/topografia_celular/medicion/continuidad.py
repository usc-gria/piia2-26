"""Propuestas de contorno entre cortes vecinos, separadas de las máscaras medidas."""

from dataclasses import dataclass

import numpy as np
from scipy import ndimage as ndi


@dataclass
class Propuesta:
    mascara: np.ndarray
    informe: dict


def _distancia(mascara: np.ndarray, espaciado: np.ndarray) -> np.ndarray:
    # El margen de fondo define la distancia incluso si el objeto toca el marco.
    ampliada = np.pad(mascara, 1, constant_values=False)
    interior = ndi.distance_transform_edt(ampliada, sampling=espaciado)
    exterior = ndi.distance_transform_edt(~ampliada, sampling=espaciado)
    return (interior - exterior)[1:-1, 1:-1]


def interpolar(anterior: np.ndarray, posterior: np.ndarray, espaciado_yx,
               fraccion: float = 0.5) -> np.ndarray:
    """Interpolar distancias al borde; las entradas representan el mismo objeto."""
    anterior, posterior = np.asarray(anterior), np.asarray(posterior)
    espaciado = np.asarray(espaciado_yx, dtype=float)
    if (anterior.ndim != 2 or anterior.shape != posterior.shape
            or anterior.dtype != bool or posterior.dtype != bool
            or not anterior.any() or not posterior.any()):
        raise ValueError("Se requieren dos máscaras booleanas 2D, no vacías y de igual forma.")
    if (espaciado.shape != (2,) or not np.isfinite(espaciado).all()
            or np.any(espaciado <= 0) or not np.isfinite(fraccion) or not 0 < fraccion < 1):
        raise ValueError("El espaciado Y/X debe ser positivo y la fracción estar entre 0 y 1.")

    campo = ((1 - fraccion) * _distancia(anterior, espaciado)
             + fraccion * _distancia(posterior, espaciado))
    return campo > 0


def proponer(etiquetas: np.ndarray, z: int, identificador: int, espaciado_zyx,
             exclusion: np.ndarray | None = None) -> Propuesta:
    """Comparar un corte con sus vecinos inmediatos sin cambiar la pila original.

    Las etiquetas deben tener IDs asociados en Z. La coincidencia numérica de
    etiquetas locales de Cellpose no demuestra que sean el mismo núcleo.
    """
    etiquetas = np.asarray(etiquetas)
    espaciado = np.asarray(espaciado_zyx, dtype=float)
    if (etiquetas.ndim != 3 or not np.issubdtype(etiquetas.dtype, np.integer)
            or np.any(etiquetas < 0) or identificador < 1 or not 0 < z < etiquetas.shape[0] - 1):
        raise ValueError("Se requieren etiquetas Z/Y/X válidas, un ID positivo y dos cortes vecinos.")
    if (espaciado.shape != (3,) or not np.isfinite(espaciado).all() or np.any(espaciado <= 0)):
        raise ValueError("Se requieren espaciados positivos y finitos en Z/Y/X.")
    if exclusion is None:
        exclusion = np.zeros(etiquetas.shape[1:], dtype=bool)
    if exclusion.shape != etiquetas.shape[1:] or exclusion.dtype != bool:
        raise ValueError("La exclusión debe ser una máscara booleana de tamaño Y/X.")

    anterior, actual, posterior = etiquetas[z-1:z+2] == identificador
    propuesta = interpolar(anterior, posterior, espaciado[1:])
    agregados, retirados = propuesta & ~actual, actual & ~propuesta
    otros = (etiquetas[z] != 0) & (etiquetas[z] != identificador)
    incidencias = []
    if (propuesta & otros).any():
        incidencias.append("colision_con_otro_objeto")
    if (propuesta & exclusion).any():
        incidencias.append("anotacion_excluida")
    if not propuesta.any():
        incidencias.append("propuesta_vacia")
    if ndi.label(propuesta)[1] > 1:
        incidencias.append("propuesta_discontinua")
    if ndi.label(anterior)[1] > 1 or ndi.label(posterior)[1] > 1:
        incidencias.append("vecino_discontinuo")

    union_vecinos = np.count_nonzero(anterior | posterior)
    union_actual = np.count_nonzero(actual | propuesta)
    informe = {
        "estado": "propuesta_pendiente_revision", "aplicada": False,
        "id_objeto": int(identificador), "z": int(z), "vecinos_z": [int(z-1), int(z+1)],
        "metodo": "interpolacion_de_distancias_firmadas", "fraccion": 0.5,
        "espaciado_um_zyx": espaciado.tolist(),
        "iou_vecinos": float(np.count_nonzero(anterior & posterior) / union_vecinos),
        "iou_actual_propuesta": (float(np.count_nonzero(actual & propuesta) / union_actual)
                                 if union_actual else 1.0),
        "componentes_actuales": int(ndi.label(actual)[1]),
        "pixeles_agregados": int(agregados.sum()), "pixeles_retirados": int(retirados.sum()),
        "cambio_volumen_um3": float((int(agregados.sum()) - int(retirados.sum())) * np.prod(espaciado)),
        "incidencias": incidencias,
        "limitacion": "Usa geometría vecina, sin comprobar el borde en la señal del corte actual.",
    }
    return Propuesta(propuesta, informe)
