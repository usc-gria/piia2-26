"""TIFF directo, separación por núcleo y admisión explícita de medidas μSAM."""

import csv
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

import numpy as np
import tifffile

from topografia_celular.microsam import anotacion3d, sesiones
from topografia_celular.microsam.caja import limite_primer_contorno
from topografia_celular.microsam.entrada import preparar
from topografia_celular.datos.archivos import huella
from test_procesamiento import crear_pila


class PruebasSeleccion(unittest.TestCase):
    def setUp(self):
        self.temporal = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporal.cleanup)
        self.raiz = Path(self.temporal.name)
        self.datos = self.raiz / 'datos'
        self.origen = crear_pila(self.datos, 'surcos 8')
        xml = self.origen / 'captura.xml'
        arbol = ET.parse(xml)
        z = next(d for d in arbol.getroot().iter('DimensionDescription') if d.get('DimID') == '3')
        z.set('NumberOfElements', '5')
        z.set('Length', '0.000002')
        arbol.write(xml)
        xml.write_text(xml.read_text().replace('DAPI', 'ALEXA 405'))
        for p in list(self.origen.glob('*.tif')):
            p.rename(p.with_name(p.name.replace('_SV', '')))
        for z in (3, 4):
            tifffile.imwrite(self.origen / f'captura_z{z:02d}_ch00.tif',
                             np.arange(99, dtype=np.uint8).reshape(9, 11) + z)
        self.salida = self.raiz / 'seleccion'
        self.mascara = np.zeros((5, 9, 11), dtype=np.uint32)
        self.mascara[1:4, 2:5, 2:5] = 1

    def preparar(self):
        return preparar(self.origen, self.salida)

    def filas(self, nombre='medidas-nucleos.csv'):
        with (self.salida / nombre).open(newline='') as archivo:
            return list(csv.DictReader(archivo))

    def test_prediccion_acotada(self):
        """La primera caja acota la máscara sin añadir píxeles en su interior."""
        primera = [[2, 2, 2], [2, 2, 4], [2, 4, 4], [2, 4, 2]]
        segunda = [[3, 1, 1], [3, 1, 6], [3, 6, 6], [3, 6, 1]]
        limite = limite_primer_contorno([("rectangle", primera), ("rectangle", segunda)], (9, 11))
        mascara = np.ones((9, 11), dtype=bool)
        mascara[2, 2] = False
        limite.recortar(mascara)
        esperada = self.mascara[2].copy()
        esperada[2, 2] = 0
        np.testing.assert_array_equal(mascara, esperada)

    def test_guardado_acotado(self):
        """Una máscara previa se mide y se guarda dentro de la caja en todos los cortes."""
        self.preparar()
        original = self.mascara.copy()
        original[1:4, 1:6, 1:6] = 1
        caja = {"tipo": "rectangle", "vertices": [[2, 2, 2], [2, 2, 4], [2, 4, 4], [2, 4, 2]]}
        guardado = sesiones.guardar(self.salida, original, {"cajas": [caja]}, nucleo=1)
        np.testing.assert_array_equal(tifffile.imread(guardado / "mascara.tif"), self.mascara)
        self.assertEqual(original.sum(), 75)
        self.assertEqual(int(self.filas()[0]["n_voxeles"]), 27)
        self.assertEqual(json.loads((guardado / "sesion.json").read_text())["limite_yx_px"], [[2, 5], [2, 5]])

    def test_limites_rotados_y_concavos(self):
        """La elipse, el rectángulo girado y el polígono se recortan por su silueta."""
        girado = [[2, 1, 4], [2, 5, 8], [2, 7, 6], [2, 3, 2]]
        concavo = [[2, 1, 2], [2, 1, 8], [2, 4, 8], [2, 4, 5], [2, 7, 5], [2, 7, 2]]
        for tipo, vertices, pixel_fuera in (
                ("ellipse", girado, (5, 8)), ("rectangle", girado, (1, 2)),
                ("polygon", concavo, (6, 7))):
            with self.subTest(tipo=tipo):
                limite = limite_primer_contorno([(tipo, vertices)], (9, 11))
                mascara = np.ones((9, 11), dtype=bool)
                limite.recortar(mascara)
                self.assertTrue(mascara[4, 5])
                self.assertFalse(mascara[pixel_fuera])

    def test_sustituir_contorno_en_el_mismo_corte(self):
        """La última forma del primer corte sustituye al contorno dibujado antes."""
        rectangulo = [[2, 1, 1], [2, 1, 7], [2, 7, 7], [2, 7, 1]]
        elipse = [[2, 2, 2], [2, 2, 6], [2, 6, 6], [2, 6, 2]]
        limite = limite_primer_contorno([("rectangle", rectangulo), ("ellipse", elipse)], (9, 11))
        mascara = np.ones((9, 11), dtype=bool)
        limite.recortar(mascara)
        self.assertEqual(limite.tipo, "ellipse")
        self.assertTrue(mascara[4, 4])
        self.assertFalse(mascara[2, 2])

    def test_guardado_con_elipse(self):
        """Guardar una máscara antigua recorta también las esquinas dentro de su envolvente."""
        self.preparar()
        volumen = np.zeros_like(self.mascara)
        volumen[1:4, 1:8, 2:9] = 1
        caja = {"tipo": "ellipse", "vertices": [[2, 1, 4], [2, 5, 8], [2, 7, 6], [2, 3, 2]]}
        guardado = sesiones.guardar(self.salida, volumen, {"cajas": [caja]}, nucleo=1)
        extraida = tifffile.imread(guardado / "mascara.tif")
        limite = limite_primer_contorno([("ellipse", caja["vertices"])], volumen.shape[1:])
        self.assertFalse(limite.rebasa(extraida))
        self.assertTrue(extraida[1:4, 4, 5].all())
        self.assertFalse(extraida[1:4, 5, 8].any())
        self.assertTrue(volumen[1:4, 5, 8].all())

    def test_directa(self):
        """La señal sin _SV conserva píxeles, calibración y fluoróforo, sin inventar el patrón."""
        originales = {p: huella(p) for p in self.origen.iterdir() if p.is_file()}
        informe = self.preparar()
        self.assertEqual(informe['forma_zyx'], [5, 9, 11])
        np.testing.assert_allclose(informe['espaciado_um_zyx'], [.5, .1, .1])
        self.assertEqual(informe['canales_xml'][0]['fluoroforo'], 'ALEXA 405')
        self.assertIsNone(informe['medida_patron_um'])
        self.assertFalse((self.salida / 'cellpose-v1.tif').exists())
        self.assertTrue((self.salida / 'indice-3d.html').is_file())
        volumen = tifffile.imread(self.salida / 'senal.tif')
        for z in range(5):
            np.testing.assert_array_equal(volumen[z], tifffile.imread(self.origen / f'captura_z{z:02d}_ch00.tif'))
        self.assertEqual(self.preparar(), informe)
        for p, firma in originales.items():
            self.assertEqual(huella(p), firma)

    def test_integridad(self):
        """Cambiar un original o una preparación impide reutilizarla silenciosamente."""
        self.preparar()
        p = self.origen / 'captura_z00_ch00.tif'
        original = p.read_bytes()
        p.write_bytes(original + b'\0')
        with self.assertRaisesRegex(ValueError, 'otras entradas'):
            self.preparar()
        p.write_bytes(original)
        (self.salida / 'senal.tif').write_bytes(b'alterada')
        with self.assertRaisesRegex(ValueError, 'ha cambiado'):
            self.preparar()

    def test_modelo(self):
        """Retomar ViT-L conserva su modelo; cambiarlo no reutiliza una sesión de ViT-B."""
        informe = preparar(self.origen, self.salida, modelo='vit_l_lm')
        self.assertEqual(informe['modelo'], 'vit_l_lm')
        self.assertEqual(self.preparar(), informe)
        sesiones.guardar(self.salida, self.mascara, {}, nucleo=1)
        firma = huella(self.salida / 'version-2.json')
        with self.assertRaisesRegex(ValueError, 'modelo'):
            preparar(self.origen, self.salida, modelo='vit_b_lm')
        self.assertEqual(huella(self.salida / 'version-2.json'), firma)
        recuperada, _ = sesiones.recuperar(self.salida, 1)
        np.testing.assert_array_equal(recuperada, self.mascara)

    def test_surcos_confirmados(self):
        """Las dos carpetas originales de 8 se exportan como 7 sin perder su procedencia."""
        for original, etiqueta in (('8 um surcos raw', '7 um surcos raw'),
                                   ('8 um surcos raw 2', '7 um surcos raw 2')):
            self.origen = self.origen.rename(self.datos / original)
            argumentos = ['--datos', str(self.datos), '--pila', original,
                          '--modelo', 'vit_l_lm', '--solo-preparar']
            with patch.object(anotacion3d, 'SALIDAS', self.raiz / 'output'), redirect_stdout(io.StringIO()):
                self.assertEqual(anotacion3d.ejecutar(argumentos), 0)
            destino = self.raiz / 'output/datos/seleccion' / etiqueta.replace(' ', '-')
            informe = json.loads((destino / 'version-2.json').read_text())
            self.assertEqual(informe['pila'], etiqueta)
            self.assertEqual(informe['entrada'], str(self.origen))
            self.assertEqual(informe['modelo'], 'vit_l_lm')
            self.assertTrue((self.origen / 'captura_z00_ch00.tif').exists())

    def test_overlay(self):
        """Los overlays requieren selección explícita; se usa B y se respeta la exclusión."""
        for p in list(self.origen.glob('*.tif')):
            im = tifffile.imread(p)
            rgb = np.stack((np.zeros_like(im), np.zeros_like(im), im), axis=-1)
            tifffile.imwrite(p.with_name(p.name.replace('ch00', 'overlay')), rgb, photometric='rgb')
            p.unlink()
        with self.assertRaisesRegex(ValueError, 'azul-overlay'):
            self.preparar()
        with patch('topografia_celular.microsam.entrada.proponer_exclusion', return_value=(7, 9, 0, 2)):
            informe = preparar(self.origen, self.salida, 'azul-overlay')
        v = tifffile.imread(self.salida / 'senal.tif')
        self.assertFalse(v[:, 7:9, :2].any())
        self.assertEqual(v[0, 3, 4], 37)
        self.assertEqual(informe['senal'], 'azul-overlay')

    def test_secuencia(self):
        """Se rechazan cortes ausentes y un Z inicial inexistente antes de crear salidas."""
        with self.assertRaisesRegex(ValueError, 'no pertenece'):
            preparar(self.origen, self.salida, z=99)
        self.assertFalse(self.salida.exists())
        (self.origen / 'captura_z02_ch00.tif').unlink()
        with self.assertRaisesRegex(ValueError, 'exactamente'):
            self.preparar()
        self.assertFalse(self.salida.exists())

    def test_revisiones(self):
        """Cada núcleo se reanuda aparte y sus revisiones no duplican las filas de medidas."""
        self.preparar()
        primera = sesiones.guardar(self.salida, self.mascara, {}, nucleo=1)
        firma = huella(primera / 'mascara.tif')
        self.assertEqual(len(self.filas()), 1)
        self.assertFalse(self.filas('medidas-admitidas.csv'))
        segunda = sesiones.guardar(self.salida, self.mascara,
                                     {'estado_revision': 'admitida', 'nota': 'Revisado en Z'}, nucleo=1)
        otra = np.zeros_like(self.mascara)
        otra[1:4, 2:5, 7:9] = 1
        sesiones.guardar(self.salida, otra, {}, nucleo=2)
        self.assertEqual(len(self.filas()), 2)
        admitidas = self.filas('medidas-admitidas.csv')
        self.assertEqual(len(admitidas), 1)
        self.assertAlmostEqual(float(admitidas[0]['volumen_um3']), 27 * .005)
        self.assertIn('propuesta-002', admitidas[0]['propuesta'])
        recuperada, sesion = sesiones.recuperar(self.salida, 1)
        np.testing.assert_array_equal(recuperada, self.mascara)
        self.assertEqual(sesion['nota'], 'Revisado en Z')
        self.assertEqual(huella(primera / 'mascara.tif'), firma)
        self.assertTrue((segunda / 'superficie-3d.html').is_file())
        self.assertEqual(sesiones.siguiente_nucleo(self.salida, 1), 3)
        sesiones.guardar(self.salida, self.mascara, {'estado_revision': 'excluida'}, nucleo=1)
        self.assertFalse(self.filas('medidas-admitidas.csv'))

    def test_admision(self):
        """No se admiten objetos truncados, de un plano, con huecos o duplicados solapados."""
        self.preparar()
        borde = self.mascara.copy(); borde[0, 2:5, 2:5] = 1
        hueco = self.mascara.copy(); hueco[2] = 0
        plano = self.mascara.copy(); plano[[1, 3]] = 0
        for mascara in (borde, hueco, plano):
            with self.assertRaisesRegex(ValueError, 'No se puede admitir'):
                sesiones.guardar(self.salida, mascara, {'estado_revision': 'admitida'}, nucleo=1)
        self.assertFalse((self.salida / 'nucleos').exists())
        sesiones.guardar(self.salida, self.mascara, {'estado_revision': 'admitida'}, nucleo=1)
        with self.assertRaisesRegex(ValueError, 'solapa'):
            sesiones.guardar(self.salida, self.mascara, {'estado_revision': 'admitida'}, nucleo=2)

    def test_interrupcion(self):
        """Una propuesta interrumpida no sustituye la última revisión completa del núcleo."""
        self.preparar()
        completa = sesiones.guardar(self.salida, self.mascara, {}, nucleo=1)
        incompleta = completa.parent / 'propuesta-002'
        incompleta.mkdir(); (incompleta / 'mascara.tif').write_bytes(b'incompleta')
        mascara, _ = sesiones.recuperar(self.salida, 1)
        np.testing.assert_array_equal(mascara, self.mascara)
        sesiones.resumir_nucleos(self.salida)
        self.assertIn('propuesta-001', self.filas()[0]['propuesta'])

    def test_exportacion_fallida(self):
        """La máscara y los puntos se recuperan aunque falle una vista derivada."""
        self.preparar()
        puntos = {'coordenadas': [[2, 3, 3]], 'etiquetas': ['positive']}
        with patch.object(sesiones, 'vista', side_effect=RuntimeError('Fallo de vista')), \
                redirect_stdout(io.StringIO()):
            carpeta = sesiones.guardar(self.salida, self.mascara, {'puntos': puntos}, nucleo=1)
        mascara, sesion = sesiones.recuperar(self.salida, 1)
        np.testing.assert_array_equal(mascara, self.mascara)
        self.assertEqual(sesion['puntos'], puntos)
        self.assertEqual(sesion['estado_exportacion'], 'error')
        self.assertIn('Fallo de vista', sesion['error_exportacion'])
        self.assertTrue((carpeta / 'medidas.json').exists())
        self.assertEqual(len(self.filas()), 1)

    def test_suavizado_interrumpido(self):
        """Interrumpir el suavizado conserva un guardado básico completo y reanudable."""
        self.preparar()
        with patch.object(sesiones, 'comparar', side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                sesiones.guardar(self.salida, self.mascara, {'nota': 'Conservar'},
                                   nucleo=1, sigma_um=.15)
        mascara, sesion = sesiones.recuperar(self.salida, 1)
        np.testing.assert_array_equal(mascara, self.mascara)
        self.assertEqual(sesion['nota'], 'Conservar')
        self.assertEqual(sesion['estado_exportacion'], 'pendiente')
        self.assertEqual(len(self.filas()), 1)

    def test_terminal(self):
        """Preparar desde CLI no abre el anotador y no permite escribir dentro de los datos."""
        with patch.object(anotacion3d, 'abrir') as abrir, redirect_stdout(io.StringIO()):
            codigo = anotacion3d.ejecutar(['--datos', str(self.datos), '--pila', 'surcos 8',
                                          '--salida', str(self.salida), '--solo-preparar'])
        self.assertEqual(codigo, 0)
        abrir.assert_not_called()
        with redirect_stdout(io.StringIO()), patch('sys.stderr', new=io.StringIO()):
            with self.assertRaises(SystemExit):
                anotacion3d.ejecutar(['--datos', str(self.datos), '--pila', 'surcos 8',
                                     '--salida', str(self.origen / 'salida'), '--solo-preparar'])


if __name__ == '__main__':
    unittest.main()
