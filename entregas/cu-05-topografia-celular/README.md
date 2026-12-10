# CU-05 · Topografía del scaffold y morfología nuclear

Proyecto de **Proyecto Integrador de Inteligencia Artificial II**, del Grado
en Inteligencia Artificial de la Universidade de Santiago de Compostela.

## Qué es el proyecto

Desarrollamos una herramienta para estudiar la relación entre la topografía de
un scaffold —el soporte sobre el que crecen las células— y la forma de sus
núcleos. Combinamos visión por computador para obtener medidas nucleares desde
imágenes de microscopía con un módulo experimental de predicción mediante un
LLM con ejemplos en contexto (*few-shot*).

El flujo previsto es:

1. Obtener máscaras revisables de los núcleos a partir de las pilas de imágenes.
2. Extraer medidas geométricas con la calibración física del microscopio.
3. Vincular las medidas con la topografía y la muestra experimental de origen.
4. Proporcionar al LLM unos pocos ejemplos topografía–morfología y consultar la
   morfología esperada para una topografía descrita.

La herramienta se dirige al grupo investigador que aporta los datos y necesita
analizar la respuesta nuclear a distintas condiciones de cultivo. Las imágenes
disponibles muestran la señal nuclear; el scaffold se caracteriza mediante su
tipo de patrón y su medida nominal, documentados en la información experimental
y el artículo de referencia.

## Motivación

Las características de un soporte pueden influir en la organización celular y
en la forma del núcleo. Para estudiar esa relación necesitamos primero convertir
las imágenes en medidas comparables y trazables. Después queremos explorar si
un LLM puede aprovechar pocos ejemplos para estimar esas medidas a partir de la
topografía.

El interés del proyecto está en conectar ambos pasos y evaluar sus límites con
los datos reales disponibles. Las máscaras se revisarán visualmente: actualmente
no disponemos de ground truth para cuantificar la exactitud de la segmentación.
Las medidas extraídas servirán para contrastar las predicciones, teniendo en
cuenta que también dependen de la calidad de las máscaras.

## Alcance

### Incluido

- Carga de las pilas TIFF y de sus metadatos XML, selección del canal nuclear
  DAPI, ordenación de las capas y lectura de la calibración X/Y/Z.
- Segmentación por instancias, inspección visual y registro de correcciones o
  incidencias. El piloto actual prueba Cellpose en planos 2D independientes.
- Asociación de las máscaras entre capas antes de calcular medidas por núcleo:
  volumen, ejes de un elipsoide equivalente y relaciones entre ejes.
- Exportación de máscaras, medidas y procedencia de cada resultado.
- Construcción de ejemplos topografía–morfología y de un prototipo LLM
  *few-shot* con respuestas estructuradas y evaluación frente a una referencia
  sencilla cuando existan al menos 4 grupos experimentales independientes
  (mínimo 2 grupos para ejemplos en contexto y 2 casos independientes de prueba).

### Fuera de esta primera versión

- Reconstruir la geometría o composición del scaffold desde las imágenes nucleares.
- Generar una imagen nuclear completa a partir de una topografía.
- Inferir fuerzas, tensiones o deformaciones temporales de un núcleo sin una
  referencia experimental adecuada.
- Medir orientación respecto al scaffold sin conocer su referencia geométrica.
- Incorporar superficie y esfericidad antes de comprobar su sensibilidad a la
  segmentación y al espaciado entre capas.
- Afirmar generalización a topografías nuevas si los datos no permiten evaluarla.

## Datos disponibles y estado inicial

Disponemos de **seis carpetas de pilas**: `control 1`, `control 2`, `control 3`,
`canales g10`, `canales g10 2` y `canales g10 3`. Contienen 407 planos DAPI y sus
metadatos XML. Una carpeta, un plano y un núcleo representan unidades distintas;
la independencia experimental de las muestras debe confirmarse antes de evaluar
el predictor.

Los TIFF son exportaciones RGB de visualización con anotaciones integradas. El
procesamiento debe excluir texto y barras de escala, conservar los originales y
respetar la calibración de cada eje. Del scaffold disponemos del tipo de patrón
y su medida nominal, descritos en el artículo de referencia. Estas son las
entradas previstas para el LLM: se registrarán el valor, la unidad y qué dimensión
describe la medida. Para un control liso, una medida de patrón puede no aplicar.
La correspondencia con etiquetas como `G10` se recoge desde esa descripción.

Ya existe un inventario de metadatos, segmentación por planos con Cellpose y
un postproceso que propone asociaciones entre capas y exporta volumen y ejes.
Las máscaras y asociaciones requieren revisión: los huecos o fragmentaciones
pueden alterar las medidas. La demo local del few-shot prepara los ejemplos y
valida respuestas simuladas. La conexión con el proveedor y la evaluación
independiente quedan pendientes.

El 17 de noviembre se incorporaron **9 pilas adicionales** desde el nuevo ZIP,
con 611 posiciones Z y series etiquetadas como HDF y RAW. Se conservan los datos
anteriores. La [revisión del nuevo lote y opciones few-shot](docs/nuevos-datos-y-few-shot.md)
describe sus formatos, las limitaciones de comparación y la propuesta de
seleccionar núcleos con μSAM. Las nuevas exportaciones todavía requieren adaptar
el lector: **no ejecutar `--todas` sobre las 15 carpetas esperando compatibilidad**;
para usar el flujo anterior, seleccionar una pila explícita con `--pila`.

## Funcionalidades especificadas

| Spec | Funcionalidad |
|---|---|
| [Visión por computador](specs/vision-por-computador.md) | Obtener máscaras nucleares revisadas y medidas geométricas desde las pilas calibradas. |
| [Integración LLM few-shot](specs/integracion-llm-few-shot.md) | Construir ejemplos y estimar morfología nuclear desde descriptores de topografía, con evaluación y trazabilidad. |

## Equipo

Los tres integrantes comparten la preparación de datos, la visión por computador,
la integración LLM, la evaluación y la documentación del proyecto.

| Integrante | Rol | Correo de contacto |
|---|---|---|
| Pablo Pérez Rodríguez | Desarrollo, validación y documentación (compartido) | pablo.perez.rodriguez2@rai.usc.es |
| Alba Castro Groba | Desarrollo, validación y documentación (compartido) | alba.castro.groba@rai.usc.es |
| Franco Alonso Cardozo | Desarrollo, validación y documentación (compartido) | franco.alonso@rai.usc.es |

## Estructura de la carpeta

Todo el material del equipo se mantiene en
`entregas/cu-05-topografia-celular/`, dentro del fork de la asignatura.

| Ruta | Contenido |
|---|---|
| `README.md` | Presentación, alcance y organización del proyecto. |
| [`ARCHITECTURE.md`](ARCHITECTURE.md) | Diagrama, componentes e interfaces de la solución. |
| [`decisions/`](decisions/) | Decisiones de implementación y alternativas. |
| `specs/vision-por-computador.md` | Definición funcional de segmentación y medición nuclear. |
| `specs/integracion-llm-few-shot.md` | Definición funcional del predictor LLM con ejemplos en contexto. |
| `src/topografia_celular/` | Paquete Python con módulos para datos, piloto Cellpose, anotación μSAM, medición y predicción few-shot. [Mapa del código](ARCHITECTURE.md#organización-del-código). |
| `tests/` | Pruebas de exclusión, escala, exportación y gestión de fallos. |
| `pyproject.toml` | Instalación del paquete y comandos de terminal. |
| `notebooks/` | Exploración de datos, comparación de máscaras y dependencias del piloto. |
| `docs/` | Bibliografía, requisitos de la asignatura y planificación del proyecto. |
| `data/` | Imágenes y metadatos experimentales locales; excluidos de Git. |
| `output/` | Resultados actuales en `datos/` y anteriores en `descartados/`. Excluido de Git. |
| `tmp/` | Pesos, cachés y archivos temporales; excluidos de Git. |
| `uv.lock` | Versiones resueltas de las dependencias; versionado. |

La Entrega 2 añade la [arquitectura de la solución](ARCHITECTURE.md) y las
decisiones sobre [segmentación con μSAM](decisions/segmentacion-revisable-con-microsam.md),
[volumen a profundidad común](decisions/volumen-a-profundidad-comun.md) y
[el diseño del few-shot](decisions/few-shot-estructurado-por-muestra.md).

El 1 de diciembre se decidió pasar a una [segmentación 3D automática con
Cellpose-SAM](decisions/segmentacion-3d-con-cellpose.md). La implementación
sigue el [plan de segmentación 3D](docs/plan-segmentacion-3d.md), con una
tarjeta de Trello por fase.

El 5 de diciembre se acordó [comparar surco frente a control dentro de cada
tipo celular](decisions/comparacion-por-tipo-celular.md). Cada serie es un tipo
celular con un solo ancho de surco: RAW son macrófagos RAW 264.7, G10 son
células madre mesenquimales humanas y HDF son fibroblastos dérmicos humanos.
Solo cuentan los núcleos sobre la zona grabada, que se marca por pila con
`python -m topografia_celular.cellpose.zona --preparar`. El lote de MSC a 10x
recibido ese día no permite medir volumen y queda fuera del análisis 3D.

## Procesar las pilas

El procesamiento se ejecuta desde el paquete Python; el notebook se mantiene
para exploración. En el entorno `vpc2`, que ya contiene las dependencias del
piloto, instalar el paquete local desde la carpeta del equipo:

```bash
python -m pip install --no-deps --no-build-isolation -e .
python -m topografia_celular --pila 'canales g10' --solo-validar
python -m topografia_celular --pila 'canales g10' --paso-xy 2
```

La comprobación previa valida archivos, calibración, exclusión y contraste, sin
ejecutar Cellpose. Las seis pilas actuales contienen 407 planos DAPI; otros
canales y overlays quedan fuera del lote de segmentación. La configuración
predeterminada usa `cpsam_v2`, contraste global, paso XY 2
y umbrales 1.1/0.4. El umbral de puntuación se subió desde 0.5 tras comparar
las prolongaciones del piloto. `--paso-xy 1` conserva la resolución nativa; cualquier cambio
de configuración requiere revisar las máscaras resultantes.

Las máscaras y su procedencia se guardan bajo `output/datos/segmentacion/`.
Tienen identificadores locales a cada plano. Para comprobar la procedencia,
proponer asociaciones en Z y calcular medidas observadas sin volver a ejecutar
Cellpose:

```bash
python -m topografia_celular.postproceso --entrada output/datos/segmentacion/lote-nuevo
```

Se exportan máscaras asociadas, correspondencias, incidencias, volumen y ejes
del elipsoide equivalente. Las medidas quedan pendientes de revisión y no se
admiten automáticamente para análisis. `--figuras` añade vistas físicas XY/XZ/YZ
y requiere las dependencias del notebook o instalar el extra `[revision]`.

Para generar también la superficie 3D de las máscaras, girarla y seleccionar
objetos, instalar `python -m pip install -e '.[revision]'` si faltan dependencias:

```bash
python -m topografia_celular --pila 'canales g10' --salida output/datos/segmentacion/cellpose/lote-nuevo
python -m topografia_celular.postproceso --entrada output/datos/segmentacion/cellpose/lote-nuevo --salida output/datos/revision-3d/nueva --figuras --superficies
```

En cada subcarpeta se guardan `superficie-3d.html` (abrir en el navegador),
`superficie-3d.png` (dos ángulos) y `superficies.json` (parámetros y huella de
las máscaras). El índice `indice-3d.html` reúne las seis vistas. El HTML funciona
sin conexión. Las superficies conservan el
espaciado físico y los salientes, sin suavizar ni rellenar cortes ausentes.
Las carpetas de salida deben ser nuevas. El lote anterior con umbral 0.5
permanece disponible para comparar; las medidas requieren revisión de máscaras.

Los resultados actuales se guardan en `output/datos/`, con las series de
7 y 30 µm y sus tablas de volumen en `tramos/`. Los lotes anteriores de Cellpose
y μSAM, las revisiones 3D, los inventarios previos y la copia ejecutada del
notebook están en `output/descartados/`.

Para abrir todas las vistas, desde esta carpeta:

```bash
xdg-open output/indice.html
```

Las pruebas de parámetros y los diagnósticos temporales van en
`tmp/experimentos/`. Los ensayos anteriores se han trasladado a
`tmp/experimentos/2026-11-10/`, con un registro de rutas en `traslados.json`.
Las comprobaciones `--solo-validar` van por defecto a `tmp/validaciones/`.

Para el ensayo de corrección con puntos o cajas mediante μSAM, ver la
[guía de anotación interactiva](docs/anotacion-microsam.md). Usa el entorno
separado `topografia-microsam` y conserva las propuestas en `tmp/experimentos/`.

La [segunda versión con μSAM 3D](docs/segmentacion-v2.md) permite propagar
indicaciones por una pila, retomar el trabajo y comparar un suavizado opcional.
Se abre con `python -m topografia_celular.anotacion3d` en ese entorno. Sus
guardados numerados y vistas 3D quedan en
`output/descartados/segmentacion/microsam/v2/`, conservando los lotes y vistas de V1.
Por defecto trabaja con el DAPI a resolución nativa y guarda en
`microsam/v2/resolucion-nativa/`. `--nueva` abre con indicaciones vacías;
`--resolucion lote` permite retomar las sesiones anteriores a resolución reducida.

Ver [guía de procesamiento](docs/procesamiento.md) para estructura de salidas,
opciones, incidencias y pruebas.

## Seleccionar núcleos en las nuevas pilas

Para abrir la segunda pila de surcos de 7 µm a resolución nativa:

```bash
conda activate topografia-microsam
python -m topografia_celular.anotacion3d --pila '8 um surcos raw 2' --modelo vit_l_lm \
  --salida output/datos/7-um/surcos/7-um-surcos-raw-2
```

El panel permite guardar un núcleo, pasar al siguiente y retomar otro por ID.
Cada revisión conserva máscara, indicaciones, vista 3D y medidas. La tabla
`medidas-admitidas.csv` contiene solo los objetos admitidos explícitamente tras
la revisión visual. La primera pila, que solo tiene overlays, se abre con
`--pila '8 um surcos raw' --senal azul-overlay`.

Ver [selección de núcleos y organización de resultados](docs/seleccion-nucleos.md)
para los pasos de anotación, reanudación y carpetas. Las dos pilas de surcos RAW
corresponden a una anchura nominal de **7 µm**. Se conservan los nombres
originales de carpeta.
Cada serie en `output/datos/` tiene una carpeta por pila dentro de
`surcos/` o `controles/`. Los comandos para retomarlas están en la guía de
selección. El piloto anterior se guarda en
`output/descartados/segmentacion/microsam/seleccion/`. El visor muestra la etiqueta
corregida y el modelo. Al retomar sin `--modelo` se conserva el del guardado.
