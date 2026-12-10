"""Conservación de V1, reanudación de V2 y comparación física del suavizado."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import tifffile

from topografia_celular.microsam import preparacion, sesiones
from topografia_celular.microsam.anotacion2d import guardar_propuesta
from topografia_celular.datos.archivos import huella
from topografia_celular.medicion.suavizado import comparar
import test_anotacion as anotacion2d


class PruebasCache(unittest.TestCase):
    def test_interrupcion(self):
        """Una caché con cortes guardados sin firma final se aparta sin perder datos."""
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = Path(carpeta) / "embeddings.zarr"
            ruta.mkdir()
            (ruta / "zarr.json").write_text('{"attributes": {}}')
            (ruta / "corte-calculado").write_bytes(b"representacion guardada")
            resumen = huella(ruta / "corte-calculado")
            archivo = preparacion.revisar_cache(ruta)
            self.assertFalse(ruta.exists())
            self.assertEqual(huella(archivo / "corte-calculado"), resumen)
            self.assertIsNone(preparacion.revisar_cache(ruta))
            ruta.mkdir()
            segundo = preparacion.revisar_cache(ruta)
            self.assertNotEqual(archivo, segundo)
            self.assertTrue(archivo.is_dir())

    def test_completa(self):
        """Una caché finalizada se reutiliza sin moverla, tanto en Zarr 2 como en Zarr 3."""
        with tempfile.TemporaryDirectory() as carpeta:
            atributos = {"input_size": [1024, 228], "original_size": [243, 54],
                         "data_signature": "firma"}
            for nombre, metadatos in (("zarr.json", {"attributes": atributos}), (".zattrs", atributos)):
                ruta = Path(carpeta) / nombre.replace(".", "-") / "embeddings.zarr"
                ruta.mkdir(parents=True)
                archivo = ruta / nombre
                archivo.write_text(json.dumps(metadatos))
                resumen = huella(archivo)
                self.assertIsNone(preparacion.revisar_cache(ruta))
                self.assertEqual(huella(archivo), resumen)

    def test_firma(self):
        """Una firma interrumpida o ilegible no se trata como caché completa."""
        with tempfile.TemporaryDirectory() as carpeta:
            for i, contenido in enumerate(('{"attributes":{"input_size":[1024,228]}}', '{')):
                ruta = Path(carpeta) / str(i) / "embeddings.zarr"
                ruta.mkdir(parents=True)
                (ruta / "zarr.json").write_text(contenido)
                archivo = preparacion.revisar_cache(ruta)
                self.assertEqual((archivo / "zarr.json").read_text(), contenido)


class PruebasVolumen(unittest.TestCase):
    def setUp(self):
        anotacion2d.PruebasAnotacion.setUp(self)
        self.v2 = self.raiz / "version-2"
        self.version = preparacion.preparar(self.entrada, self.datos, self.v2)
        self.volumen = np.zeros(self.version["forma_zyx"], dtype=np.uint32)
        self.volumen[:, 1:4, 1:4] = 1

    def test_volumen(self):
        """Las entradas de V2 mantienen la rejilla completa y la escala de V1."""
        self.assertEqual(tifffile.imread(self.v2 / "dapi.tif").shape, (3, 5, 6))
        self.assertEqual(self.version["z_originales"], [0, 1, 2])
        np.testing.assert_allclose(self.version["espaciado_um_zyx"], [.5, .2, .2])
        self.assertEqual(preparacion.preparar(self.entrada, self.datos, self.v2), self.version)

    def test_nativa(self):
        """La entrada nativa conserva píxeles y escala originales sin sustituir el lote reducido."""
        from topografia_celular.datos.entrada import leer_plano_dapi
        from topografia_celular.datos.preprocesado import mascara_exclusion

        destino = self.raiz / "nativa"
        previos = {p: huella(p) for carpeta in (self.lote, self.v2)
                   for p in carpeta.rglob("*") if p.is_file()}
        informe = preparacion.preparar(self.entrada, self.datos, destino, nativa=True)
        self.assertEqual(informe["forma_zyx"], [3, 9, 11])
        self.assertEqual(informe["paso_xy"], 1)
        np.testing.assert_allclose(informe["espaciado_um_zyx"], [.5, .1, .1])
        origen = json.loads((self.entrada / "procedencia.json").read_text())
        exclusion = mascara_exclusion((9, 11), origen["roi_excluida_px_nativos_y0y1x0x1"], 1)
        volumen = tifffile.imread(destino / "dapi.tif")
        for i, plano in enumerate(origen["planos"]):
            imagen, _ = leer_plano_dapi(self.datos / plano["archivo_entrada"])
            imagen[exclusion] = 0
            np.testing.assert_array_equal(volumen[i], imagen)
        self.assertEqual(tifffile.imread(destino / "cellpose-v1.tif").shape, volumen.shape)
        self.assertEqual(preparacion.preparar(self.entrada, self.datos, destino, nativa=True), informe)
        for p, resumen in previos.items():
            self.assertEqual(huella(p), resumen)
        ruta = guardar_propuesta(self.destino, self.mascara, {}, [], {})
        with self.assertRaisesRegex(ValueError, "no corresponde"):
            sesiones.importar_corte(ruta, destino, informe)

    def test_importacion(self):
        """La propuesta 2D y sus puntos se copian a su Z sin sobrescribir el archivo original."""
        puntos = {"coordenadas": [[1., 2.]], "etiquetas": ["positive"]}
        ruta = guardar_propuesta(self.destino, self.mascara, puntos, [], {})
        resumen = huella(ruta)
        volumen, sesion = sesiones.importar_corte(ruta, self.v2, self.version)
        np.testing.assert_array_equal(volumen[1], self.mascara)
        self.assertFalse(volumen[[0, 2]].any())
        self.assertEqual(sesion["puntos"]["coordenadas"], [[1, 1., 2.]])
        self.assertEqual(huella(ruta), resumen)
        registro = json.loads(ruta.with_suffix(".json").read_text())
        registro["sha256_imagen"] = "distinta"
        ruta.with_suffix(".json").write_text(json.dumps(registro))
        with self.assertRaisesRegex(ValueError, "no corresponde"):
            sesiones.importar_corte(ruta, self.v2, self.version)

    def test_nueva(self):
        """Empezar de cero ignora máscaras y puntos previos, conservando los guardados."""
        carpeta = sesiones.guardar(self.v2, self.volumen, {"puntos": {
            "coordenadas": [[1, 2, 2]], "etiquetas": ["positive"]}})
        previos = {p: huella(p) for p in carpeta.iterdir() if p.is_file()}
        with patch.object(sesiones, "recuperar") as recuperar, \
                patch.object(sesiones, "importar_corte") as importar:
            mascara, sesion = sesiones.iniciar(self.v2, self.version, 1, nueva=True)
            self.assertIsNone(mascara)
            self.assertEqual(sesion, {})
            recuperar.assert_not_called()
            importar.assert_not_called()
        for p, resumen in previos.items():
            self.assertEqual(huella(p), resumen)
        mascara, _ = sesiones.iniciar(self.v2, self.version, 1)
        np.testing.assert_array_equal(mascara, self.volumen)

    def test_reanudar(self):
        """Cada guardado conserva V1 y permite recuperar máscara, puntos y configuración."""
        previos = {p: huella(p) for carpeta in (self.lote, self.destino)
                   for p in carpeta.rglob("*") if p.is_file()}
        sesion = {"puntos": {"coordenadas": [[1, 2, 2]], "etiquetas": ["positive"]},
                  "cajas": [], "indice_z": 1, "propagacion": {"projection": "mask"}}
        carpeta = sesiones.guardar(self.v2, self.volumen, sesion)
        segunda = sesiones.guardar(self.v2, self.volumen, sesion)
        self.assertNotEqual(carpeta, segunda)
        volumen, recuperada = sesiones.recuperar(self.v2)
        np.testing.assert_array_equal(volumen, self.volumen)
        self.assertEqual(recuperada["puntos"], sesion["puntos"])
        self.assertEqual(recuperada["propagacion"], sesion["propagacion"])
        self.assertFalse(recuperada["incorporado_a_v1"])
        self.assertIsNone(recuperada["suavizado"])
        self.assertTrue((segunda / "superficie-3d.html").is_file())
        for p, resumen in previos.items():
            self.assertEqual(huella(p), resumen)
        (segunda / "mascara.tif").write_bytes(b"cambiada")
        with self.assertRaisesRegex(ValueError, "ha cambiado"):
            sesiones.recuperar(self.v2)

    def test_comparacion(self):
        """La máscara sin suavizar se conserva junto a la variante y su cambio de volumen."""
        carpeta = sesiones.guardar(self.v2, self.volumen, {}, sigma_um=.1)
        np.testing.assert_array_equal(tifffile.imread(carpeta / "mascara.tif"), self.volumen)
        self.assertTrue((carpeta / "mascara-suavizada.tif").is_file())
        informe = json.loads((carpeta / "comparacion-suavizado.json").read_text())
        self.assertIn("cambio_volumen_porcentaje", informe)
        self.assertEqual(informe["estado_revision"], "pendiente")

    def test_exclusion3d(self):
        """No se guarda una segmentación vacía, de varios IDs o dentro de la exclusión."""
        for mascara in (self.volumen * 0, self.volumen * 2, self.volumen[1:]):
            with self.assertRaises(ValueError):
                sesiones.guardar(self.v2, mascara, {})
        exclusion = tifffile.imread(self.v2 / "exclusion.tif")
        exclusion[2, 2] = 1
        tifffile.imwrite(self.v2 / "exclusion.tif", exclusion)
        self.version["archivos"]["exclusion.tif"] = huella(self.v2 / "exclusion.tif")
        (self.v2 / "version-2.json").write_text(json.dumps(self.version))
        with self.assertRaisesRegex(ValueError, "excluida"):
            sesiones.guardar(self.v2, self.volumen, {})


class PruebasSuavizado(unittest.TestCase):
    def test_recorte_equivalente(self):
        """Limitar la memoria conserva el resultado del cálculo sobre el campo completo."""
        from scipy import ndimage as ndi

        for borde in (False, True):
            for sigma in (.15, .4):
                mascara = np.zeros((15, 45, 55), dtype=np.uint8)
                mascara[3:12, 15:25, slice(0, 12) if borde else slice(20, 35)] = 1
                mascara[7] = 0
                espaciado = np.array([.7, .2, .1])
                original = mascara.astype(bool)
                margen = np.ceil(4*sigma/espaciado).astype(int)+1
                acolchada = np.pad(original, [(int(n), int(n)) for n in margen])
                distancias = (ndi.distance_transform_edt(acolchada, sampling=espaciado)
                              - ndi.distance_transform_edt(~acolchada, sampling=espaciado))
                campo = ndi.gaussian_filter(distancias, sigma=sigma/espaciado)
                region = tuple(slice(int(n), int(n+l)) for n, l in zip(margen, original.shape))
                referencia = campo[region] > 0
                referencia[~original.any(axis=(1, 2))] = False
                actual, _ = comparar(mascara, espaciado, sigma)
                np.testing.assert_array_equal(actual, referencia)

    def test_memoria(self):
        """La falta de memoria detiene el derivado antes de crear las matrices de distancias."""
        mascara = np.zeros((5, 9, 11), dtype=np.uint8)
        mascara[1:4, 2:5, 2:5] = 1
        with patch('topografia_celular.medicion.suavizado.Path.read_text', return_value='MemAvailable: 1 kB\n'), \
                patch('topografia_celular.medicion.suavizado.ndi.distance_transform_edt') as distancias:
            with self.assertRaises(MemoryError):
                comparar(mascara, [1, 1, 1], .15)
            distancias.assert_not_called()

    def test_escala(self):
        """Sigma se convierte por eje según el espaciado y el volumen usa el tamaño del vóxel."""
        mascara = np.zeros((15, 25, 25), dtype=np.uint32)
        mascara[3:12, 3:22, 3:22] = 1
        _, informe = comparar(mascara, (1., .2, .1), .2)
        np.testing.assert_allclose(informe["sigma_voxeles_zyx"], [.2, 1., 2.])
        self.assertAlmostEqual(informe["volumen_original_um3"], mascara.sum() * .02)

    def test_hueco(self):
        """El suavizado no completa una capa ausente ni modifica su máscara de entrada."""
        mascara = np.zeros((9, 15, 15), dtype=np.uint32)
        mascara[1:8, 2:13, 2:13] = 1
        mascara[4] = 0
        copia = mascara.copy()
        propuesta, _ = comparar(mascara, (.3, .1, .1), .15)
        self.assertFalse(propuesta[4].any())
        np.testing.assert_array_equal(mascara, copia)
