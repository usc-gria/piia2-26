"""Geometría conocida, identidad entre capas y lectura de un lote guardado."""

from contextlib import contextmanager, redirect_stdout
from importlib.util import find_spec
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np
import tifffile

from topografia_celular.cellpose.asociacion import asociar
from topografia_celular.cellpose.cli import ejecutar as segmentar
from topografia_celular.cellpose.medidas import medir
from topografia_celular.medicion.geometria import geometria
from topografia_celular.cellpose.postproceso import ejecutar as postprocesar
from topografia_celular.cellpose.revision import cargar_pila
from topografia_celular.datos.archivos import huella
from test_procesamiento import crear_pila, ModeloSimulado


class PruebasAsociacion(unittest.TestCase):
    def test_identidad(self):
        """Los IDs locales pueden intercambiarse sin intercambiar núcleos."""
        mascaras = np.zeros((3, 12, 12), dtype=np.uint32)
        for z, ids in enumerate(((1, 2), (7, 3), (2, 1))):
            mascaras[z, 2:5, 2:5] = ids[0]
            mascaras[z, 7:10, 7:10] = ids[1]
        resultado = asociar(mascaras)
        self.assertEqual(len(resultado.incidencias), 2)
        self.assertTrue(np.all(resultado.etiquetas[:, 2:5, 2:5] == 1))
        self.assertTrue(np.all(resultado.etiquetas[:, 7:10, 7:10] == 2))

    def test_hueco(self):
        """Un hueco puede conservar la identidad, pero no añade vóxeles inexistentes."""
        mascaras = np.zeros((3, 8, 8), dtype=np.uint32)
        mascaras[0, 2:5, 2:5] = 1
        mascaras[2, 2:5, 2:5] = 8
        resultado = asociar(mascaras, huecos=1)
        self.assertEqual(len(resultado.incidencias), 1)
        self.assertIn("hueco_z", resultado.incidencias[1])
        self.assertEqual(np.count_nonzero(resultado.etiquetas), 18)
        self.assertFalse(resultado.etiquetas[1].any())
        separado = asociar(mascaras, huecos=0)
        self.assertEqual(len(separado.incidencias), 2)

    def test_division(self):
        """Una región que se divide no produce una unión automática de sus fragmentos."""
        mascaras = np.zeros((2, 10, 10), dtype=np.uint32)
        mascaras[0, 2:8, 2:8] = 1
        mascaras[1, 2:8, 2:5] = 7
        mascaras[1, 2:8, 5:8] = 9
        resultado = asociar(mascaras)
        self.assertEqual(len(resultado.incidencias), 3)
        self.assertTrue(all("asociacion_ambigua" in f for f in resultado.incidencias.values()))
        self.assertEqual(np.count_nonzero(mascaras), np.count_nonzero(resultado.etiquetas))

    def test_fusion(self):
        """Dos regiones que se unen quedan marcadas sin elegir una identidad arbitraria."""
        mascaras = np.zeros((2, 10, 10), dtype=np.uint32)
        mascaras[0, 2:8, 2:5] = 7
        mascaras[0, 2:8, 5:8] = 9
        mascaras[1, 2:8, 2:8] = 1
        resultado = asociar(mascaras)
        self.assertEqual(len(resultado.incidencias), 3)
        self.assertTrue(all("asociacion_ambigua" in f for f in resultado.incidencias.values()))

    def test_fragmentacion(self):
        """Una reaparición que excede el hueco permitido se señala sin fusionar los fragmentos."""
        mascaras = np.zeros((4, 8, 8), dtype=np.uint32)
        mascaras[0, 2:5, 2:5] = 1
        mascaras[3, 2:5, 2:5] = 9
        resultado = asociar(mascaras, huecos=1)
        self.assertEqual(len(resultado.incidencias), 2)
        self.assertTrue(all("posible_fragmentacion" in f for f in resultado.incidencias.values()))

    def test_geometria(self):
        """El volumen y los diámetros equivalentes coinciden con los de un prisma conocido."""
        coordenadas = np.indices((3, 4, 5)).reshape(3, -1).T
        espaciado = np.array([2., 1., .5])
        resultado = geometria(coordenadas, espaciado, np.array([10., 20., 30.]))
        self.assertEqual(resultado["volumen_um3"], 60.)
        longitudes = np.array([6., 4., 2.5])
        esperado = 2 * np.sqrt(5 * longitudes ** 2 / 12)
        np.testing.assert_allclose([resultado[f"eje_{e}_um"] for e in "abc"], esperado)
        np.testing.assert_allclose([resultado[f"centro_{e}_um"] for e in "zyx"], [12., 21.5, 31.])

    def test_incidencias(self):
        """Los objetos truncados y cercanos a exclusiones se exportan sin admitirlos al análisis."""
        mascaras = np.zeros((4, 8, 8), dtype=np.uint32)
        mascaras[:, :3, 2:5] = 1
        exclusion = np.zeros((8, 8), dtype=bool)
        exclusion[3, 2:5] = True
        fila = medir(asociar(mascaras), [1, 1, 1], [0, 0, 0], exclusion)[0]
        self.assertIn("borde_xy", fila["incidencias"])
        self.assertIn("borde_z", fila["incidencias"])
        self.assertIn("anotacion_excluida", fila["incidencias"])
        self.assertFalse(fila["admitido_analisis"])


class PruebasPostproceso(unittest.TestCase):
    def setUp(self):
        self.temporal = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporal.cleanup)
        self.raiz = Path(self.temporal.name)
        self.datos = self.raiz / "datos"
        self.datos.mkdir()
        crear_pila(self.datos, "pila A")
        self.lote = self.raiz / "lote"

        @contextmanager
        def sesion(configuracion):
            yield ModeloSimulado(), SimpleNamespace(type="cpu")

        with patch("topografia_celular.cellpose.ejecucion.sesion_modelo", side_effect=sesion):
            with patch("topografia_celular.cellpose.ejecucion.describir_modelo", return_value={}):
                with redirect_stdout(io.StringIO()):
                    segmentar(["--datos", str(self.datos), "--todas", "--salida", str(self.lote)])

    def test_lectura(self):
        """El lector comprueba todas las capas y su espaciado físico antes de asociarlas."""
        resultado = cargar_pila(self.lote / "pila-a", self.datos)
        self.assertEqual(resultado.etiquetas.shape, (3, 5, 6))
        self.assertEqual(resultado.informe["estado"], "correcto")
        self.assertEqual(resultado.informe["planos"], 3)

    def test_original(self):
        """Un cambio en una imagen original invalida la procedencia del lote."""
        ruta = next(self.datos.rglob("*.tif"))
        ruta.write_bytes(ruta.read_bytes() + b"\0")
        with self.assertRaisesRegex(ValueError, "imagen original"):
            cargar_pila(self.lote / "pila-a", self.datos)

    def test_mascara(self):
        """Una máscara que ya no coincide con sus áreas registradas se rechaza."""
        ruta = self.lote / "pila-a/mascara-z000.tif"
        etiquetas = tifffile.imread(ruta)
        etiquetas[0, 0] = 0
        tifffile.imwrite(ruta, etiquetas)
        with self.assertRaisesRegex(ValueError, "procedencia"):
            cargar_pila(self.lote / "pila-a", self.datos)

    def test_flujo(self):
        """La salida 3D conserva el lote de entrada y separa todas las medidas provisionales."""
        antes = {ruta: huella(ruta) for ruta in self.lote.rglob("*") if ruta.is_file()}
        salida = self.raiz / "medidas"
        with redirect_stdout(io.StringIO()):
            codigo = postprocesar(["--entrada", str(self.lote), "--datos", str(self.datos),
                                   "--salida", str(salida)])
        self.assertEqual(codigo, 0)
        resumen = json.loads((salida / "resumen.json").read_text())
        self.assertEqual(resumen["estado"], "completado")
        self.assertTrue((salida / "medidas.csv").is_file())
        self.assertTrue((salida / "pila-a/mascaras-asociadas.tif").is_file())
        for ruta, valor in antes.items():
            self.assertEqual(huella(ruta), valor)

    @unittest.skipUnless(all(find_spec(p) for p in ("plotly", "matplotlib", "skimage")),
                         "Requiere el extra [revision].")
    def test_superficies(self):
        """La opción de superficies genera las vistas y un índice con enlaces locales."""
        salida = self.raiz / "revision"
        with redirect_stdout(io.StringIO()):
            codigo = postprocesar(["--entrada", str(self.lote), "--datos", str(self.datos),
                                   "--salida", str(salida), "--superficies"])
        self.assertEqual(codigo, 0)
        self.assertIn('pila-a/superficie-3d.html', (salida / "indice-3d.html").read_text())
        self.assertTrue((salida / "pila-a/superficie-3d.png").is_file())
        resumen = json.loads((salida / "resumen.json").read_text())
        self.assertEqual(resumen["estado"], "completado")
        self.assertEqual(resumen["pilas"][0]["carpeta"], "pila-a")


if __name__ == "__main__":
    unittest.main()
