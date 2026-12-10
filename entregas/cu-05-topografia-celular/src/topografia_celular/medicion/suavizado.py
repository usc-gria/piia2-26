"""Comparación de contornos 3D con suavizado en unidades físicas."""

from pathlib import Path

import numpy as np
from scipy import ndimage as ndi


def comparar(mascara: np.ndarray, espaciado_zyx, sigma_um: float, *,
             permitir_vacia: bool = False) -> tuple[np.ndarray, dict]:
    """Suavizar distancias al borde de un objeto, sin rellenar planos ausentes.

    La propuesta conserva su carácter experimental: no fuerza una elipse ni
    interpreta la concordancia entre cortes como una referencia biológica.
    """
    mascara = np.asarray(mascara)
    espaciado = np.asarray(espaciado_zyx, dtype=float)
    if (mascara.ndim != 3 or any(np.any((p != 0) & (p != 1)) for p in mascara) or not mascara.any()
            or espaciado.shape != (3,) or not np.isfinite(espaciado).all()
            or np.any(espaciado <= 0) or not np.isfinite(sigma_um) or sigma_um <= 0):
        raise ValueError("Se requiere un objeto binario 3D, escala positiva y sigma mayor que cero.")

    # El cálculo en todo el campo de 1464² × Z requiere varias matrices float64
    # de más de 1 GB. Basta el entorno del objeto más el soporte del filtro.
    margen = np.ceil(4 * sigma_um / espaciado).astype(int) + 1
    region = []
    for eje in range(3):
        presencia = np.flatnonzero(mascara.any(axis=tuple(e for e in range(3) if e != eje)))
        region.append(slice(max(0, int(presencia[0] - margen[eje])),
                            min(mascara.shape[eje], int(presencia[-1] + margen[eje] + 1))))
    region = tuple(region)
    forma_calculo = [r.stop - r.start + 2 * int(m) for r, m in zip(region, margen)]
    # Contar también los temporales de EDT y el volumen de salida. Si no cabe,
    # rechazar solo este derivado antes de reservar matrices; nunca bajar resolución.
    estimacion = int(np.prod(forma_calculo)) * 64 + mascara.size
    try:
        disponible = next(int(l.split()[1]) * 1024 for l in Path("/proc/meminfo").read_text().splitlines()
                          if l.startswith("MemAvailable:"))
    except (OSError, StopIteration):
        disponible = None
    if disponible is not None and estimacion > .6 * disponible:
        raise MemoryError("No hay memoria suficiente para este suavizado con margen de seguridad; "
                          "conserva la máscara original y vuelve a intentarlo con más memoria disponible.")
    original = mascara[region].astype(bool)
    # El fondo exterior evita que un objeto truncado se prolongue artificialmente.
    acolchada = np.pad(original, [(int(n), int(n)) for n in margen])
    distancias = (ndi.distance_transform_edt(acolchada, sampling=espaciado)
                  - ndi.distance_transform_edt(~acolchada, sampling=espaciado))
    campo = ndi.gaussian_filter(distancias, sigma=sigma_um / espaciado)
    recorte = tuple(slice(int(n), int(n + largo)) for n, largo in zip(margen, original.shape))
    propuesta = campo[recorte] > 0
    # Un corte completamente ausente requiere segmentación, no una reparación implícita.
    planos_vacios = ~original.any(axis=(1, 2))
    propuesta[planos_vacios] = False
    if not propuesta.any() and not permitir_vacia:
        raise ValueError("El suavizado elimina el objeto; reduce sigma.")

    voxel = float(np.prod(espaciado))
    antes, despues = int(original.sum()), int(propuesta.sum())
    estructura = ndi.generate_binary_structure(3, 1)
    componentes = [int(ndi.label(m, estructura)[1]) for m in (original, propuesta)]
    areas_antes = np.zeros(mascara.shape[0], dtype=np.int64)
    areas_despues = np.zeros_like(areas_antes)
    areas_antes[region[0]] = original.sum(axis=(1, 2))
    areas_despues[region[0]] = propuesta.sum(axis=(1, 2))
    informe = {
        "metodo": "gaussiano_sobre_distancia_firmada_3d", "sigma_um": float(sigma_um),
        "sigma_voxeles_zyx": (sigma_um / espaciado).tolist(),
        "relleno_planos_vacios": False, "forma_elipsoidal_impuesta": False,
        "voxeles_original": antes, "voxeles_suavizada": despues,
        "voxeles_anadidos": int((propuesta & ~original).sum()),
        "voxeles_retirados": int((original & ~propuesta).sum()),
        "volumen_original_um3": antes * voxel, "volumen_suavizada_um3": despues * voxel,
        "cambio_volumen_porcentaje": 100 * (despues - antes) / antes,
        "componentes_antes_despues": componentes,
        "areas_px_por_plano_original": areas_antes.tolist(),
        "areas_px_por_plano_suavizada": areas_despues.tolist(),
        "region_calculo_zyx": [[r.start, r.stop] for r in region],
        "estado_revision": "pendiente",
        "limitacion": "Una superficie más suave o un volumen parecido no demuestran mayor exactitud.",
    }
    volumen = np.zeros(mascara.shape, dtype=np.uint8)
    volumen[region] = propuesta
    return volumen, informe
