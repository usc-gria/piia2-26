# CU-03 — Código del pipeline de extracción clínica

Implementación del camino crítico descrito en `entregas/cu-03-extraccion-clinica/ARCHITECTURE.md`:

```
texto ─▶ cu03.corpus (BRAT) ─▶ cu03.ner ─▶ cu03.normalization ─▶ cu03.schema (JSON canónico) ─▶ cu03.evaluation
                                   ▲                                                            │
                                   └──────────────── app.py (Streamlit) ◀───────────────────────┘
```

## Puesta en marcha

```bash
uv sync --group dev                                       # o: pip install -r requirements.txt
python scripts/download_datasets.py                       # descarga PharmaCoNER en data/ (o descargar_datos.bat)
python scripts/download_datasets.py --dataset distemist   # descarga DisTEMIST en data/
python -m pytest                                          # 48 tests, sin necesidad del corpus (o ejecutar_tests.bat)
python scripts/evaluate.py                                # entrena en train, evalúa en dev (o evaluar.bat)
streamlit run app.py                                      # visualizador (o ejecutar_app.bat)
python -m streamlit run app.py                            # alternativa si no se encuentra streamlit
```

Procesar un texto:

```bash
python scripts/run_pipeline.py --text "Se pautó enoxaparina y omeprazol."
python scripts/evaluate.py --save-model models/baseline     # guarda el modelo
python scripts/run_pipeline.py --model models/baseline --file ejemplos/caso-sintetico.txt --out caso.json
```

## Estructura

| Ruta | Componente (ARCHITECTURE.md) | Spec |
|---|---|---|
| `cu03/corpus.py` | Cargador BRAT, mapeo de etiquetas, reparación de offsets | — |
| `cu03/distemist.py` | Cargador TSV y textos de DisTEMIST; mapea `ENFERMEDAD` a `disease` | `extraccion-entidades.md` |
| `cu03/ner.py` | Extracción de entidades (baseline de diccionario) | `extraccion-entidades.md` |
| `cu03/normalization.py` | Normalización conservadora a SNOMED CT | `normalizacion-clinica.md` |
| `cu03/schema.py` | Contrato JSON 1.1 + validación semántica | `generacion-json.md` |
| `cu03/pipeline.py` | Orquestación texto → JSON validado | — |
| `cu03/evaluation.py` | Métricas estrictas e informe reproducible | `evaluacion-resultados.md` |
| `schemas/documento-1.1.schema.json` | JSON Schema vigente (Draft 2020-12); 1.0 se conserva como anterior | `generacion-json.md` |
| `scripts/evaluate.py` | Orden única de evaluación | `evaluacion-resultados.md` |
| `scripts/evaluate_distemist.py` | Entrena y evalúa enfermedades, sin mezclar métricas de PharmaCoNER | `evaluacion-resultados.md` |
| `ejemplos/caso-sintetico.txt`, `ejemplos/caso-enfermedades.txt` | Entradas sintéticas para los flujos de fármacos y enfermedades | — |
| `app.py` | Visualizador: gold vs predicción, pipeline en vivo | — |
| `tests/` | Criterios de aceptación como tests | todas |

## Resultados actuales (dev, entrenado solo con train)

| Métrica | Valor | Objetivo spec |
|---|---|---|
| F1 micro estricto, categorías objetivo (`drug` + `protein`) | 0,766 (P 0,919 · R 0,656) | ≥ 0,75 |
| F1 micro estricto, `drug` | 0,774 (P 0,941 · R 0,657) | ≥ 0,75 |
| F1 micro estricto, `protein` | 0,754 (P 0,887 · R 0,655) | — |
| Normalización aislada de `drug`: exactitud top-1 | 0,648 | ≥ 0,70 |
| Normalización aislada de `drug`: exactitud sobre `matched` | 0,999 | — |
| JSON válidos contra el esquema | 100 % | 100 % |

Informe completo en `reports/eval-dev.md`. El cuello de botella es el recall: fármacos no vistos en train
(bendamustina, imatinib, dasatinib…). La normalización casi nunca se equivoca cuando asigna código, pero
solo cubre formas vistas.

## Ampliación de enfermedades con DisTEMIST

El pipeline reutiliza el mismo extractor, normalizador, contrato JSON y evaluador para una segunda categoría. El cargador `cu03/distemist.py` adapta las anotaciones TSV y los textos separados del corpus DisTEMIST 5.1; el comando entrena con `train`, reserva `test` para evaluación y guarda sus salidas en `reports/distemist/`.

```bash
uv run python scripts/download_datasets.py --dataset distemist
uv run python scripts/evaluate_distemist.py --save-model models/distemist-baseline
uv run python scripts/run_pipeline.py --model models/distemist-baseline \\
  --file ejemplos/caso-enfermedades.txt
```

El mapeo `ENFERMEDAD → disease` se conserva en el modelo guardado, por lo que la inferencia devuelve entidades `disease` sin cambiar el CLI. Los códigos se aprovechan solo cuando hay un código único; las listas concatenadas con `+` quedan sin normalizar porque el JSON actual admite un código por entidad. Dos spans del test contienen comillas internas y no se pueden expresar como un intervalo continuo; se registran como descartados en vez de alterar sus límites.

Resultado de la primera configuración (DisTEMIST 5.1, diccionario entrenado en `train`, evaluación final en `test`; sin ajuste sobre test):

| Métrica | Valor |
|---|---:|
| Extracción `disease`, F1 estricto (P / R) | 0,466 (0,579 / 0,389) |
| Normalización aislada, exactitud top-1 / cobertura | 0,380 / 0,382 |
| Normalización en cascada, exactitud top-1 / cobertura | 0,927 / 0,932 |
| Documentos JSON válidos | 250/250 (100 %) |

El informe local detallado se guarda en `reports/distemist/eval-test.md`. El F1 y la cobertura indican que el diccionario es una línea base de generalización limitada; el alto acierto en cascada se calcula solo entre menciones detectadas correctamente y no sustituye la cobertura aislada.

## Reglas de trabajo

- **El test no se toca para ajustar.** Los parámetros (`--min-precision`, `--min-agreement`) se eligen en dev.
  La evaluación final es `python scripts/evaluate.py --split test --train-splits train dev`, una sola vez.
- **Mapeo de PharmaCoNER** en `cu03/corpus.py::LABEL_TO_TYPE`: `NORMALIZABLES` → `drug`, `PROTEINAS` → `protein`;
  proteínas salen con `coding: null` y `not_applicable`; `NO_NORMALIZABLES` y `UNCLEAR` quedan fuera del flujo principal.
- **Mapeo de DisTEMIST** en `cu03/distemist.py::LABEL_TO_TYPE`: `ENFERMEDAD` → `disease`.
- **Contrato JSON**: el pipeline emite schema 1.1; `schemas/documento-1.0.schema.json` se conserva como versión previa.
- **Licencia SNOMED CT**: `data/` y `models/` están en `.gitignore`. `coding.display` es la forma más
  frecuente en el corpus, no la descripción oficial de SNOMED CT.
- **Defecto del gold**: `S0211-69952015000200015-1` (train) tiene 5 offsets desplazados; el cargador los
  repara y lo registra.

## Ejecutar el proyecto con uv

La forma recomendada de usar el proyecto es a través de `uv`, que asegura un entorno reproducible y consistente con la configuración del repositorio.

```bash
cd app
uv sync --group dev
uv run python -m pytest -q
uv run streamlit run app.py
```

Esto evita errores por dependencias no instaladas y mantiene el proyecto alineado con la versión declarada en `pyproject.toml`.
