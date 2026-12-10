"""Calibración y límites fiables de las medidas por tramos."""

import unittest

import numpy as np

from topografia_celular.medicion.tramos import intervalo_fiable, medir_tramo


class PruebasTramos(unittest.TestCase):
    def test_calibracion(self):
        """La misma profundidad mide igual un prisma con pasos Z diferentes."""
        for n_planos, paso in ((3, 2.), (5, 1.)):
            with self.subTest(paso=paso):
                mascara = np.zeros((n_planos + 2, 6, 8), dtype=np.uint8)
                mascara[1:-1, 1:3, 2:6] = 1
                medida = medir_tramo(mascara, [paso, .5, .25], (1, n_planos), 5)
                self.assertAlmostEqual(medida["volumen_tramo_um3"], 5.)
                self.assertAlmostEqual(medida["z_ventana_fin_um"] - medida["z_ventana_inicio_um"], 5.)

    def test_extremos(self):
        """Al cortar dos planos con áreas distintas se pondera la parte observada."""
        mascara = np.zeros((5, 6, 8), dtype=np.uint8)
        for z, ancho in enumerate((2, 3, 4), start=1):
            mascara[z, 1:3, 1:1 + ancho] = 1
        medida = medir_tramo(mascara, [2., .5, .25], (1, 3), 5, origen_z=10)
        self.assertAlmostEqual(medida["volumen_tramo_um3"], 3.75)
        self.assertEqual((medida["z_ventana_inicio_um"], medida["z_ventana_fin_um"]), (11.5, 16.5))
        with self.assertRaisesRegex(ValueError, "más corto"):
            medir_tramo(mascara, [2., .5, .25], (1, 3), 7)

    def test_desplazamiento(self):
        """Una ventana desplazada conserva el espesor y cambia el área que mide."""
        mascara = np.zeros((7, 9, 9), dtype=np.uint8)
        for z in range(1, 6):
            mascara[z, 1:3, 1:1 + z] = 1
        espaciado = [2., .5, .5]
        numerico = medir_tramo(mascara, espaciado, (1, 5), 6)
        anterior = medir_tramo(mascara, espaciado, (1, 5), 6, desplazamiento_z=-1)
        posterior = medir_tramo(mascara, espaciado, (1, 5), 6, desplazamiento_z=1)
        self.assertAlmostEqual(numerico["volumen_tramo_um3"], 9.)
        self.assertAlmostEqual(anterior["volumen_tramo_um3"], 6.)
        self.assertAlmostEqual(posterior["volumen_tramo_um3"], 12.)
        with self.assertRaisesRegex(ValueError, "cubrir la ventana"):
            medir_tramo(mascara, espaciado, (1, 5), 6, desplazamiento_z=2)

    def test_paradas(self):
        """Un negativo con un positivo en el mismo plano guía el contorno."""
        sesion = {"puntos": {
            "coordenadas": [[0, 2, 2], [2, 2, 2], [2, 3, 3], [4, 2, 2]],
            "etiquetas": ["negative", "positive", "negative", "negative"],
        }}
        self.assertEqual(intervalo_fiable(sesion, 5), (1, 3))
        sesion["puntos"]["coordenadas"][0][0] = 3
        with self.assertRaisesRegex(ValueError, "a ambos lados"):
            intervalo_fiable(sesion, 5)

    def test_incidentes(self):
        """Los huecos en Z y bordes XY de la ventana impiden dar un volumen."""
        mascara = np.zeros((5, 6, 8), dtype=np.uint8)
        mascara[[1, 3], 1:3, 2:6] = 1
        with self.assertRaisesRegex(ValueError, "huecos"):
            medir_tramo(mascara, [1., 1., 1.], (1, 3), 3)
        mascara[2, 0:3, 2:6] = 1
        with self.assertRaisesRegex(ValueError, "borde XY"):
            medir_tramo(mascara, [1., 1., 1.], (1, 3), 3)


if __name__ == "__main__":
    unittest.main()
