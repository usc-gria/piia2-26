"""Conversión de coordenadas de una máscara a medidas físicas."""

import numpy as np


def geometria(coordenadas: np.ndarray, espaciado: np.ndarray, origen: np.ndarray) -> dict:
    """Medir vóxeles como celdas llenas; los ejes son diámetros, no semiejes."""
    if len(coordenadas) == 0:
        raise ValueError("No se puede medir un objeto vacío.")
    fisicas = coordenadas * espaciado + origen
    centro = fisicas.mean(axis=0)
    centradas = fisicas - centro
    covarianza = centradas.T @ centradas / len(fisicas)
    # Cada vóxel ocupa un prisma: su varianza interna es lado²/12 en cada eje.
    covarianza += np.diag(espaciado ** 2 / 12)
    autovalores = np.maximum(np.linalg.eigvalsh(covarianza), 0)[::-1]
    a, b, c = 2 * np.sqrt(5 * autovalores)
    return {
        "n_voxeles": len(coordenadas), "volumen_um3": float(len(coordenadas) * np.prod(espaciado)),
        "eje_a_um": float(a), "eje_b_um": float(b), "eje_c_um": float(c),
        "relacion_ab": float(a / b), "relacion_bc": float(b / c),
        "centro_z_um": float(centro[0]), "centro_y_um": float(centro[1]),
        "centro_x_um": float(centro[2]),
    }
