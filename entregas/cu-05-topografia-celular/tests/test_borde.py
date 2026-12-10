"""Umbral de borde: media altura entre fondo local y nucleoplasma, sin depender de los cromocentros."""

import unittest

import numpy as np
from scipy import ndimage as ndi

from pathlib import Path

from topografia_celular.cellpose.recorte import variante_de
from topografia_celular.cellpose.refinado import ParametrosRefinado, refinar

ESCALA = (0.33, 0.126, 0.126)
BORDE = ParametrosRefinado(umbral="borde", fraccion_intensidad=0.5, volumen_minimo_um3=1)


def nucleo_plano(radio_xy_um=(5.0, 4.0), semieje_z_um=2.0, centro_x_um=0.0, forma=(41, 121, 161)):
    """Núcleo aplanado (como una hMSC sobre superficie lisa) con cromocentros brillantes."""
    dz, dy, dx = ESCALA
    z, y, x = np.ogrid[:forma[0], :forma[1], :forma[2]]
    z, y, x = (z - forma[0] // 2) * dz, (y - forma[1] // 2) * dy, (x - forma[2] // 2) * dx - centro_x_um
    real = (z / semieje_z_um) ** 2 + (y / radio_xy_um[1]) ** 2 + (x / radio_xy_um[0]) ** 2 <= 1
    senal = real.astype(np.float32)
    rng = np.random.default_rng(0)
    for _ in range(12):   # cromocentros de 0,5 µm de radio, cuatro veces más brillantes
        cz, cy, cx = rng.uniform(-0.6, 0.6) * semieje_z_um, *rng.uniform(-0.6, 0.6, 2) * radio_xy_um[::-1]
        senal[((z - cz) ** 2 + (y - cy) ** 2 + (x - cx - centro_x_um) ** 2 <= 0.25) & real] = 4
    return real, senal


def emborronar(senal):
    return ndi.gaussian_filter(senal, (0.6 / ESCALA[0], 0.15 / ESCALA[1], 0.15 / ESCALA[2])) + 0.05


class PruebasBorde(unittest.TestCase):
    def test_planos_de_transicion(self):
        """Si la propuesta se queda en islas cerca de la cara superior, el borde recupera la sección."""
        real, senal = nucleo_plano()
        propuesta = ndi.binary_dilation(real, structure=np.ones((3, 1, 1), bool), iterations=4)
        arriba = np.flatnonzero(real.any(axis=(1, 2)))[-1]
        z = arriba - 3
        # Cellpose solo marca los cromocentros en los planos superiores, como en las pilas de hMSC.
        propuesta[z:] &= senal[z:] > 1
        propuesta[z:] |= ndi.binary_erosion(real[z:], structure=np.ones((1, 3, 3), bool), iterations=12)
        etiquetas = propuesta.astype(np.uint16)
        observada = emborronar(senal)

        borde, _, (fila,) = refinar(etiquetas, observada, ESCALA, BORDE)
        percentil, _, (fila_p,) = refinar(etiquetas, observada, ESCALA,
                                         ParametrosRefinado(fraccion_intensidad=0.5, volumen_minimo_um3=1))

        extremos = np.flatnonzero(real.any(axis=(1, 2)))[[0, -1]]
        np.testing.assert_allclose(fila["z_refinado"], extremos, atol=1)
        self.assertAlmostEqual(fila["volumen_refinado_um3"] / (real.sum() * np.prod(ESCALA)), 1, delta=0.1)
        self.assertGreater((borde[z] & real[z]).sum(), 0.9 * real[z].sum())
        self.assertLess((percentil[z] & real[z]).sum(), 0.6 * real[z].sum())
        self.assertLess(fila_p["volumen_refinado_um3"], fila["volumen_refinado_um3"])

    def test_crece_fuera_de_la_propuesta(self):
        """Si Cellpose se queda corto en XY, el borde llega al contorno real y lo registra."""
        real, senal = nucleo_plano()
        propuesta = ndi.binary_erosion(real, structure=np.ones((1, 3, 3), bool), iterations=4)
        _, _, (fila,) = refinar(propuesta.astype(np.uint16), emborronar(senal), ESCALA, BORDE)
        self.assertGreater(fila["fuera_de_propuesta_porcentaje"], 5)
        self.assertAlmostEqual(fila["volumen_refinado_um3"] / (real.sum() * np.prod(ESCALA)), 1, delta=0.1)

    def test_vecinos(self):
        """Dos núcleos que se tocan no se reparten vóxeles ni entran en la propuesta del otro."""
        a, sa = nucleo_plano(centro_x_um=-4.6)
        b, sb = nucleo_plano(centro_x_um=4.6)
        etiquetas = a.astype(np.uint16) + 2 * (b & ~a).astype(np.uint16)
        refinadas, suaves, filas = refinar(etiquetas, emborronar(np.maximum(sa, sb)), ESCALA, BORDE)
        self.assertEqual([f["estado"] for f in filas], ["medible", "medible"])
        for mascaras in (refinadas, suaves):
            self.assertFalse(((mascaras == 1) & (etiquetas == 2)).any())
            self.assertFalse(((mascaras == 2) & (etiquetas == 1)).any())

    def test_parametros(self):
        with self.assertRaises(ValueError):
            ParametrosRefinado(umbral="borde", fraccion_intensidad=None)
        with self.assertRaises(ValueError):
            ParametrosRefinado(umbral="otsu")
        self.assertEqual(BORDE.sufijo, "borde-f0.50")
        self.assertEqual(ParametrosRefinado(fraccion_intensidad=0.5).sufijo, "f0.50")

    def test_variante_por_serie(self):
        """RAW y hMSC usan el umbral de borde; HDF, solo 2D, conserva el percentil."""
        pila = lambda serie: Path("output/datos") / serie / "controles" / "pila" / "cellpose3d"
        self.assertEqual(variante_de(pila("7-um")), "sin-casquetes-borde-f0.50")
        self.assertEqual(variante_de(pila("10-um")), "sin-casquetes-borde-f0.50")
        self.assertEqual(variante_de(pila("30-um")), "sin-casquetes-f0.50")
        self.assertEqual(variante_de(pila("30-um"), "refinado-f0.50"), "refinado-f0.50")


if __name__ == "__main__":
    unittest.main()
