"""Verificación del refinado 3D y de sus informes de incidencias."""

import tempfile
import unittest
from pathlib import Path

import numpy as np
from scipy import ndimage as ndi
import tifffile

from topografia_celular.cellpose.refinado import ParametrosRefinado, ejecutar, refinar, resumir_serie
from topografia_celular.cellpose.volumen import VolumenPreparado, guardar
from topografia_celular.medicion.suavizado import comparar


class PruebasRefinado(unittest.TestCase):
    def test_elipsoide(self):
        """Un elipsoide emborronado por una PSF gaussiana en las escalas RAW y G10."""
        for dz, dxy in ((1.0, 0.252), (0.33, 0.126)):
            with self.subTest(paso_z=dz):
                z, y, x = np.ogrid[-32:33, -65:66, -65:66]
                real = (z * dz / 4.5) ** 2 + (y * dxy / 6.5) ** 2 + (x * dxy / 5.5) ** 2 <= 1
                propuesta = (z * dz / 7.5) ** 2 + (y * dxy / 6.85) ** 2 + (x * dxy / 5.85) ** 2 <= 1
                senal = ndi.gaussian_filter(real.astype(np.float32), (1.1 / dz, 0.18 / dxy, 0.18 / dxy))

                refinada, suave, (informe,) = refinar(propuesta.astype(np.uint16), senal, (dz, dxy, dxy))

                extremos = np.flatnonzero(real.any(axis=(1, 2)))[[0, -1]]
                np.testing.assert_allclose(informe["z_refinado"], extremos, rtol=0, atol=1)
                self.assertLess(abs(informe["cambio_suavizado_porcentaje"]), 2)
                for mascara in (refinada, suave):
                    self.assertFalse(mascara[~propuesta].any())

    def test_componentes_y_huecos(self):
        """Se conserva la componente dominante y el hueco oscuro se rellena dentro de ella."""
        etiquetas = np.zeros((8, 24, 24), dtype=np.uint16)
        etiquetas[:2, :12, :12] = 4
        etiquetas[5:7, 18:23, 18:23] = 4
        etiquetas[7, 0, 0] = 9
        senal = (etiquetas > 0).astype(np.float32)
        senal[:2, 5:7, 5:7] = 0
        parametros = ParametrosRefinado(sigma_senal_um_zyx=(0, 0, 0))

        refinada, _, (nucleo, fragmento) = refinar(etiquetas, senal, (1, 1, 1), parametros)

        self.assertEqual(fragmento["estado"], "descartado_fragmento")
        self.assertEqual(nucleo["componentes_tras_umbral"], 2)
        self.assertEqual(nucleo["n_planos"], 2)
        self.assertTrue({"toca_borde_xy", "toca_extremo_z",
                         "menos_de_3_planos", "forma_de_cilindro"} <= set(nucleo["incidencias"]))
        # Varias componentes se registra pero no cuenta como incidencia.
        self.assertNotIn("varias_componentes", nucleo["incidencias"])
        self.assertEqual(nucleo["analisis"], "excluido")
        self.assertEqual(fragmento["analisis"], "excluido")
        self.assertEqual(refinada.sum(), 4 * 2 * 12 * 12)
        self.assertTrue((refinada[:2, 5:7, 5:7] == 4).all())

    def test_admision(self):
        """Un núcleo centrado se admite; una lámina fina se excluye y un exceso en Z pide revisión."""
        escala = (1.0, 0.25, 0.25)
        z, y, x = np.ogrid[-12:13, -40:41, -40:41]
        nucleo = (z / 4.0) ** 2 + (y * 0.25 / 6) ** 2 + (x * 0.25 / 6) ** 2 <= 1
        etiquetas = nucleo.astype(np.uint16)
        lamina = np.zeros_like(etiquetas)
        lamina[11:13, 5:75, 2:4] = 2                     # 2 µm × 0,5 µm de sección, 17 µm de largo
        etiquetas[lamina > 0] = 2
        senal = ndi.gaussian_filter((etiquetas > 0).astype(np.float32), (0.8, 1, 1))
        parametros = ParametrosRefinado(fraccion_intensidad=None, volumen_minimo_um3=1)

        _, _, informe = refinar(etiquetas, senal, escala, parametros)
        filas = {o["id"]: o for o in informe}

        self.assertEqual(filas[1]["analisis"], "admitido", filas[1]["incidencias"])
        self.assertGreater(filas[1]["solidez"], 0.8)
        self.assertIn("eje_menor_insuficiente", filas[2]["incidencias"])
        self.assertEqual(filas[2]["analisis"], "excluido")

        estricto = ParametrosRefinado(fraccion_intensidad=None, volumen_minimo_um3=1, razon_exceso_z=1.0)
        _, _, informe = refinar(etiquetas, senal, escala, estricto)
        self.assertEqual(informe[0]["analisis"], "revisar")
        self.assertIn("exceso_z_sobre_fwhm", informe[0]["incidencias"])

    def test_limite_del_suavizado(self):
        """El suavizado libre cerraría un túnel fuera de la propuesta del objeto."""
        etiquetas = np.zeros((11, 25, 25), dtype=np.uint16)
        etiquetas[1:10, 4:21, 4:21] = 2
        etiquetas[1:10, 12, 12] = 0
        etiquetas[1:10, 12, 13] = 7
        escala = (0.33, 0.126, 0.126)
        parametros = ParametrosRefinado(fraccion_intensidad=None, volumen_minimo_um3=1, sigma_suavizado_um=0.25)

        libre, _ = comparar(etiquetas == 2, escala, parametros.sigma_suavizado_um)
        self.assertTrue(libre[5, 12, 12])
        self.assertTrue(libre[5, 12, 13])
        refinada, suave, (objeto, _) = refinar(etiquetas, etiquetas > 0, escala, parametros)

        self.assertTrue(np.all((suave == 0) | (suave == etiquetas)))
        self.assertAlmostEqual(objeto["volumen_suavizado_um3"], (suave == 2).sum() * np.prod(escala))
        cambio = 100 * ((suave == 2).sum() / (refinada == 2).sum() - 1)
        self.assertAlmostEqual(objeto["cambio_suavizado_porcentaje"], cambio)

    def test_informe_de_serie(self):
        """Los percentiles usan núcleos de varias pilas y excluyen los fragmentos."""
        def informe(pila, volumenes):
            objetos = [{"id": i, "estado": "medible", "volumen_refinado_um3": v, "incidencias": []}
                       for i, v in enumerate(volumenes, start=1)]
            objetos.append({"id": 8, "estado": "descartado_fragmento", "incidencias": []})
            return {"pila": pila, "carpeta": pila, "parametros": {}, "serie": "10-um",
                    "recorte_px_nativos_zyx": None, "objetos": objetos}

        informes = [informe("canales g10", [150, 300]), informe("control 1", [400, 900])]
        resultado = resumir_serie(informes)
        self.assertEqual([o["analisis"] for o in resultado["objetos"] if o["id"] == 1][0], "revisar")

        np.testing.assert_allclose(resultado["percentiles_volumen_um3"], [154.5, 885])
        self.assertEqual(resultado["n_medibles"], 4)
        self.assertIn("canales g10 2", resultado["pilas_sin_informe"])
        atipicos = [(o["pila"], o["id"]) for o in resultado["objetos"]
                    if "volumen_fuera_p1_p99_serie" in o["incidencias"]]
        self.assertEqual(atipicos, [("canales g10", 1), ("control 1", 2)])
        self.assertFalse(informes[0]["objetos"][0]["incidencias"])

    def test_archivos(self):
        """El refinado parte de la salida de segmentación y conserva sus archivos."""
        etiquetas = np.zeros((6, 12, 12), dtype=np.uint16)
        etiquetas[1:5, 2:10, 2:10] = 6
        existencias = VolumenPreparado((etiquetas > 0).astype(np.float32),
                                       np.zeros(etiquetas.shape[1:], bool), (1, 1, 1), {})
        procedencia = {"pila": "control 1", "carpeta": "control 1", "recorte_px_nativos_zyx": None,
                       "espaciado_trabajo_um_zyx": existencias.espaciado_um_zyx}
        with tempfile.TemporaryDirectory() as temporal:
            origen = Path(temporal) / "cellpose3d"
            guardar(origen, existencias, etiquetas, np.empty(0), np.empty(0), procedencia)
            resultado = ejecutar(origen)
            salida = origen / "refinado-f0.40"

            self.assertTrue((salida / "refinado.json").is_file())
            self.assertEqual(resultado["serie"], "10-um")
            for archivo in resultado["archivos"]:
                mascara = tifffile.imread(salida / archivo)
                self.assertEqual(set(np.unique(mascara)), {0, 6})
                self.assertTrue(np.all((mascara == 0) | (mascara == etiquetas)))
            self.assertEqual(resultado["resumen_analisis"]["admitido"] + resultado["resumen_analisis"]["revisar"], 1)
            self.assertIsNone(resultado["pila_no_apta"])
            with self.assertRaises(ValueError):
                ejecutar(origen)
            np.testing.assert_array_equal(tifffile.imread(origen / "etiquetas-propuesta.tif"), etiquetas)


class PruebasPilaNoApta(unittest.TestCase):
    def test_pila_no_apta(self):
        """Todos los objetos de una pila marcada como no apta quedan excluidos con el motivo."""
        etiquetas = np.zeros((6, 12, 12), dtype=np.uint16)
        etiquetas[1:5, 2:10, 2:10] = 3
        preparado = VolumenPreparado((etiquetas > 0).astype(np.float32), np.zeros((12, 12), bool), (1, 1, 1), {})
        procedencia = {"pila": "30 um HDF 2", "carpeta": "30 um HDF 2", "recorte_px_nativos_zyx": None,
                       "espaciado_trabajo_um_zyx": (1, 1, 1)}
        with tempfile.TemporaryDirectory() as temporal:
            origen = Path(temporal) / "cellpose3d"
            guardar(origen, preparado, etiquetas, np.empty(0), np.empty(0), procedencia)
            resultado = ejecutar(origen, parametros=ParametrosRefinado(volumen_minimo_um3=1))
        self.assertTrue(resultado["pila_no_apta"])
        self.assertEqual({o["analisis"] for o in resultado["objetos"]}, {"excluido"})
        self.assertIn("pila_no_apta", resultado["objetos"][0]["incidencias"])
