"""Propuestas geométricas en Z, sin modificar ni aceptar máscaras automáticamente."""

import unittest

import numpy as np

from topografia_celular.medicion.continuidad import interpolar, proponer


class PruebasContinuidad(unittest.TestCase):
    def setUp(self):
        self.pila = np.zeros((3, 15, 15), dtype=np.uint32)
        self.pila[:, 3:12, 3:12] = 1

    def test_identidad(self):
        """Vecinos iguales conservan el contorno, incluso en el borde del marco."""
        for mascara in (self.pila[0] == 1, np.ones((9, 9), dtype=bool)):
            np.testing.assert_array_equal(interpolar(mascara, mascara, [2, 1]), mascara)

    def test_hueco(self):
        """Un hueco genera una propuesta separada y cuantifica el volumen añadido."""
        self.pila[1] = 0
        original = self.pila.copy()
        propuesta = proponer(self.pila, 1, 1, [2, .5, .25])
        np.testing.assert_array_equal(self.pila, original)
        np.testing.assert_array_equal(propuesta.mascara, self.pila[0] == 1)
        self.assertEqual(propuesta.informe["pixeles_agregados"], 81)
        self.assertEqual(propuesta.informe["pixeles_retirados"], 0)
        self.assertEqual(propuesta.informe["cambio_volumen_um3"], 20.25)
        self.assertFalse(propuesta.informe["aplicada"])

    def test_entrante(self):
        """Un defecto aislado se puede proponer a partir de dos vecinos concordantes."""
        self.pila[1, 7:12, 6:9] = 0
        propuesta = proponer(self.pila, 1, 1, [1, 1, 1])
        self.assertTrue(propuesta.mascara[7:12, 6:9].all())
        self.assertEqual(propuesta.informe["pixeles_agregados"], 15)
        self.assertEqual(propuesta.informe["iou_vecinos"], 1.)

    def test_error_repetido(self):
        """La concordancia entre vecinos no demuestra que su contorno sea correcto."""
        self.pila[:, :3, 6:9] = 1
        propuesta = proponer(self.pila, 1, 1, [1, 1, 1])
        self.assertTrue(propuesta.mascara[:3, 6:9].all())
        self.assertEqual(propuesta.informe["iou_vecinos"], 1.)
        self.assertFalse(propuesta.informe["aplicada"])

    def test_colision(self):
        """Se señala una propuesta que invadiría otra instancia o una exclusión."""
        self.pila[1, 6:8, 6:8] = 2
        exclusion = np.zeros((15, 15), dtype=bool)
        exclusion[3, 3] = True
        propuesta = proponer(self.pila, 1, 1, [1, 1, 1], exclusion)
        self.assertIn("colision_con_otro_objeto", propuesta.informe["incidencias"])
        self.assertIn("anotacion_excluida", propuesta.informe["incidencias"])
        self.assertTrue((self.pila[1, 6:8, 6:8] == 2).all())

    def test_extremos(self):
        """No se extrapola al inicio o final ni desde un vecino sin el objeto."""
        for z in (0, 2):
            with self.assertRaises(ValueError):
                proponer(self.pila, z, 1, [1, 1, 1])
        self.pila[2] = 0
        with self.assertRaises(ValueError):
            proponer(self.pila, 1, 1, [1, 1, 1])

    def test_entradas(self):
        """La interpolación exige máscaras binarias y calibración física válida."""
        mascara = self.pila[0] == 1
        for espaciado in ([1, 0], [1, np.nan], [1, 1, 1]):
            with self.assertRaises(ValueError):
                interpolar(mascara, mascara, espaciado)
        with self.assertRaises(ValueError):
            interpolar(self.pila[0], self.pila[2], [1, 1])
        with self.assertRaises(ValueError):
            interpolar(mascara, mascara, [1, 1], fraccion=1)


if __name__ == "__main__":
    unittest.main()
