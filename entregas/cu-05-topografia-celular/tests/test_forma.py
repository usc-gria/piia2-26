"""La aproximación declara lo modelado y mantiene intactas las capas aceptadas."""

import unittest

import numpy as np

from topografia_celular.medicion.forma import aproximar, contradicciones


class PruebasForma(unittest.TestCase):
    def setUp(self):
        yy, xx = np.indices((61, 41))
        seccion = ((yy-30)/22)**2 + ((xx-20)/10)**2 <= 1
        self.mascara = np.repeat(seccion[None], 31, axis=0).astype(np.uint32)
        self.mascara[:9, 2:59, 2:39] = 1
        self.mascara[22:, 2:59, 2:39] = 1
        self.escala = (.4, .15, .1)

    def test_centro(self):
        """Las capas fiables permanecen idénticas y los extremos se guardan aparte."""
        original = self.mascara.copy()
        modelo, recorte, informe = aproximar(self.mascara, self.escala, (10, 20), (3, 28))
        np.testing.assert_array_equal(modelo[10:21], original[10:21])
        np.testing.assert_array_equal(recorte[10:21], original[10:21])
        self.assertFalse(recorte[:10].any())
        self.assertFalse(recorte[21:].any())
        self.assertFalse(modelo[:4].any())
        self.assertFalse(modelo[28:].any())
        self.assertEqual(informe["estado"], "aproximacion_geometrica_no_validada")
        np.testing.assert_array_equal(self.mascara, original)

    def test_cierre(self):
        """Área y anchuras no crecen al alejarse del centro en un objeto sin inclinación."""
        modelo, _, _ = aproximar(self.mascara, self.escala, (10, 20), (3, 28))
        for indices in (list(range(10, 2, -1)), list(range(20, 29))):
            areas, alturas, anchuras = [], [], []
            for z in indices:
                puntos = np.argwhere(modelo[z])
                extension = puntos.max(0)-puntos.min(0)+1 if len(puntos) else (0, 0)
                areas.append(len(puntos)); alturas.append(extension[0]); anchuras.append(extension[1])
            for perfil in (areas, alturas, anchuras):
                self.assertTrue(np.all(np.diff(perfil) <= 0))

    def test_unidades(self):
        """Cambiar uniformemente la unidad física conserva el modelo y escala el volumen al cubo."""
        modelo, _, informe = aproximar(self.mascara, self.escala, (10, 20), (3, 28))
        doble, _, otro = aproximar(self.mascara, np.array(self.escala)*2, (10, 20), (3, 28))
        np.testing.assert_array_equal(modelo, doble)
        self.assertAlmostEqual(otro["volumen_aproximacion_um3"], 8*informe["volumen_aproximacion_um3"])
        self.assertAlmostEqual(informe["volumen_aproximacion_um3"], modelo.sum()*np.prod(self.escala))

    def test_puntos(self):
        """Las indicaciones incompatibles se señalan, sin modificar el modelo para esconderlas."""
        modelo, _, _ = aproximar(self.mascara, self.escala, (10, 20), (3, 28))
        puntos = {"coordenadas": [[15,30,20], [0,30,20], [15,30,20], [0,0,0]],
                  "etiquetas": ["positive", "positive", "negative", "negative"]}
        conflictos = contradicciones(modelo, puntos)
        self.assertEqual(len(conflictos), 2)
        self.assertEqual(conflictos[0]["coordenadas_zyx"], [0,30,20])

    def test_entradas(self):
        """No se modelan huecos del centro ni se aceptan escalas o límites inválidos."""
        with self.assertRaises(ValueError):
            aproximar(self.mascara, self.escala, (10, 20), (12, 28))
        with self.assertRaises(ValueError):
            aproximar(self.mascara, (0,.1,.1), (10, 20), (3, 28))
        self.mascara[15] = 0
        with self.assertRaisesRegex(ValueError, "capas del tramo fiable"):
            aproximar(self.mascara, self.escala, (10, 20), (3, 28))
