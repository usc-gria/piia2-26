# Arquitectura del CU-05

El sistema convierte pilas de microscopía en medidas nucleares trazables y
prepara un predictor experimental que recibe descriptores de la topografía.
La [visión por computador](specs/vision-por-computador.md) produce las medidas
observadas. La [integración few-shot](specs/integracion-llm-few-shot.md) propone
estimarlas para una consulta a partir de ejemplos medidos.

## Mapa del sistema

```mermaid
flowchart TD
    A["Pila TIFF y metadatos Leica XML"] --> B["Lectura y calibración Z/Y/X"]
    B --> C["Cellpose 2D y asociación entre cortes"]
    B --> D["Anotador 3D de μSAM"]
    R["Revisión de núcleos y marcas en Z"] --> D
    C --> E["Máscaras por núcleo y procedencia"]
    D --> E
    E --> F["Medición física y control de calidad"]
    F --> G["CSV, incidencias y vistas para revisión"]
    F --> H["Preparación de pares por muestra"]
    T["Ficha experimental del scaffold y de las muestras"] --> H
    H --> I["Ejemplos por grupo y grupos reservados"]
    Q["Consulta de topografía"] --> L["Plantilla few-shot y adaptador LLM"]
    I -->|"ejemplos de entrenamiento"| L
    I -->|"medidas reservadas y media base"| V["Evaluación por grupo"]
    L --> J["Validación JSON y trazas de ejecución"]
    J --> V
```

## Organización del código

| Carpeta | Responsabilidad |
|---|---|
| [`datos/`](src/topografia_celular/datos/) | Lectura y validación de TIFF y XML, preprocesado, auditoría y huellas de los archivos. |
| [`cellpose/`](src/topografia_celular/cellpose/) | Piloto reproducible por planos, asociación de máscaras en Z y exportación de la referencia anterior. |
| [`microsam/`](src/topografia_celular/microsam/) | Flujo de anotación vigente. `entrada.py` prepara TIFF directos, `interfaz.py` integra Napari y `sesiones.py` conserva cada revisión. |
| [`medicion/`](src/topografia_celular/medicion/) | Geometría física, volumen por tramos, superficies y ensayos de ajuste. |
| [`prediccion/`](src/topografia_celular/prediccion/) | Solicitudes few-shot, validación de respuestas y demo local. |

Los comandos documentados en el [README](README.md) siguen disponibles. Las
entradas en la raíz del paquete delegan en los módulos de cada flujo.

## Componentes e interfaces

| Componente | Responsabilidad y datos que intercambia | Estado |
|---|---|---|
| Lectura y calibración | Ordena los planos, identifica el canal de trabajo y registra forma, espaciado Z/Y/X, exclusiones y huellas. Los originales se leen desde `data/`. | Implementado. [Lector original](src/topografia_celular/datos/entrada.py) y [lector TIFF directo](src/topografia_celular/microsam/entrada.py). |
| Cellpose 2D y asociación | El piloto propone etiquetas en cada plano. El postproceso reconstruye la identidad en Z y registra huecos, divisiones y solapamientos dudosos. Estos resultados motivaron el paso a la revisión interactiva con μSAM. | Implementado para las pilas compatibles. [Procesamiento](docs/procesamiento.md). |
| Anotador de μSAM | Una persona guía y revisa un núcleo con puntos o cajas. Cada guardado enlaza la última revisión del núcleo con su máscara, indicaciones, polígonos o cajas y parámetros. Los contornos de núcleos guardados se muestran como referencia. | Implementado. [Flujo interactivo](docs/seleccion-nucleos.md). |
| Medición física | Cuenta vóxeles con escala física y calcula ejes equivalentes de la máscara observada. Para el piloto de tramos usa las dos paradas revisadas, un centro y una profundidad común. Produce volumen del tramo, incidencias y sensibilidad al desplazar la ventana. | Implementado. [Geometría](src/topografia_celular/medicion/geometria.py) y [medición por tramos](src/topografia_celular/medicion/tramos.py). |
| Tablas, máscaras y vistas | Permiten volver desde un valor hasta su revisión concreta. Los TIFF preparados, las sesiones JSON, las tablas y las vistas HTML viven en `output/`. Los pesos y la caché se guardan en `tmp/`. | Implementado. [Formato y reanudación](docs/seleccion-nucleos.md). |
| Casos por imagen | Exporta la mediana del volumen de tramo por captura, su profundidad en Z y los núcleos que contribuyen. Agrupa por número de carpeta dentro de cada bloque. | Implementada la [exportación local](src/topografia_celular/prediccion/casos.py) con la anchura nominal de cada serie de surcos y la condición lisa de los controles. |
| Plantilla, adaptador y validación LLM | Recibe la consulta y ejemplos de entrenamiento, prepara el esquema JSON y valida estado, volumen y referencias a los ejemplos. Guarda modelo, configuración, prompt y respuesta. | Plantilla, validación y trazas probadas localmente con respuestas sintéticas. Conexión con el proveedor propuesta en el [ADR de few-shot](decisions/few-shot-estructurado-por-muestra.md). |
| Evaluación por grupo | Reserva muestras relacionadas en la misma partición. Compara el LLM y la media de entrenamiento con las mismas medidas reservadas mediante MAE y registra fallos y abstenciones. | Diseñado. La prueba independiente requiere grupos suficientes y comparables. |

## Flujo de principio a fin

1. **Preparar una pila.** La calibración fija el significado físico de la
   máscara. El flujo actual con μSAM abre TIFF directo, guarda un manifiesto por
   pila y reutiliza la caché de embeddings del mismo modelo y señal.
2. **Pasar de imagen a medida.** El anotador guarda revisiones numeradas. El
   exportador lee una máscara por núcleo, verifica su procedencia y conserva
   el estado de revisión de cada fila. El volumen del núcleo completo
   y el volumen de un tramo fijo son objetivos distintos. Las series RAW y HDF
   usan tramos de 7 µm de profundidad física. La serie G10 usa 2,5 µm.
3. **Pasar de medida a ejemplo.** La ficha experimental asigna cada captura
   a una muestra y a una condición. Se construye un par
   `topografía documentada → mediana de la medida nuclear de la muestra`.
   Se conserva la identidad del grupo para mantener capturas relacionadas en
   la misma partición. El piloto de recortes empieza por el volumen del tramo.
   Los ejes del núcleo de la spec requieren máscaras completas revisadas.
4. **Consultar.** El adaptador recibe la topografía y los ejemplos elegidos. La
   respuesta observada del caso reservado queda en el evaluador. La ejecución
   experimental transmite al modelo los descriptores y las medidas numéricas de
   los ejemplos, con la definición del objetivo que se quiere estimar.
5. **Validar y evaluar.** El código comprueba el JSON y conserva la respuesta
   original. Con grupos suficientes, calcula el MAE por variable frente a la
   media de entrenamiento en los mismos casos. Si faltan, una prueba con datos
   sintéticos permite comprobar el contrato de entrada y salida.

## Límite de los datos actuales

Se han revisado 51 núcleos, de los cuales 50 están admitidos para el análisis.
El volumen de tramo está disponible para 17 núcleos de la serie RAW de 7 µm,
5 de G10 y 27 de la serie HDF de 30 µm, incluidos 12 de surcos y 15 de controles.
La comparación principal usa tramos de 7 µm en Z para RAW y HDF. Dentro de cada
serie, las imágenes de control y surcos se comparan por condición y cada imagen
aporta su mediana de volumen. G10 conserva su análisis descriptivo a 2,5 µm.
Tras exportar las tablas de tramos, se pueden regenerar los resúmenes y la
gráfica con `python -m topografia_celular.medicion.comparacion`.
Los grupos de carpeta permiten separar los casos del piloto.
Una evaluación de generalización requiere confirmar qué grupos corresponden
a réplicas biológicas independientes.

### Figuras de la presentación

La [comparación de RAW y HDF](presentacion/figuras/resultados/volumen-raw-hdf.png)
muestra los núcleos medibles y el resumen por imagen de cada condición. La
[ampliación de HDF](presentacion/figuras/resultados/ampliacion-recuento-hdf.png)
compara el recuento inicial de 4 núcleos con el ampliado de 12 en la misma
imagen de surcos. El cambio entre recuentos ilustra cuánto puede variar la
mediana de esa imagen al añadir núcleos.

G10 queda como resultado de apoyo para el tribunal. Para la comparación
principal se eligió una ventana común de 7 µm en Z que comparten RAW y HDF.
G10 se midió con una ventana de 2,5 µm y aporta 5 núcleos de 4 imágenes.
La anchura nominal del surco en G10 es de 10 µm.

Cada serie corresponde a un tipo celular distinto: macrófagos RAW 264.7 en
RAW, células madre mesenquimales humanas en G10 y fibroblastos dérmicos
humanos en HDF. Como cada tipo tiene un solo ancho de surco, las series no se
combinan en un modelo frente al ancho. Se compara surco con control dentro de
cada serie y solo con los núcleos sobre la zona grabada. Ver la
[comparación por tipo celular](decisions/comparacion-por-tipo-celular.md).

Para regenerar las dos figuras desde las tablas locales de tramos:

```bash
python -m topografia_celular.medicion.comparacion --presentacion
```

### Datos de entrada del few-shot

El catálogo de casos se puede regenerar desde los CSV revisados con
`python -m topografia_celular.prediccion.casos`. Se guarda en
`output/datos/few-shot/casos-por-imagen.json`. El identificador de cada caso es
la ruta de la pila y se usa como identificador provisional de muestra.
La pareja `bloque`, `grupo` identifica el experimento según la numeración
de carpetas. Por convención, las carpetas base conocidas se agrupan como
`1`. `serie_um` recoge la etiqueta nominal. En surcos, la medida corresponde
a la anchura nominal de 7, 10 o 30 µm, según el equipo. El
[artículo de referencia, figura 2M](https://doi.org/10.1002/adhm.202403992)
describe la medición de anchura y profundidad en G10 y G80. Los controles
se registran como lisos y sus campos de dimensión y medida de patrón quedan
en `null` porque no aplican. Las medianas
observadas forman parte del catálogo local. Al construir una solicitud, solo
se incluyen las medianas de los ejemplos elegidos.

Decisiones documentadas:

- [Segmentación revisable con μSAM](decisions/segmentacion-revisable-con-microsam.md)
- [Medición a profundidad física común](decisions/volumen-a-profundidad-comun.md)
- [Few-shot estructurado por muestra](decisions/few-shot-estructurado-por-muestra.md)
- [Comparación por tipo celular y zona grabada](decisions/comparacion-por-tipo-celular.md)
