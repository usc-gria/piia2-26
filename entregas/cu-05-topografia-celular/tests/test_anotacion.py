"""Preparación y guardado del ensayo interactivo sin cargar μSAM ni abrir ventanas."""

from contextlib import contextmanager, redirect_stdout
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np
import tifffile

from topografia_celular.microsam.anotacion2d import preparar, guardar_propuesta
from topografia_celular.cellpose.cli import ejecutar
from topografia_celular.datos.archivos import huella
from test_procesamiento import crear_pila, ModeloSimulado


class PruebasAnotacion(unittest.TestCase):
    def setUp(self):
        self.temporal = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporal.cleanup)
        self.raiz = Path(self.temporal.name)
        self.datos, self.lote = self.raiz / "datos", self.raiz / "lote"
        self.datos.mkdir()
        crear_pila(self.datos, "pila A")

        @contextmanager
        def sesion(configuracion):
            yield ModeloSimulado(), SimpleNamespace(type="cpu")

        with patch("topografia_celular.cellpose.ejecucion.sesion_modelo", side_effect=sesion), \
                patch("topografia_celular.cellpose.ejecucion.describir_modelo", return_value={}), \
                redirect_stdout(io.StringIO()):
            ejecutar(["--datos", str(self.datos), "--todas", "--salida", str(self.lote)])
        self.entrada, self.destino = self.lote / "pila-a", self.raiz / "ensayo"
        self.informe = preparar(self.entrada, self.datos, 1, self.destino)
        self.mascara = np.ones(tifffile.imread(self.destino / "cellpose.tif").shape, dtype=np.uint32)

    def test_preparacion(self):
        """La señal y la máscara conservan calibración, tamaño y origen del plano seleccionado."""
        self.assertEqual(self.informe["z_original"], 1)
        np.testing.assert_allclose(self.informe["espaciado_um_yx"], [.2, .2])
        np.testing.assert_array_equal(tifffile.imread(self.destino / "cellpose.tif"), self.mascara)
        self.assertFalse(self.informe["incorporado_al_lote"])

    def test_reutilizar(self):
        """Reabrir el ensayo conserva las propuestas ya guardadas y las entradas originales."""
        antes = {p: huella(p) for raiz in (self.datos, self.lote) for p in raiz.rglob("*") if p.is_file()}
        ruta = guardar_propuesta(self.destino, self.mascara, {}, [], {})
        copia = huella(ruta)
        self.assertEqual(preparar(self.entrada, self.datos, 1, self.destino), self.informe)
        self.assertEqual(huella(ruta), copia)
        for p, valor in antes.items():
            self.assertEqual(huella(p), valor)

    def test_guardado(self):
        """Cada propuesta tiene archivo nuevo, indicaciones y procedencia sin aceptación automática."""
        puntos = {"coordenadas": [[1., 2.]], "etiquetas": ["positive"]}
        primera = guardar_propuesta(self.destino, self.mascara, puntos, [], {"micro_sam": "prueba"})
        segunda = guardar_propuesta(self.destino, self.mascara, puntos, [], {})
        self.assertNotEqual(primera, segunda)
        informe = json.loads(primera.with_suffix(".json").read_text())
        self.assertEqual(informe["sha256_propuesta"], huella(primera))
        self.assertEqual(informe["puntos"], puntos)
        self.assertEqual(informe["estado_revision"], "pendiente")
        self.assertFalse(informe["incorporado_al_lote"])

    def test_cambio(self):
        """Un cambio en la imagen preparada impide reutilizar una procedencia que ya no coincide."""
        ruta = self.destino / "dapi.tif"
        ruta.write_bytes(ruta.read_bytes() + b"\0")
        with self.assertRaisesRegex(ValueError, "ha cambiado"):
            preparar(self.entrada, self.datos, 1, self.destino)

    def test_mascaras(self):
        """No se guardan propuestas vacías, de varios IDs o con píxeles en la exclusión."""
        for mascara in (np.zeros_like(self.mascara), self.mascara * 2, self.mascara[:-1]):
            with self.assertRaises(ValueError):
                guardar_propuesta(self.destino, mascara, {}, [], {})
        exclusion = np.zeros_like(self.mascara, dtype=np.uint8)
        exclusion[0, 0] = 1
        tifffile.imwrite(self.destino / "exclusion.tif", exclusion)
        with self.assertRaisesRegex(ValueError, "excluida"):
            guardar_propuesta(self.destino, self.mascara, {}, [], {})

    def test_rango(self):
        """Un corte inexistente no crea otra carpeta de ensayo."""
        destino = self.raiz / "invalido"
        with self.assertRaisesRegex(ValueError, "no pertenece"):
            preparar(self.entrada, self.datos, 8, destino)
        self.assertFalse(destino.exists())


if __name__ == "__main__":
    unittest.main()
