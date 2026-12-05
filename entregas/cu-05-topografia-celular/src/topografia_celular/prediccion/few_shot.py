"""Preparar y comprobar localmente el primer contrato few-shot de volúmenes."""

import argparse
import json
import math
from pathlib import Path

from ..configuracion import TEMPORALES
from ..datos.archivos import guardar_json


MODELO = "openai/gpt-oss-20b"
ESQUEMA = {
    "type": "object",
    "properties": {
        "estado": {"type": "string", "enum": ["prediccion", "datos_insuficientes"]},
        "volumen_tramo_um3": {"type": ["number", "null"]},
        "ejemplos_usados": {"type": "array", "items": {"type": "string"}},
        "explicacion": {"type": "string"},
        "motivo": {"type": ["string", "null"]},
    },
    "required": ["estado", "volumen_tramo_um3", "ejemplos_usados", "explicacion", "motivo"],
    "additionalProperties": False,
}


def positivo(valor) -> bool:
    if type(valor) not in (float, int) or valor <= 0:
        return False
    try:
        return math.isfinite(valor)
    except OverflowError:
        return False


def descriptor(caso: dict) -> dict:
    """Aceptar solo los campos que describen el patrón, con tamaño y dimensión ligados."""
    patron = caso["patron"]
    tipo, dimension, medida = (patron[campo] for campo in ("tipo", "dimension", "medida_um"))
    if not isinstance(tipo, str) or not tipo.strip():
        raise ValueError("Falta el tipo de patrón.")
    if tipo == "liso":
        if dimension is not None or medida is not None:
            raise ValueError("La dimensión y la medida nominal no aplican al control liso.")
    elif not isinstance(dimension, str) or not dimension.strip() or not positivo(medida):
        raise ValueError("El patrón requiere una dimensión documentada y una medida positiva en µm.")
    return {"tipo": tipo, "dimension": dimension, "medida_um": medida}


def preparar_solicitud(ejemplos: list[dict], consulta: dict, k: int) -> dict:
    """Construir un prompt de volumen sin exponer la respuesta de la consulta."""
    if type(k) is not int or not 1 <= k <= len(ejemplos):
        raise ValueError("No hay suficientes ejemplos para el valor de k.")
    elegidos = ejemplos[:k]
    if any(not isinstance(caso.get(campo), str) or not caso[campo].strip()
           for caso in [*elegidos, consulta] for campo in ("id_muestra", "grupo", "bloque")):
        raise ValueError("Cada caso requiere identificadores de muestra, grupo y bloque.")
    grupos = {ejemplo["grupo"] for ejemplo in elegidos}
    identificadores = {ejemplo["id_muestra"] for ejemplo in elegidos}
    if (consulta["grupo"] in grupos or consulta["id_muestra"] in identificadores
            or len(grupos) != k or len(identificadores) != k):
        raise ValueError("Los ejemplos y la consulta deben pertenecer a muestras y grupos distintos.")
    profundidad = consulta["profundidad_um"]
    if not positivo(profundidad):
        raise ValueError("La profundidad de medida debe ser positiva y finita.")
    contexto = []
    for ejemplo in elegidos:
        volumen = ejemplo["volumen_tramo_um3"]
        if (ejemplo["bloque"] != consulta["bloque"] or ejemplo["profundidad_um"] != profundidad
                or not positivo(volumen)):
            raise ValueError("Cada ejemplo debe tener el mismo bloque y protocolo de medida que la consulta.")
        # Cada tipo celular tiene un solo ancho de surco: mezclar tipos haría pasar
        # la diferencia entre células por un efecto de la topografía.
        if ejemplo.get("tipo_celular") != consulta.get("tipo_celular"):
            raise ValueError("Los ejemplos deben ser del mismo tipo celular que la consulta.")
        contexto.append({"id_muestra": ejemplo["id_muestra"], "patron": descriptor(ejemplo),
                         "volumen_tramo_um3": volumen})
    contenido = {"objetivo": {"medida": "volumen_tramo_um3", "profundidad_um": profundidad},
                 "ejemplos": contexto, "consulta": {"patron": descriptor(consulta)}}
    return {
        "modelo": MODELO,
        "k": k,
        "bloque": consulta["bloque"],
        "id_consulta": consulta["id_muestra"],
        "mensajes": [
            {"role": "system", "content": (
                "Estima la mediana por muestra del volumen del tramo nuclear en µm³ "
                "a la profundidad indicada. Usa los ejemplos aportados. Si no hay base "
                "para estimar, devuelve datos_insuficientes, con volumen nulo y motivo. "
                "Identifica los ejemplos usados y explica brevemente tu respuesta."
            )},
            {"role": "user", "content": json.dumps(contenido, ensure_ascii=False, allow_nan=False)},
        ],
        "formato_respuesta": {"type": "json_schema", "json_schema": {
            "name": "volumen_nuclear_por_tramo", "strict": True, "schema": ESQUEMA,
        }},
    }


def validar_respuesta(texto: str, solicitud: dict) -> dict:
    """Verificar el contrato y rechazar números o ejemplos sin respaldo en la solicitud."""
    respuesta = json.loads(texto)
    if not isinstance(respuesta, dict) or set(respuesta) != set(ESQUEMA["required"]):
        raise ValueError("La respuesta no contiene los campos del esquema.")
    contenido = json.loads(solicitud["mensajes"][1]["content"])
    disponibles = {ejemplo["id_muestra"] for ejemplo in contenido["ejemplos"]}
    usados = respuesta["ejemplos_usados"]
    if not isinstance(usados, list) or any(not isinstance(e, str) or e not in disponibles for e in usados):
        raise ValueError("La respuesta cita ejemplos ajenos a la solicitud.")
    if (len(usados) != len(set(usados)) or not isinstance(respuesta["explicacion"], str)
            or not respuesta["explicacion"].strip()):
        raise ValueError("La explicación o la lista de ejemplos no es válida.")
    estado, volumen, motivo = (respuesta[c] for c in ("estado", "volumen_tramo_um3", "motivo"))
    if estado == "prediccion" and positivo(volumen) and usados and motivo is None:
        return respuesta
    if estado == "datos_insuficientes" and volumen is None and isinstance(motivo, str) and motivo.strip():
        return respuesta
    raise ValueError("El estado, el volumen o el motivo no cumplen el contrato.")


def demo(salida: Path) -> None:
    """Mostrar dos tamaños de contexto con datos y respuestas sintéticos."""
    ejemplos = [
        {"id_muestra": "sim-01", "grupo": "sim-A", "bloque": "sintetico", "profundidad_um": 7,
         "patron": {"tipo": "liso", "dimension": None, "medida_um": None}, "volumen_tramo_um3": 530},
        {"id_muestra": "sim-02", "grupo": "sim-B", "bloque": "sintetico", "profundidad_um": 7,
         "patron": {"tipo": "surcos", "dimension": "anchura", "medida_um": 12}, "volumen_tramo_um3": 482},
    ]
    consulta = {"id_muestra": "sim-03", "grupo": "sim-C", "bloque": "sintetico", "profundidad_um": 7,
                "patron": {"tipo": "surcos", "dimension": "anchura", "medida_um": 10}}
    salida.mkdir(parents=True, exist_ok=True)
    for k in (1, 2):
        solicitud = preparar_solicitud(ejemplos, consulta, k)
        simulada = json.dumps({"estado": "prediccion", "volumen_tramo_um3": 500,
                               "ejemplos_usados": [e["id_muestra"] for e in ejemplos[:k]],
                               "explicacion": "Respuesta de prueba del contrato.", "motivo": None})
        guardar_json(salida / f"demo-k{k}.json", {
            "modo": "respuesta_simulada", "solicitud": solicitud, "respuesta_original": simulada,
            "respuesta_validada": validar_respuesta(simulada, solicitud),
        })


def principal() -> None:
    interfaz = argparse.ArgumentParser(description=__doc__)
    interfaz.add_argument("--salida", type=Path, default=TEMPORALES / "experimentos" / "few-shot-demo",
                          help="Carpeta para las dos trazas sintéticas.")
    opciones = interfaz.parse_args()
    demo(opciones.salida)
    print(f"Demo local con k=1 y k=2: {opciones.salida.resolve()}")


if __name__ == "__main__":
    principal()
