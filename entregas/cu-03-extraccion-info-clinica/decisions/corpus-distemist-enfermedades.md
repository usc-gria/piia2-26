# ADR: Incorporación de enfermedades con DisTEMIST

## Estado

Aceptada e implementada como flujo independiente del de PharmaCoNER.

## Contexto

El pipeline inicial priorizaba fármacos con PharmaCoNER. Para ampliar el trabajo a enfermedades sin mezclar categorías ni protocolos de evaluación, se inspeccionó DisTEMIST, corpus en español con menciones de enfermedad, offsets y correspondencias SNOMED CT. La versión 5.1 distribuida en Zenodo presenta anotaciones TSV y textos en archivos separados, mientras que PharmaCoNER se carga en formato BRAT.

## Decisión

- Añadir un cargador específico (`app/cu03/distemist.py`) que transforma TSV y textos en las estructuras `Document` y `Annotation` ya utilizadas por el pipeline.
- Mapear `ENFERMEDAD` a `disease`.
- Reutilizar el extractor de diccionario, el normalizador exacto, el JSON canónico y las métricas, entrenándolos únicamente con DisTEMIST `train`.
- Mantener un comando separado, `scripts/evaluate_distemist.py`, que evalúa en el conjunto anotado `test` y guarda el modelo opcionalmente para la demostración con `run_pipeline.py`.
- No transferir diccionarios ni códigos entre corpus. Los códigos concatenados con `+` se dejan sin código porque el contrato de salida representa un solo código por entidad.
- Si los offsets no coinciden exactamente, buscar la misma mención en una ventana de diez caracteres. Si no existe una subcadena contigua, registrar y excluir esa anotación del conjunto evaluable, sin alterar los archivos originales.

## Motivos y límites

La extensión demuestra que el flujo modular se puede adaptar a una segunda clase clínica y a otro formato de corpus con cambios concentrados en la carga y el mapeo. También da cobertura real a `disease`, categoría admitida por el esquema JSON actual.

La distribución usada no proporciona una partición `dev` separada. Por ello, el comando fija los valores por defecto del baseline (`min_precision=0.5`, `min_agreement=0.8`), entrena con `train` y reserva `test` para evaluación final; no se ajustan parámetros con sus resultados.

## Resultado inicial

Con DisTEMIST 5.1, entrenando en `train` y evaluando una vez en `test`:

- Detección de `disease`: precisión 0,579, recall 0,389, F1 estricto 0,466 (2.596 menciones gold consideradas; dos anotaciones con comillas internas no pudieron representarse como span continuo y se excluyeron).
- Normalización aislada de las menciones gold con código único: exactitud top-1 0,380 y cobertura 0,382.
- Normalización en cascada para menciones correctamente extraídas: exactitud top-1 0,927 y cobertura 0,932.
- JSON validado: 250/250 documentos.

El resultado es una línea base funcional, no una afirmación de rendimiento suficiente. El informe local detallado se genera en `app/reports/distemist/eval-test.md`.

## Consecuencias

- La implementación y las métricas de enfermedades quedan separadas de las de fármacos.
- `Pipeline.train` permite un mapeo de etiquetas específico y guarda dicho mapeo junto al modelo para que la inferencia posterior emita `disease` en JSON.
- Quedan fuera de esta ampliación síntomas, procedimientos, negación, temporalidad y generación FHIR.

## Referencias

- DisTEMIST en Zenodo: https://zenodo.org/records/7614764
- Descripción y formato del subtask de linking: https://temu.bsc.es/distemist/distemist-linking/
- Especificación de extracción: [`../specs/extraccion-entidades.md`](../specs/extraccion-entidades.md)
- Especificación de evaluación: [`../specs/evaluacion-resultados.md`](../specs/evaluacion-resultados.md)
