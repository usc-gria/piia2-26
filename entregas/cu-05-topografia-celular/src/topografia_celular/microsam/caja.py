"""Limitar al contorno dibujado en XY los cortes de un núcleo."""

from dataclasses import dataclass
from functools import lru_cache

import numpy as np


@dataclass(frozen=True)
class LimiteXY:
    tipo: str
    region: tuple[slice, slice]
    interior: np.ndarray

    def _exterior(self, mascara):
        y, x = self.region
        return (mascara[..., :y.start, :], mascara[..., y.stop:, :],
                mascara[..., y, :x.start], mascara[..., y, x.stop:])

    def recortar(self, mascara, valor=0):
        for lado in self._exterior(mascara):
            lado[...] = valor
        y, x = self.region
        mascara[..., y, x][..., ~self.interior] = valor

    def rebasa(self, volumen):
        y, x = self.region
        return (any(lado.any() for lado in self._exterior(volumen))
                or (not self.interior.all()
                    and any(plano[~self.interior].any() for plano in volumen[:, y, x])))


@lru_cache(maxsize=1)
def rasterizar_contorno(tipo, vertices, forma_yx):
    """Conservar los píxeles cuyos centros caen dentro de la forma, incluida su rotación."""
    coordenadas = np.asarray(vertices, dtype=float)
    inicio = np.clip(np.ceil(coordenadas.min(axis=0)).astype(int), 0, forma_yx)
    fin = np.clip(np.floor(coordenadas.max(axis=0)).astype(int) + 1, 0, forma_yx)
    region = tuple(slice(a, b) for a, b in zip(inicio.tolist(), fin.tolist()))
    tamano = tuple(fin - inicio)

    if tipo == "polygon":
        from skimage.draw import polygon

        interior = np.zeros(tamano, dtype=bool)
        if all(tamano):
            rr, cc = polygon(*(coordenadas - inicio).T, shape=tamano)
            interior[rr, cc] = True
    else:
        origen = coordenadas[0]
        base = np.column_stack((coordenadas[1] - origen, coordenadas[3] - origen))
        if np.linalg.matrix_rank(base) < 2:
            interior = np.zeros(tamano, dtype=bool)
        else:
            inversa = np.linalg.inv(base)
            y = np.arange(inicio[0], fin[0])[:, None] - origen[0]
            x = np.arange(inicio[1], fin[1])[None, :] - origen[1]
            u = inversa[0, 0] * y + inversa[0, 1] * x
            v = inversa[1, 0] * y + inversa[1, 1] * x
            if tipo == "ellipse":
                interior = (2 * u - 1) ** 2 + (2 * v - 1) ** 2 <= 1 + 1e-9
            else:
                interior = (u >= -1e-9) & (u <= 1 + 1e-9) & (v >= -1e-9) & (v <= 1 + 1e-9)
    return LimiteXY(tipo, region, interior)


def limite_primer_contorno(formas, forma_yx):
    """Usar la primera forma cerrada como límite común a todos los cortes."""
    primer_contorno = next(iter(contornos_por_corte(formas).values()), None)
    if primer_contorno is not None:
        return rasterizar_contorno(*primer_contorno, tuple(forma_yx))
    return None


def contornos_por_corte(formas):
    """Conservar el último contorno de cada corte en el orden de dibujo."""
    contornos = {}
    for tipo, vertices in formas:
        if tipo in ("rectangle", "ellipse", "polygon"):
            z = int(round(vertices[0][0])) if len(vertices[0]) == 3 else None
            coordenadas = tuple(tuple(vertice[-2:]) for vertice in vertices)
            contornos[z] = (tipo, coordenadas)
    return contornos
