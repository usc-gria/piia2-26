"""Cromatina en foco: las manchas se localizan en su plano y el halo emborronado no añade ninguna."""

import unittest

import numpy as np
from scipy import ndimage as ndi

from topografia_celular.cellpose.cromatina import ParametrosCromatina, comparar, manchas_en_foco

ESCALA = (0.33, 0.126, 0.126)


def nucleo(n_manchas=30, semieje_z_um=2.0, forma=(61, 101, 121)):
    """Núcleo aplanado con cromocentros repartidos por su volumen y emborronado en Z como en las pilas."""
    dz, dy, dx = ESCALA
    z, y, x = np.ogrid[:forma[0], :forma[1], :forma[2]]
    z, y, x = (z - forma[0] // 2) * dz, (y - forma[1] // 2) * dy, (x - forma[2] // 2) * dx
    real = (z / semieje_z_um) ** 2 + (y / 4.0) ** 2 + (x / 5.0) ** 2 <= 1
    senal = real.astype(np.float32)
    rng = np.random.default_rng(1)
    centros = []
    while len(centros) < n_manchas:
        c = rng.uniform(-1, 1, 3) * (semieje_z_um, 4.0, 5.0) * 0.8
        if (c[0] / semieje_z_um) ** 2 + (c[1] / 4.0) ** 2 + (c[2] / 5.0) ** 2 <= 0.6:
            centros.append(c)
            senal[((z - c[0]) ** 2 + (y - c[1]) ** 2 + (x - c[2]) ** 2 <= 0.16) & real] = 3
    # Emborronamiento axial de ~2,5 µm de FWHM, como el medido en las pilas de hMSC.
    observada = ndi.gaussian_filter(senal, (1.05 / dz, 0.12 / dy, 0.12 / dx))
    observada += np.random.default_rng(2).normal(0, 0.01, observada.shape).astype(np.float32)
    return real, observada


class PruebasCromatina(unittest.TestCase):
    def test_manchas_dentro_del_nucleo(self):
        """Con un halo de varias µm, ninguna mancha cae en planos sin núcleo."""
        real, observada = nucleo()
        planos = np.flatnonzero(real.any(axis=(1, 2)))
        manchas = manchas_en_foco(observada, real.any(axis=0), ESCALA)
        self.assertGreaterEqual(len(manchas), 10)
        self.assertGreaterEqual(manchas[:, 0].min(), planos[0])
        self.assertLessEqual(manchas[:, 0].max(), planos[-1])

    def test_limites(self):
        """La máscara completa contiene la cromatina; si se corta 1,3 µm por arriba, se avisa."""
        real, observada = nucleo()
        caja = ndi.find_objects(real.astype(np.uint8))[0]
        bien = comparar(observada, real[caja], caja, ESCALA)
        self.assertFalse(bien["fuera"])
        corta = real.copy()
        corta[np.flatnonzero(real.any(axis=(1, 2)))[-1] - 3:] = False
        mal = comparar(observada, corta[caja], caja, ESCALA)
        self.assertTrue(mal["fuera"])
        self.assertGreater(mal["planos_fuera_arriba"], 1)
        self.assertEqual(mal["planos_fuera_abajo"], bien["planos_fuera_abajo"])

    def test_parametros(self):
        with self.assertRaises(ValueError):
            ParametrosCromatina(sigma_fino_um=1.0, sigma_grueso_um=0.5)
        self.assertIsNone(comparar(np.zeros((9, 20, 20), np.float32), np.ones((3, 20, 20), bool),
                                   (slice(3, 6), slice(0, 20), slice(0, 20)), ESCALA))


if __name__ == "__main__":
    unittest.main()
