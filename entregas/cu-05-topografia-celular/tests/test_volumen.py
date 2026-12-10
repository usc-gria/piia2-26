"""Lectura unificada y preparación del volumen para la segmentación 3D."""

from pathlib import Path
import tempfile
import unittest

import numpy as np
import tifffile

from topografia_celular.cellpose.volumen import (
    destino_por_defecto, leer_pila, preparar_volumen, reducir_xy, resolucion_trabajo,
)


def escribir_xml(carpeta: Path, nz: int, ny: int, nx: int, dxy_um: float, dz_um: float) -> None:
    dimensiones = "".join(
        f'<DimensionDescription DimID="{i}" NumberOfElements="{n}" Length="{(n - 1) * d * 1e-6}" Unit="m"/>'
        for i, n, d in ((1, nx, dxy_um), (2, ny, dxy_um), (3, nz, dz_um)))
    (carpeta / "captura.xml").write_text(
        f"<Raiz>{dimensiones}<ChannelDescription ChannelTag='0'><ChannelProperty>"
        "<Key>DyeName</Key><Value>DAPI</Value></ChannelProperty></ChannelDescription></Raiz>")
    (carpeta / "captura_Properties.xml").write_text("<Raiz/>")


class PruebasLectura(unittest.TestCase):
    def setUp(self):
        temporal = tempfile.TemporaryDirectory()
        self.addCleanup(temporal.cleanup)
        self.raiz = Path(temporal.name)

    def test_rgb_anotado(self):
        """Exportación G10: RGB con el DAPI en azul y un texto blanco abajo que debe excluirse."""
        carpeta = self.raiz / "canales prueba"
        carpeta.mkdir()
        escribir_xml(carpeta, 3, 40, 30, 0.063, 0.333)
        for z in (2, 0, 1):                                   # orden de escritura desordenado
            rgb = np.zeros((40, 30, 3), dtype=np.uint8)
            rgb[5:15, 5:15, 2] = 10 * (z + 1)
            rgb[36:39, 20:28] = 255                            # anotación blanca en el margen
            tifffile.imwrite(carpeta / f"captura_z{z:02d}_ch00_SV.tif", rgb, photometric="rgb")
        pila = leer_pila(carpeta)
        self.assertEqual(pila.formato, "rgb_anotado")
        self.assertEqual([int(pila.volumen[z, 10, 10]) for z in range(3)], [10, 20, 30])
        self.assertTrue(pila.exclusion[37, 24])
        self.assertEqual(int(pila.volumen[:, pila.exclusion].max()), 0)
        np.testing.assert_allclose(pila.espaciado_um_zyx, (0.333, 0.063, 0.063), rtol=1e-6)

    def test_ch00_directo(self):
        """Exportación del lote nuevo: TIFF monocromo sin sufijo _SV y sin exclusión."""
        carpeta = self.raiz / "control prueba raw"
        carpeta.mkdir()
        escribir_xml(carpeta, 2, 8, 8, 0.126, 1.0)
        for z in range(2):
            tifffile.imwrite(carpeta / f"captura_z{z:02d}_ch00.tif", np.full((8, 8), z + 1, np.uint8))
        pila = leer_pila(carpeta)
        self.assertEqual(pila.formato, "ch00")
        self.assertFalse(pila.exclusion.any())
        np.testing.assert_allclose(pila.espaciado_um_zyx, (1.0, 0.126, 0.126), rtol=1e-6)

    def test_plano_ausente(self):
        """Un hueco en la secuencia Z se rechaza antes de segmentar."""
        carpeta = self.raiz / "incompleta"
        carpeta.mkdir()
        escribir_xml(carpeta, 3, 8, 8, 0.126, 1.0)
        for z in (0, 2):
            tifffile.imwrite(carpeta / f"captura_z{z:02d}_ch00.tif", np.ones((8, 8), np.uint8))
        with self.assertRaises(ValueError):
            leer_pila(carpeta)


class PruebasPreparacion(unittest.TestCase):
    def test_reduccion_por_bloques(self):
        """Media de bloques, exclusión contagiosa y recorte del resto que no completa un bloque."""
        volumen = np.arange(2 * 5 * 5, dtype=np.uint8).reshape(2, 5, 5)
        exclusion = np.zeros((5, 5), bool)
        exclusion[0, 3] = True
        reducido, excl = reducir_xy(volumen, exclusion, 2)
        self.assertEqual(reducido.shape, (2, 2, 2))
        self.assertAlmostEqual(float(reducido[0, 0, 0]), volumen[0, :2, :2].mean())
        self.assertTrue(excl[0, 1])
        self.assertEqual(float(reducido[1, 0, 1]), 0.0)

    def test_espaciado_y_contraste(self):
        """El espaciado de trabajo sigue al factor y el contraste es reproducible y común a toda Z."""
        from topografia_celular.cellpose.volumen import PilaLeida
        generador = np.random.default_rng(0)
        volumen = generador.integers(0, 120, size=(4, 20, 20), dtype=np.uint8)
        pila = PilaLeida(Path("control prueba raw"), volumen, np.zeros((20, 20), bool),
                         (1.0, 0.126, 0.126), "ch00")
        a, b = preparar_volumen(pila), preparar_volumen(pila)
        np.testing.assert_allclose(a.espaciado_um_zyx, (1.0, 0.252, 0.252))
        self.assertEqual(a.senal.shape, (4, 10, 10))
        np.testing.assert_array_equal(a.senal, b.senal)
        self.assertGreaterEqual(float(a.senal.min()), 0.0)
        self.assertLessEqual(float(a.senal.max()), 1.0)
        self.assertEqual(a.procedencia["factor_xy"], 2)

    def test_resolucion_por_serie(self):
        """G10 a 0,126 µm, RAW a 0,25 µm y HDF a su resolución nativa."""
        self.assertEqual(resolucion_trabajo(0.0631), 0.126)
        self.assertEqual(resolucion_trabajo(0.1261), 0.25)
        self.assertEqual(resolucion_trabajo(0.568), 0.568)

    def test_destino(self):
        """Las carpetas 8 um se publican como 7 µm dentro de su serie."""
        destino = destino_por_defecto(Path("data/8 um surcos raw 2"), Path("output"))
        self.assertEqual(destino, Path("output/datos/7-um/surcos/7-um-surcos-raw-2"))


try:
    import cellpose  # noqa: F401
    HAY_CELLPOSE = True
except ImportError:
    HAY_CELLPOSE = False


class ModeloFlujos:
    """Devuelve flujos que convergen al centro de dos esferas, como haría la red."""
    pretrained_model = None

    def __init__(self):
        self.parametros = None

    def eval(self, x, **parametros):
        self.parametros = parametros
        forma = x.shape
        zz, yy, xx = np.meshgrid(*(np.arange(n) for n in forma), indexing="ij")
        dP = np.zeros((3, *forma), np.float32)
        probabilidad = np.full(forma, -6.0, np.float32)
        for centro in ((4, 6, 6), (4, 16, 17)):
            d = np.stack([centro[0] - zz, centro[1] - yy, centro[2] - xx]).astype(np.float32)
            norma = np.sqrt((d ** 2).sum(0))
            dentro = norma <= 3.2
            dP[:, dentro] = 5 * d[:, dentro] / np.maximum(norma[dentro], 1)
            probabilidad[dentro] = 6.0
        return np.zeros(0), [None, dP, probabilidad], None


@unittest.skipUnless(HAY_CELLPOSE, "Requiere Cellpose (entorno vpc2).")
class PruebasSegmentacion(unittest.TestCase):
    def setUp(self):
        temporal = tempfile.TemporaryDirectory()
        self.addCleanup(temporal.cleanup)
        self.raiz = Path(temporal.name)
        self.carpeta = self.raiz / "control prueba raw"
        self.carpeta.mkdir()
        escribir_xml(self.carpeta, 8, 24, 24, 0.126, 1.0)
        generador = np.random.default_rng(1)
        for z in range(8):
            tifffile.imwrite(self.carpeta / f"captura_z{z:02d}_ch00.tif",
                             generador.integers(0, 200, (24, 24), dtype=np.uint8))
        self.modelo = ModeloFlujos()

    def sesion(self, configuracion):
        import contextlib
        import torch

        @contextlib.contextmanager
        def abrir():
            yield self.modelo, torch.device("cpu")
        return abrir()

    def test_segmentar_y_recalcular(self):
        """Dos núcleos sintéticos; recalcular desde los flujos guardados reproduce las etiquetas."""
        from topografia_celular.cellpose.volumen import Parametros3D, recalcular, segmentar
        parametros = Parametros3D(volumen_minimo_cellpose_um3=0.01)
        salida = self.raiz / "salida"
        resultado = segmentar(self.carpeta, salida, parametros, resolucion_xy_um=0.126,
                              permitir_cpu=True, sesion=self.sesion)
        self.assertEqual(len(resultado["objetos"]), 2)
        self.assertTrue(self.modelo.parametros["do_3D"])
        self.assertAlmostEqual(self.modelo.parametros["anisotropy"], 1.0 / 0.126, places=3)
        self.assertFalse(self.modelo.parametros["compute_masks"])
        for nombre in ("entrada.tif", "etiquetas-propuesta.tif", "flujos.npz", "procedencia.json"):
            self.assertTrue((salida / nombre).is_file())
        copia = recalcular(salida, self.raiz / "recalculada", parametros)
        np.testing.assert_array_equal(tifffile.imread(salida / "etiquetas-propuesta.tif"),
                                      tifffile.imread(self.raiz / "recalculada/etiquetas-propuesta.tif"))
        self.assertEqual(copia["recalculado_desde"], str(salida))

    def test_no_sobrescribe(self):
        """Una salida con archivos no se reutiliza."""
        from topografia_celular.cellpose.volumen import Parametros3D, segmentar
        salida = self.raiz / "ocupada"
        salida.mkdir()
        (salida / "algo.txt").write_text("x")
        with self.assertRaises(ValueError):
            segmentar(self.carpeta, salida, Parametros3D(volumen_minimo_cellpose_um3=0.01),
                      resolucion_xy_um=0.126, permitir_cpu=True, sesion=self.sesion)


if __name__ == "__main__":
    unittest.main()
