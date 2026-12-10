"""Calibración y conservación de irregularidades en las superficies de revisión."""

from importlib.util import find_spec
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np
import tifffile

from topografia_celular.datos.archivos import huella
from topografia_celular.medicion.superficies import extraer, figura_interactiva, guardar


@unittest.skipUnless(find_spec("skimage"), "Requiere el extra [revision].")
class PruebasSuperficies(unittest.TestCase):
    def test_coordenadas(self):
        """Un vóxel anisótropo conserva centro, extensión y orden XYZ en micrómetros."""
        etiquetas = np.zeros((3, 4, 5), dtype=np.uint32)
        etiquetas[1, 2, 3] = np.iinfo(np.uint32).max
        superficie, = extraer(etiquetas, [2, 3, 4], [10, 20, 30])
        np.testing.assert_allclose(superficie.vertices_xyz.mean(axis=0), [42, 26, 12])
        np.testing.assert_allclose(superficie.vertices_xyz.min(axis=0), [40, 24.5, 11])
        np.testing.assert_allclose(superficie.vertices_xyz.max(axis=0), [44, 27.5, 13])
        self.assertFalse(superficie.toca_borde)

    def test_hueco(self):
        """Un ID a ambos lados de un plano vacío no genera caras que lo unan."""
        etiquetas = np.zeros((3, 7, 7), dtype=np.uint32)
        etiquetas[0, 2:5, 2:5] = 1
        etiquetas[2, 2:5, 2:5] = 1
        superficie, = extraer(etiquetas, [1, 1, 1], [0, 0, 0])
        triangulos = superficie.vertices_xyz[superficie.caras]
        separadas = ((triangulos[:, :, 2].max(axis=1) <= .5)
                     | (triangulos[:, :, 2].min(axis=1) >= 1.5))
        self.assertTrue(separadas.all())
        self.assertTrue(superficie.toca_borde)

    def test_saliente(self):
        """Un saliente de un píxel sigue visible sin cambiar las etiquetas fuente."""
        etiquetas = np.zeros((5, 7, 7), dtype=np.uint32)
        etiquetas[1:4, 2:5, 2:5] = 1
        etiquetas[2, 3, 5] = 1
        original = etiquetas.copy()
        superficie, = extraer(etiquetas, [1, 1, 1], [0, 0, 0])
        self.assertEqual(superficie.vertices_xyz[:, 0].max(), 5.5)
        np.testing.assert_array_equal(etiquetas, original)

    def test_vacia(self):
        """Una pila sin detecciones produce una lista vacía, no una superficie inventada."""
        self.assertEqual(extraer(np.zeros((2, 3, 4), dtype=np.uint32), [1, 1, 1], [0, 0, 0]), [])

    def test_entradas(self):
        """Se rechazan formas y calibraciones incoherentes antes de generar una malla."""
        for etiquetas, espaciado in ((np.zeros((2, 2)), [1, 1, 1]),
                                    (np.ones((2, 2, 2), dtype=np.uint32), [1, 0, 1])):
            with self.assertRaises(ValueError):
                extraer(etiquetas, espaciado, [0, 0, 0])

    @unittest.skipUnless(find_spec("plotly") and find_spec("matplotlib"), "Requiere el extra [revision].")
    def test_exportacion(self):
        """HTML y PNG conservan escala, etiquetas, huella e identidad por objeto."""
        etiquetas = np.zeros((4, 6, 8), dtype=np.uint32)
        etiquetas[1:3, 1:3, 1:3] = 1
        etiquetas[1:3, 3:5, 5:7] = 4
        superficies = extraer(etiquetas, [2, 1, .5], [10, 0, 0])
        figura = figura_interactiva(superficies, "Ejemplo")
        self.assertEqual(figura.layout.scene.aspectmode, "data")
        self.assertEqual(figura.layout.coloraxis.cmin, 11.)
        self.assertEqual(figura.layout.coloraxis.cmax, 15.)
        self.assertEqual(len(figura.data), 2)
        self.assertEqual(figura.layout.updatemenus[0].buttons[2].args[0]["visible"], [False, True])
        with tempfile.TemporaryDirectory() as carpeta:
            salida = Path(carpeta)
            ruta = salida / "mascaras-asociadas.tif"
            tifffile.imwrite(ruta, etiquetas, photometric="minisblack")
            antes = huella(ruta)
            informe = guardar(etiquetas, {
                "pila": "Ejemplo", "spacing_mascara_um_zyx": [2, 1, .5],
                "origen_mascara_um_zyx": [10, 0, 0], "parametros_cellpose": {},
            }, salida)
            self.assertEqual(huella(ruta), antes)
            self.assertEqual(informe["sha256_mascaras"], antes)
            self.assertFalse(informe["suavizado"])
            self.assertFalse(informe["relleno_huecos"])
            self.assertTrue((salida / "superficie-3d.png").is_file())
            self.assertIn("Plotly.newPlot", (salida / "superficie-3d.html").read_text())
            self.assertEqual(json.loads((salida / "superficies.json").read_text())["ejes_vertices"], "XYZ")


if __name__ == "__main__":
    unittest.main()
