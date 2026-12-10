"""Separación de ejemplos y consulta, y validación de respuestas sintéticas."""

import json
from pathlib import Path
import tempfile
import unittest

from topografia_celular.prediccion.few_shot import demo, preparar_solicitud, validar_respuesta


class PruebasFewShot(unittest.TestCase):
    def setUp(self):
        patron = {"tipo": "surcos", "dimension": "anchura", "medida_um": 12}
        comun = {"bloque": "sintetico", "profundidad_um": 7, "patron": patron}
        self.ejemplos = [
            {**comun, "id_muestra": "A", "grupo": "G1", "volumen_tramo_um3": 510},
            {**comun, "id_muestra": "B", "grupo": "G2", "volumen_tramo_um3": 470},
        ]
        self.consulta = {**comun, "id_muestra": "C", "grupo": "G3", "volumen_tramo_um3": 901}
        self.respuesta = {
            "estado": "prediccion", "volumen_tramo_um3": 500,
            "ejemplos_usados": ["A"], "explicacion": "Ejemplo sintético.", "motivo": None,
        }

    def test_contexto(self):
        """La consulta conserva su patrón y su medida observada queda fuera del prompt."""
        for k in (1, 2):
            solicitud = preparar_solicitud(self.ejemplos, self.consulta, k)
            datos = json.loads(solicitud["mensajes"][1]["content"])
            self.assertEqual([e["id_muestra"] for e in datos["ejemplos"]], ["A", "B"][:k])
            self.assertEqual(datos["consulta"], {"patron": self.consulta["patron"]})
            self.assertNotIn("901", solicitud["mensajes"][1]["content"])

    def test_grupo(self):
        """Una muestra con otro ID pero relacionada con la consulta no sirve de ejemplo."""
        self.consulta["grupo"] = "G2"
        with self.assertRaisesRegex(ValueError, "grupos distintos"):
            preparar_solicitud(self.ejemplos, self.consulta, 2)

    def test_protocolo(self):
        """Las medidas de dos profundidades distintas no entran en el mismo prompt."""
        self.ejemplos[1]["profundidad_um"] = 8
        with self.assertRaisesRegex(ValueError, "mismo bloque y protocolo"):
            preparar_solicitud(self.ejemplos, self.consulta, 2)

    def test_tipo_celular(self):
        """Un ejemplo de otro tipo celular no entra aunque comparta bloque y protocolo."""
        for caso in (*self.ejemplos, self.consulta):
            caso["tipo_celular"] = "macrófago murino RAW 264.7"
        preparar_solicitud(self.ejemplos, self.consulta, 2)
        self.ejemplos[1]["tipo_celular"] = "fibroblasto dérmico humano (HDF)"
        with self.assertRaisesRegex(ValueError, "mismo tipo celular"):
            preparar_solicitud(self.ejemplos, self.consulta, 2)

    def test_respuesta(self):
        """El contrato admite una abstención válida y detecta valores y citas inválidas."""
        solicitud = preparar_solicitud(self.ejemplos, self.consulta, 1)
        self.assertEqual(validar_respuesta(json.dumps(self.respuesta), solicitud), self.respuesta)
        abstencion = {**self.respuesta, "estado": "datos_insuficientes",
                      "volumen_tramo_um3": None, "motivo": "Patrón sin ejemplo comparable."}
        self.assertEqual(validar_respuesta(json.dumps(abstencion), solicitud), abstencion)
        for cambios in ({"ejemplos_usados": ["B"]}, {"volumen_tramo_um3": -5},
                        {"volumen_tramo_um3": True}, {"volumen_tramo_um3": float("inf")}):
            with self.subTest(cambios=cambios), self.assertRaises(ValueError):
                validar_respuesta(json.dumps({**self.respuesta, **cambios}), solicitud)

    def test_demo(self):
        """Se generan las dos trazas locales, marcadas como respuestas simuladas."""
        with tempfile.TemporaryDirectory() as directorio:
            salida = Path(directorio)
            demo(salida)
            for k in (1, 2):
                traza = json.loads((salida / f"demo-k{k}.json").read_text())
                self.assertEqual(traza["modo"], "respuesta_simulada")
                self.assertEqual(len(traza["respuesta_validada"]["ejemplos_usados"]), k)


if __name__ == "__main__":
    unittest.main()
