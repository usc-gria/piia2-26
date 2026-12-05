"""Casquetes en Z: límites por área, recorte sin añadir vóxeles y marcas de revisión."""

import json
from pathlib import Path
import tempfile
import unittest

import numpy as np
import tifffile

from test_recorte import pila_refinada
from topografia_celular.cellpose.recorte import preparar_pila
from topografia_celular.cellpose.casquetes import (
    ParametrosCasquetes, ejecutar, irregularidades, limites_sin_casquetes, quitar)


def nucleo_con_casquete() -> tuple[np.ndarray, list[dict]]:
    """Cilindro de 6 planos con una lámina desplazada de 2 × 2 píxeles encima y otra debajo."""
    etiquetas = np.zeros((10, 30, 30), dtype=np.uint16)
    y, x = np.ogrid[:30, :30]
    disco = (y - 15) ** 2 + (x - 15) ** 2 <= 36
    etiquetas[2:8][:, disco] = 1
    etiquetas[1, 20:22, 15:17] = 1      # dentro del disco del plano 2, pero desplazada
    etiquetas[8, 10:12, 15:17] = 1
    fila = {"id": 1, "estado": "medible", "incidencias": [], "volumen_refinado_um3": float((etiquetas == 1).sum()),
            "z_refinado": [1, 8]}
    return etiquetas, [fila]


class PruebasCasquetes(unittest.TestCase):
    def test_limites(self):
        """Se quitan los planos pequeños de cada extremo, pero nunca por debajo del mínimo de planos."""
        parametros = ParametrosCasquetes(fraccion_area=0.10, planos_minimos=3)
        self.assertEqual(limites_sin_casquetes([0, 2, 50, 100, 60, 5, 0], parametros), (2, 4))
        self.assertEqual(limites_sin_casquetes([5, 100, 5], parametros), (0, 2))
        minimo_2 = ParametrosCasquetes(planos_minimos=2)
        self.assertEqual(limites_sin_casquetes([1, 2, 100, 3], minimo_2), (2, 3))
        self.assertEqual(limites_sin_casquetes([3, 2, 100, 1], minimo_2), (1, 2))

    def test_quitar(self):
        """Las láminas de los extremos desaparecen de las dos máscaras y el resto queda intacto."""
        etiquetas, filas = nucleo_con_casquete()
        suavizadas = etiquetas.copy()
        refinadas, suaves, (fila,) = quitar(etiquetas, suavizadas, filas, (1.0, 0.25, 0.25))
        self.assertEqual(fila["z_refinado"], [2, 7])
        self.assertEqual((fila["casquetes"]["planos_abajo"], fila["casquetes"]["planos_arriba"]), (1, 1))
        for resultado in (refinadas, suaves):
            self.assertFalse(resultado[[1, 8]].any())
            np.testing.assert_array_equal(resultado[2:8], etiquetas[2:8])
        self.assertTrue(np.all((refinadas == 0) | (refinadas == etiquetas)))
        self.assertLess(fila["casquetes"]["cambio_volumen_porcentaje"], 0)
        self.assertEqual(fila["analisis"], "admitido")

    def test_marcas(self):
        """Un plano desplazado en medio del núcleo y un pico de área piden revisión."""
        mascara = np.zeros((5, 30, 30), bool)
        for z in range(5):
            mascara[z, 10:16, 10:16] = True
        mascara[2, 10:16, 20:26] = True     # el plano central es el doble y su centroide se desplaza
        incidencias, medidas = irregularidades(mascara, (0.5, 0.5), ParametrosCasquetes())
        self.assertEqual(set(incidencias), {"salto_lateral_entre_planos", "pico_de_area_intermedio"})
        self.assertAlmostEqual(medidas["pico_area_intermedio"], 2.0)

    def test_ejecutar(self):
        """La carpeta nueva conserva el formato del refinado y la referencia a su origen."""
        with tempfile.TemporaryDirectory() as temporal:
            origen = pila_refinada(Path(temporal)) / "refinado-sin-recorte"
            resultado = ejecutar(origen)
            salida = origen.parent / "sin-casquetes-sin-recorte"
            informe = json.loads((salida / "refinado.json").read_text())
            self.assertEqual(informe["metodo"], "sin_casquetes")
            self.assertEqual(set(informe["archivos"]), {"etiquetas-refinadas.tif", "etiquetas-suavizadas.tif"})
            antes = tifffile.imread(origen / "etiquetas-refinadas.tif")
            despues = tifffile.imread(salida / "etiquetas-refinadas.tif")
            self.assertTrue(np.all((despues == 0) | (despues == antes)))
            self.assertEqual(len(resultado["objetos"]), 2)
            with self.assertRaises(ValueError):
                ejecutar(origen)

            # La página de revisión recibe la superficie y los vóxeles quitados para la vista 3D.
            datos = preparar_pila(origen.parent, "sin-casquetes-sin-recorte")
            n1 = datos["nucleos"][0]
            self.assertTrue(n1["superficie"])
            self.assertEqual(bool(n1["casquetes_quitados"]),
                             n1["casquetes"]["planos_abajo"] + n1["casquetes"]["planos_arriba"] > 0)
            self.assertEqual(preparar_pila(origen.parent, "sin-casquetes-sin-recorte", solo_revisar=True)["nucleos"], [])


if __name__ == "__main__":
    unittest.main()
