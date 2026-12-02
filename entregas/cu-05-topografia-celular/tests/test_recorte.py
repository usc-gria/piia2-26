"""Recorte manual de planos Z: preparación de la página y aplicación de las decisiones."""

import json
from pathlib import Path
import tempfile
import unittest

import numpy as np
from scipy import ndimage as ndi
import tifffile

from topografia_celular.cellpose.recorte import aplicar, aplicar_limites, preparar_pila
from topografia_celular.cellpose.refinado import ParametrosRefinado, ejecutar
from topografia_celular.cellpose.volumen import VolumenPreparado, guardar


def pila_refinada(raiz: Path) -> Path:
    """Dos núcleos lejos de los bordes, refinados sin umbral de intensidad."""
    etiquetas = np.zeros((20, 40, 60), dtype=np.uint16)
    z, y, x = np.ogrid[:20, :40, :60]
    etiquetas[((z - 10) / 6) ** 2 + ((y - 20) / 10) ** 2 + ((x - 15) / 10) ** 2 <= 1] = 1
    etiquetas[((z - 10) / 6) ** 2 + ((y - 20) / 10) ** 2 + ((x - 45) / 10) ** 2 <= 1] = 2
    senal = ndi.gaussian_filter((etiquetas > 0).astype(np.float32), 1)
    preparado = VolumenPreparado(senal, np.zeros((40, 60), bool), (1.0, 0.25, 0.25), {})
    procedencia = {"pila": "control raw", "carpeta": "control raw", "recorte_px_nativos_zyx": None,
                   "espaciado_trabajo_um_zyx": (1.0, 0.25, 0.25)}
    origen = raiz / "cellpose3d"
    guardar(origen, preparado, etiquetas, np.empty(0), np.empty(0), procedencia)
    ejecutar(origen, parametros=ParametrosRefinado(fraccion_intensidad=None, volumen_minimo_um3=1))
    return origen


class PruebasRecorte(unittest.TestCase):
    def test_limites(self):
        """Se quitan los planos fuera del intervalo, se borra el descartado y no se añade nada."""
        etiquetas = np.zeros((6, 4, 4), dtype=np.uint16)
        etiquetas[1:5, :2] = 1
        etiquetas[1:5, 2:] = 2
        resultado = aplicar_limites(etiquetas, {1: {"estado": "ajustado", "z_inicio": 2, "z_fin": 3},
                                                2: {"estado": "descartado"}})
        self.assertEqual(sorted(np.flatnonzero((resultado == 1).any(axis=(1, 2)))), [2, 3])
        self.assertFalse((resultado == 2).any())
        self.assertTrue(np.all((resultado == 0) | (resultado == etiquetas)))
        with self.assertRaises(ValueError):
            aplicar_limites(etiquetas, {1: {"estado": "ajustado", "z_inicio": 4, "z_fin": 2}})

    def test_preparar_y_aplicar(self):
        """La página recibe los núcleos admitidos; aplicar escribe una carpeta nueva con el volumen recortado."""
        with tempfile.TemporaryDirectory() as temporal:
            origen = pila_refinada(Path(temporal))
            datos = preparar_pila(origen, "refinado-sin-recorte")
            self.assertEqual([n["id"] for n in datos["nucleos"]], [1, 2])
            n1 = datos["nucleos"][0]
            self.assertEqual(len(n1["perfil"]), n1["z_ventana"][1] - n1["z_ventana"][0] + 1)
            self.assertTrue(n1["xz"].startswith("data:image/png;base64,"))

            z0, z1 = n1["z_refinado"]
            recortes = {"version": 1, "pilas": {"control raw": {
                "refinado": datos["refinado"], "sha256_refinado": datos["sha256_refinado"],
                "nucleos": {"1": {"estado": "ajustado", "z_inicio": z0 + 2, "z_fin": z1 - 2},
                            "2": {"estado": "descartado"}}}}}
            ruta = Path(temporal) / "recortes.json"
            ruta.write_text(json.dumps(recortes))
            (resultado,) = aplicar(ruta)

            salida = origen / "recorte-manual-sin-recorte"
            etiquetas = tifffile.imread(salida / "etiquetas-refinadas.tif")
            planos = np.flatnonzero((etiquetas == 1).any(axis=(1, 2)))
            self.assertEqual([planos[0], planos[-1]], [z0 + 2, z1 - 2])
            self.assertFalse((etiquetas == 2).any())
            fila = resultado["nucleos"][0]
            self.assertLess(fila["volumen_despues_um3"], fila["volumen_antes_um3"])
            with self.assertRaises(ValueError):
                aplicar(ruta)

    def test_refinado_cambiado(self):
        """Si el refinado cambia después de preparar la página, no se aplican los recortes."""
        with tempfile.TemporaryDirectory() as temporal:
            origen = pila_refinada(Path(temporal))
            datos = preparar_pila(origen, "refinado-sin-recorte")
            ruta = Path(temporal) / "recortes.json"
            ruta.write_text(json.dumps({"pilas": {"control raw": {
                "refinado": datos["refinado"], "sha256_refinado": "0" * 64,
                "nucleos": {"1": {"estado": "descartado"}}}}}))
            with self.assertRaises(ValueError):
                aplicar(ruta)


if __name__ == "__main__":
    unittest.main()
