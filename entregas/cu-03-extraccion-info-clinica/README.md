# CU-03 — Extracción y estructuración de información clínica en español mediante PLN

## ¿Qué es este proyecto?

Este repositorio desarrolla un prototipo de procesamiento del lenguaje natural para textos clínicos en español. La idea principal es transformar un texto clínico libre en datos estructurados, evaluables y reutilizables en distintos flujos de análisis.

El proyecto aborda tres piezas clave del caso de uso:

1. detectar entidades clínicas relevantes en texto libre,
2. normalizarlas a terminologías de referencia cuando existe una correspondencia defendible,
3. generar una salida estructurada en JSON y una representación inicial compatible con HL7 FHIR.

La solución se diseña como un pipeline modular con etapas claramente diferenciadas: ingest del corpus, extracción, normalización, validación JSON, evaluación y visualización.

La arquitectura general se describe en [ARCHITECTURE.md](ARCHITECTURE.md), y las decisiones de implementación se documentan en [decisions](decisions/). La parte funcional del proyecto está implementada dentro de [app](app/), con una guía operativa específica en [app/README.md](app/README.md).

---

## Motivación y objetivos

Como equipo, este caso nos ha llamado la atención por conectar con la inteligencia artificial y el PLN con una necesidad real concreta del ámbito sanitario. Responde al problema de que parte de la información clínica está en texto libre y resulta difícil de consultar y reutilizar. Este proyecto permite estudiar, de forma reproducible, las etapas necesarias para pasar de una frase clínica a un registro que pueda ser procesado por una base de datos.

En la primera reunión se nos recomendó comenzar por el tratamiento de fármacos. Para ampliar el alcance cuando el flujo inicial ya estaba construido, incorporamos también la detección y normalización de enfermedades con DisTEMIST. El SERGAS aborda una necesidad relacionada mediante IANUS, que organiza la información por problemas de salud. Además, los corpus clínicos en español publicados para investigación permiten definir una evaluación sin usar historias clínicas reales.

El objetivo del proyecto es especificar y evidenciar, con una implementación funcional mínima viable, un pipeline que:

1. Reciba textos clínicos en español.
2. Detecte y clasifique entidades clínicas previstas.
3. Normalice las entidades cuando haya una correspondencia defendible en la terminología de referencia.
4. Genere una salida JSON validable.
5. Convierta a recursos FHIR un subconjunto definido de la información estructurada.
6. Permita evaluar sus resultados frente a corpus anotados y validar técnicamente las salidas mediante métricas estándar.

La implementación cubre fármacos con PharmaCoNER y enfermedades con DisTEMIST. Síntomas/signos y procedimientos siguen como ampliaciones posibles, sujetas a comprobar la compatibilidad y disponibilidad de sus corpus.

### Camino crítico y prioridades

El camino validado es: **entidad clínica → detección → normalización → JSON → métricas**. Se completó primero con fármacos y luego se adaptó a enfermedades. Como la normalización es la parte de mayor riesgo se abordó pronto, priorizando una normalización sencilla y funcional antes que una salida FHIR sin normalización.

### Prioridades de desarrollo

El desarrollo se organiza en dos niveles:

- **Flujos implementados:** procesamiento de menciones de fármacos y de enfermedades de principio a fin, incluyendo detección, normalización, JSON y evaluación mediante métricas específicas para cada corpus.
- **Ampliaciones pendientes:** síntomas/signos, procedimientos y conversión de la salida JSON a FHIR.

Los flujos de fármacos y enfermedades tienen prioridad sobre las ampliaciones pendientes. Si el tiempo disponible es limitado, se reducirá primero el alcance de FHIR y de otras categorías, sin comprometer la implementación y evaluación de los dos flujos existentes.

Tras inspeccionar el corpus, sus anotaciones, las licencias y los recursos disponibles, la extracción de fármacos de la primera fase se basa en un diccionario y reglas. La decisión, las alternativas consideradas (modelos NER aprendidos, modelos de lenguaje) y sus limitaciones, en particular el techo de recall impuesto por la cobertura del diccionario, se documentan en [decisions/ner-diccionario-reglas.md](decisions/ner-diccionario-reglas.md).


## Alcance

### Incluido en el proyecto

- Procesamiento de textos clínicos en español procedentes de corpus públicos permitidos.
- Extracción de fármacos en la primera fase mediante el corpus PharmaCoNER.
- Extracción y normalización de enfermedades mediante DisTEMIST, reutilizando el pipeline modular y con evaluación independiente.
- Detección de proteínas y genes de PharmaCoNER como categoría propia (`protein`), sin normalización ni conversión a FHIR, como se especifica en [decisions/proteinas-categoria-propia.md](decisions/proteinas-categoria-propia.md).
- Detección de menciones y clasificación por tipo de entidad.
- Conservación del texto original de cada mención y de sus posiciones en el texto cuando el método y el corpus lo permitan.
- Normalización a SNOMED CT o CIE-10-ES cuando se disponga de recursos de referencia y la correspondencia sea inequívoca. Las entidades ambiguas o sin correspondencia podrán quedar sin código.
- Generación de JSON homogéneo, validable y con un esquema documentado.
- Especificación de una salida FHIR inicial para los tipos de información que puedan mapearse y validarse. La conversión todavía no está implementada y no se presupone representar todo el contenido del texto como un recurso FHIR.
- Evaluación con datos anotados, separando el conjunto de prueba de los datos usados para desarrollar o ajustar el sistema.
- Ejecución local y documentación de configuración, dependencias, versiones y limitaciones.

### Fuera del alcance

- Síntomas/signos y procedimientos, que podrían incorporarse más adelante con SympTEMIST y MedProcNER si sus corpus resultan compatibles y disponibles.
- Conversión completa a FHIR. La categoría `protein` ya se representa en JSON 1.1 con `not_applicable`, pero su normalización queda fuera del alcance.
- Uso de historias clínicas reales o de datos personales de pacientes.
- Diagnóstico, recomendación terapéutica o toma de decisiones clínicas.
- Integración con IANUS, sistemas del SERGAS u otros sistemas de producción.
- Despliegue como servicio clínico o garantía de uso asistencial.
- Implementación de una plataforma FHIR completa, servidor FHIR, autenticación, intercambio con hospitales o conformidad certificada.
- Cobertura exhaustiva de todas las especialidades, entidades o variantes lingüísticas del español.
- Garantizar que toda entidad tenga un código estándar.
- Elegir un modelo concreto antes de analizar los datos y comparar la viabilidad de los enfoques.


## Usuarios destinatarios

El prototipo está dirigido principalmente a estudiantes e investigadores que quieran explorar métodos de PLN clínico y preparar datos textuales para análisis secundarios. No está destinado a pacientes ni a profesionales para su uso directo en decisiones asistenciales. Sin embargo, puede ser una fuente de apoyo para profesionales del sector en un futuro, cuando se refinen sus funcionalidades.


## Datos y referencias

Se priorizarán corpus públicos escritos en español, comprobando sus condiciones de uso y la adecuación de sus anotaciones antes de incorporarlos. Entre las fuentes candidatas se encuentran:

- [TeMU-BSC](https://temu.bsc.es/): repositorio
- [PlanTL-GOB-ES](https://huggingface.co/PlanTL-GOB-ES): corpus y modelos
- [SPACCC](https://github.com/PlanTL-GOB-ES/SPACCC): corpus base de casos clínicos en español del que se derivan varios recursos
- [PharmaCoNER](https://huggingface.co/datasets/PlanTL-GOB-ES/pharmaconer): fármacos y proteínas
- [DisTEMIST](https://temu.bsc.es/distemist): enfermedades
- [MedProcNER](https://zenodo.org/records/8224056): procedimientos
- [SympTEMIST](https://zenodo.org/records/10635215): síntomas y signos
- [CodiEsp](https://temu.bsc.es/codiesp/): codificación CIE-10

Como referencias terminológicas se considerarán SNOMED CT y CIE-10-ES, siempre respetando las licencias y condiciones de uso de cada recurso.
- [SNOMED CT](https://www.snomed.org/): terminología clínica que incorpora IANUS
- CIE-10-ES: recursos oficiales del Ministerio de Sanidad
- [HL7 FHIR](https://www.hl7.org/fhir/): formato de salida interoperable

La mención de una fuente no implica que todas sus anotaciones sean compatibles entre sí ni que cubran todas las categorías de entidades del proyecto.


## Equipo

| Integrante | Rol principal | Correo |
|---|---|---|
| Lucas Amado Oseira | Gestor del proyecto y científico de datos | lucas.amado@rai.usc.es |
| María Lestón Geada | Científica de datos | maria.leston0@rai.usc.es |
| Mariña Vilar Estévez | Portavoz e ingeniera de datos | marina.vilar.estevez@rai.usc.es |
| Mateo Fraguas Abal | Ingeniero de datos | mateo.fraguas@rai.usc.es |

- Contacto de tutoría profesional: **Gema Novo Rego**, DIH DATAlife — ([gema@dihdatalife.com](mailto:gema@dihdatalife.com)).


## Criterios generales de éxito

- El sistema acepta un texto clínico en español y devuelve JSON conforme al esquema documentado.
- La extracción se evalúa con precisión, recall y F1 sobre un conjunto de prueba anotado que no se utilice para entrenar ni ajustar el sistema.
- La normalización se evalúa por separado, informando de la exactitud de los códigos y de la cobertura.
- La salida FHIR se valida contra la versión y los perfiles de FHIR declarados en la implementación; los recursos que no puedan mapearse de forma justificada se informan como no representados, sin inventar datos.
- Los resultados, versiones de datos/modelos, decisiones técnicas y limitaciones quedan documentados.


## Estructura del repositorio

```text
PIIA-II/
├── README.md                     # documentación general del proyecto
├── ARCHITECTURE.md               # arquitectura y flujo del sistema
├── decisions/                    # ADRs con decisiones de implementación
├── specs/                        # especificaciones funcionales
├── app/                          # implementación del pipeline
│   ├── README.md                 # guía de uso y puesta en marcha
│   ├── app.py                    # visualizador Streamlit
│   ├── cu03/                     # módulo principal del pipeline
│   ├── scripts/                  # ejecutables del proyecto
│   ├── tests/                    # pruebas funcionales
│   └── schemas/                  # JSON Schema
├── entregas/                     # copia de entrega formal
└── ...
```

Documentación principal:

- [README.md](README.md): visión general del caso de uso, motivación, alcance y estructura del repositorio.
- [ARCHITECTURE.md](ARCHITECTURE.md): componentes del sistema, flujo de datos y diseño global.
- [decisions](decisions/): decisiones de implementación con contexto, alternativas y consecuencias.
- [specs](specs/): requisitos funcionales de extracción, normalización, JSON, FHIR, evaluación y ejecución local.
- [app/README.md](app/README.md): guía operativa del sistema y ejecución con uv.

---

## Coherencia entre la especificación y la implementación

La documentación técnica del proyecto está alineada con el código real y con la estructura del repositorio:

- [specs/extraccion-entidades.md](specs/extraccion-entidades.md) → [app/cu03/ner.py](app/cu03/ner.py)
  - la extracción se implementa como NER basado en diccionario y reglas, con validación de offsets y tipos.
  - los cargadores son [app/cu03/corpus.py](app/cu03/corpus.py) para PharmaCoNER BRAT y [app/cu03/distemist.py](app/cu03/distemist.py) para DisTEMIST TSV; ambos producen las estructuras comunes del pipeline.
- [specs/normalizacion-clinica.md](specs/normalizacion-clinica.md) → [app/cu03/normalization.py](app/cu03/normalization.py)
  - la normalización conserva estados explícitos y evita asignar código cuando la correspondencia no es inequívoca.
- [specs/generacion-json.md](specs/generacion-json.md) → [app/cu03/schema.py](app/cu03/schema.py) y [app/cu03/pipeline.py](app/cu03/pipeline.py)
  - el JSON canónico es el contrato de salida y se valida estrictamente antes de aceptar la salida del pipeline.
- [specs/evaluacion-resultados.md](specs/evaluacion-resultados.md) → [app/cu03/evaluation.py](app/cu03/evaluation.py) y [app/scripts/evaluate.py](app/scripts/evaluate.py)
  - la evaluación computa métricas de extracción, normalización y validez de salida.
  - DisTEMIST se evalúa por separado con [app/scripts/evaluate_distemist.py](app/scripts/evaluate_distemist.py), sin mezclar métricas ni vocabularios.
- [specs/generacion-fhir.md](specs/generacion-fhir.md) → pendiente como ampliación
    - la conversión a FHIR (R4 4.0.1) queda documentada como etapa posterior al camino crítico, sin inventar datos no representables.
- [specs/ejecucion-local.md](specs/ejecucion-local.md) → [app/pyproject.toml](app/pyproject.toml) y [app/README.md](app/README.md)
  - la ejecución local, las dependencias y las órdenes de prueba y evaluación están documentadas y son reproducibles.

La coherencia general del repositorio es buena: la arquitectura, las ADRs, las specs y el código funcional se apoyan entre sí y no contradicen el caso de uso del proyecto.

---

## Estado actual del proyecto

El proyecto ya cuenta con flujos funcionales en [app](app/): fármacos y proteínas como clases separadas en PharmaCoNER, y enfermedades con DisTEMIST. La extracción usa un diccionario; la normalización exacta se mantiene separada por corpus; JSON 1.1 valida enfermedades y proteínas (estas últimas con `coding: null` y `not_applicable`). La evaluación de DisTEMIST es independiente y los resultados de desarrollo de PharmaCoNER están resumidos en la guía de la aplicación.

La construcción del sistema sigue la lógica de trabajo propuesta en la arquitectura: la lógica está dividida por etapas y cada módulo tiene una responsabilidad clara.

El entorno de ejecución se recomienda con `uv`, de acuerdo con la configuración del proyecto.

---

## Criterios de éxito

Se considera que el proyecto avanza correctamente cuando:

- acepta textos clínicos en español,
- detecta entidades relevantes,
- normaliza conceptos de forma defendible,
- genera un JSON validable,
- evalúa sus resultados con métricas reproducibles,
- mantiene la documentación alineada con el código real.

---

## Seguridad, ética y limitaciones

- La primera versión trabajará únicamente con corpus públicos autorizados y/o textos sintéticos, sin datos identificables de pacientes, por lo que no habrá un riesgo real de fuga de datos.
- Los resultados son experimentales y no deben interpretarse como información validada para la asistencia sanitaria.
- El sistema debe distinguir entre una entidad detectada, un código propuesto y una entidad que no se ha podido normalizar.
- Antes de distribuir públicamente recursos derivados de SNOMED CT, se comprobarán las condiciones de la licencia de afiliado aplicable al proyecto y los permisos de redistribución correspondientes. En España existe una licencia nacional gestionada por el Ministerio de Sanidad, pero se verificará su alcance para el uso concreto del equipo.
- Hasta confirmar dichas condiciones, no se publicarán descripciones oficiales, extractos de la terminología ni tablas de mapeo que puedan implicar la redistribución de contenido licenciado. Los identificadores numéricos y el código desarrollado por el equipo se tratarán de forma diferenciada respecto al contenido terminológico.
- La conversión a FHIR no implica por sí sola que los datos sean clínicamente correctos ni que el sistema esté listo para integrarse en producción.
