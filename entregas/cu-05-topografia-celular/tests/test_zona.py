"""Zona grabada: pertenencia de centroides, validación y aplicación sobre una pila refinada."""

import json
from pathlib import Path
import tempfile
import unittest

from test_recorte import pila_refinada
from topografia_celular.cellpose.zona import aplicar, dentro, en_zona, preparar_pila, validar_zona


class PruebasZona(unittest.TestCase):
    def test_poligono_concavo(self):
        """Un punto en la muesca de una «U» queda fuera; los de los brazos, dentro."""
        u = [[0, 0], [10, 0], [10, 10], [0, 10], [0, 7], [8, 7], [8, 3], [0, 3]]
        self.assertTrue(dentro((5, 1.5), u))
        self.assertTrue(dentro((5, 8.5), u))
        self.assertFalse(dentro((5, 5), u))
        self.assertFalse(dentro((12, 5), u))

    def test_modos(self):
        """«todo» admite cualquier núcleo, «excluir» ninguno y varios polígonos se suman."""
        punto = (5, 5)
        self.assertTrue(en_zona(punto, {"modo": "todo", "poligonos": []}))
        self.assertFalse(en_zona(punto, {"modo": "excluir", "poligonos": []}))
        cuadrados = [[[0, 0], [2, 0], [2, 2], [0, 2]], [[4, 4], [6, 4], [6, 6], [4, 6]]]
        self.assertTrue(en_zona(punto, {"modo": "poligonos", "poligonos": cuadrados}))
        self.assertFalse(en_zona((3, 3), {"modo": "poligonos", "poligonos": cuadrados}))

    def test_validacion(self):
        """Se rechazan modos desconocidos, polígonos degenerados y vértices fuera del campo."""
        campo = (10.0, 15.0)
        for zona in ({"modo": "otro"}, {"modo": "poligonos", "poligonos": []},
                     {"modo": "todo", "poligonos": [[[0, 0], [1, 0], [1, 1]]]},
                     {"modo": "poligonos", "poligonos": [[[0, 0], [1, 1]]]},
                     {"modo": "poligonos", "poligonos": [[[0, 0], [11, 0], [11, 5]]]}):
            with self.subTest(zona=zona), self.assertRaises(ValueError):
                validar_zona(zona, campo)
        valida = validar_zona({"modo": "poligonos", "poligonos": [[[0, 0], [10, 0], [10, 7.5]]]}, campo)
        self.assertEqual(valida["nota"], "")

    def test_preparar_y_aplicar(self):
        """Un polígono sobre la mitad izquierda deja dentro solo el núcleo de ese lado."""
        with tempfile.TemporaryDirectory() as temporal:
            salidas = Path(temporal)
            origen = pila_refinada(salidas / "datos" / "7-um" / "surcos" / "pila")
            datos = preparar_pila(origen, "refinado-sin-recorte")
            self.assertEqual(datos["condicion"], "surcos")
            self.assertEqual(datos["campo_um_yx"], [10.0, 15.0])
            centros = {n["id"]: n["yx_um"] for n in datos["nucleos"]}
            self.assertAlmostEqual(centros[1][1], 3.875, delta=0.01)
            self.assertAlmostEqual(centros[2][1], 11.375, delta=0.01)

            zonas = salidas / "zonas.json"
            zonas.write_text(json.dumps({"pilas": {"control raw": {
                "modo": "poligonos", "poligonos": [[[0, 0], [10, 0], [10, 7.5], [0, 7.5]]]}}}))
            registro = salidas / "zonas-surcos.json"
            (fila,) = aplicar(zonas, "refinado-sin-recorte", salidas, registro)
            self.assertEqual((fila["dentro"], fila["fuera"]), ([1], [2]))
            guardado = json.loads((origen / "zona-surcos.json").read_text())
            self.assertEqual(guardado["dentro"], [1])
            self.assertEqual(json.loads(registro.read_text())["pilas"]["control raw"]["condicion"], "surcos")

            zonas.write_text(json.dumps({"pilas": {"otra pila": {"modo": "todo"}}}))
            with self.assertRaisesRegex(ValueError, "otra pila"):
                aplicar(zonas, "refinado-sin-recorte", salidas, registro)


if __name__ == "__main__":
    unittest.main()
