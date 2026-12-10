# Segunda versión: μSAM sobre la pila

Para las pilas nuevas, usar el [flujo de selección de núcleos desde TIFF](seleccion-nucleos.md).
Esta guía describe las sesiones del lote anterior, ahora en
`output/descartados/segmentacion/microsam/v2/`. Los enlaces de compatibilidad se conservan dentro de `descartados/segmentacion/`.

Esta versión conserva los lotes de Cellpose `umbral-0-5/` y `umbral-1-1/`,
las vistas de `output/descartados/revision-3d/` y el ensayo 2D de `tmp/experimentos/micro-sam/`.
No sustituye sus máscaras, asociaciones ni medidas.

## Guardar el corte que ya está corregido

Antes de cerrar un anotador, pulsar **Guardar propuesta** o **Guardar V2 y vista 3D**
si se quiere conservar el trabajo. Cerrar la ventana anterior para liberar la GPU.
La entrada nativa se trabaja por separado: no importa automáticamente propuestas
2D de la resolución reducida ni transforma sus puntos o máscaras.
Con `--resolucion lote`, el anotador mantiene el comportamiento anterior de
buscar el último corte 2D compatible cuando todavía no hay guardados 3D.

## Abrir la pila

El entorno `topografia-microsam` ya está instalado en este equipo:

Para colocar puntos nuevos desde cero, sin cargar máscaras, puntos ni cajas
anteriores:

```bash
conda activate topografia-microsam
python -m topografia_celular.anotacion3d --nueva
```

Esta opción conserva las propuestas y sus vistas 3D. No segmenta ni propaga
al abrir: colocar los puntos, pulsar **S** y después **Segment All Slices**
cuando se quiera extender el resultado. Al guardar se crea otra propuesta numerada.

Para retomar el último trabajo guardado:

```bash
conda activate topografia-microsam
python -m topografia_celular.anotacion3d
```

Por defecto abre los 49 cortes de `canales g10` a resolución nativa
**485 × 107 píxeles**, comenzando en Z=18. No se reduce XY antes de pasar
el DAPI al modelo; se conserva la exclusión de la anotación ajena a la señal.
SAM realiza después su preprocesado interno habitual.

Los guardados anteriores de **243 × 54** se conservan en su carpeta original.
Para retomarlos, usar `python -m topografia_celular.anotacion3d --resolucion lote`.
No mezclar máscaras ni coordenadas de ambas resoluciones.

La primera carga calcula y guarda los embeddings de toda la pila; puede tardar
más que el ensayo de un corte. Se almacenan en `tmp/modelos/micro-sam/volumenes/`.
Las siguientes aperturas reutilizan esa caché.
La ventana se abre cuando termina este cálculo inicial. Si se interrumpe,
el lanzador conserva la caché incompleta en `incompletas/`, dentro de su carpeta
temporal, y vuelve a calcularla. Esto evita un fallo de reanudación de μSAM
1.8.14; no afecta a máscaras, indicaciones guardadas ni vistas 3D.
Si otros procesos ocupan la GPU, se puede añadir `--cpu`, aunque será más lento.

Para reproducir el entorno en otro equipo, usar `entorno-microsam.yml` y la
instalación editable descrita en [la guía 2D](anotacion-microsam.md).
La dependencia Plotly permite exportar las vistas 3D sin conexión.

## Propagar y revisar

1. Seleccionar `point_prompts` y revisar el corte Z=18. Si se importó la propuesta
   anterior, ya estarán sus puntos y máscara. Si no, colocar positivos dentro
   del núcleo y negativos sobre la prolongación. **T** cambia el tipo del
   siguiente punto; **S** segmenta únicamente el corte visible.
2. Pulsar **Segment All Slices [Shift-S]** para extender la segmentación del
   núcleo por el volumen. El modo inicial de proyección es `mask`, con IoU 0.5
   y extensión de caja 0.05; no son parámetros validados para todas las pilas.
3. Recorrer los cortes con el deslizador Z. Donde falle, añadir indicaciones,
   pulsar **S** y volver a **Segment All Slices**. La propagación vuelve a
   calcular los cortes con indicaciones y después los vecinos; no completa
   automáticamente la revisión. Revisar también los extremos y los cambios
   bruscos de forma, aunque la máscara central se vea bien.
   Cada pulsación usa todos los puntos y cajas que siguen en sus capas:
   por ejemplo, los de Z=18 y los añadidos después en Z=20. Se recalcula
   la máscara desde esas indicaciones; las ediciones pintadas directamente
   sobre ella pueden perderse al propagar. La propagación exterior puede
   detenerse por el umbral de coincidencia; el nombre del botón no garantiza
   que todos los cortes terminen con máscara.
4. Conservar los puntos positivos y negativos del mismo núcleo. En μSAM, un
   corte con un único punto negativo puede indicar el final del objeto; no
   usarlo accidentalmente como única indicación en un corte intermedio.
5. Usar `V1 Cellpose (referencia reescalada)` para contrastar con el lote
   anterior. Es una copia de sus etiquetas ampliada por vecino próximo,
   no una nueva segmentación nativa ni detalle recuperado. Sus IDs siguen
   siendo locales a cada plano. En modo `--resolucion lote`, la capa se llama
   `V1 Cellpose (comparación por corte)`.
6. Pulsar **Guardar V2 y vista 3D** en **Versión 2 · guardar y comparar**,
   al principio del panel derecho. Los controles están reunidos en un dock
   con desplazamiento vertical; arrastrar su separador izquierdo cambia la anchura.
   Se guarda el objeto de `current_object`; para este flujo no se utiliza
   **Commit [C]**, que vacía esa capa y mueve el resultado a otra.

El anotador trabaja en índices de corte y píxeles para respetar los controles
nativos de μSAM. La escala física se conserva en los manifiestos y se aplica
a las vistas HTML exportadas y a los cálculos de volumen.
Los marcadores se muestran a 3 píxeles y los contornos de las formas a 1 para
no tapar la señal. El diámetro del marcador no es el área que recibe el modelo:
los puntos se pasan como coordenadas y etiquetas positiva/negativa.

Se trabaja con **un núcleo por sesión**. Si una pila tiene varios, no dar por
segmentados todos al propagar uno: usar una carpeta distinta por núcleo y
revisar después sus relaciones y posibles solapamientos.

## Suavizado opcional

El guardado está **sin suavizado por defecto**. Para compararlo, activar
**Comparar suavizado**, empezar con `Sigma (µm) = 0.15` como valor de ensayo
y pulsar **Guardar V2 y vista 3D**. Sigma expresa la intensidad del suavizado,
no un nuevo umbral de Cellpose.

Se filtra en 3D la distancia firmada al borde, convirtiendo sigma a vóxeles
según cada espaciado. No se impone una elipse ni se completan cortes enteros
sin máscara. El original de V2 se conserva y se exporta una máscara suavizada
separada. El informe registra vóxeles añadidos/retirados, áreas por corte,
componentes y cambio de volumen. Revisar los dos contornos sobre la señal:
un volumen parecido o una superficie más lisa no demuestran mayor exactitud.
La máscara suavizada no sustituye la máscara de trabajo al reanudar.

## Archivos y reanudación

Todo lo que se conserva de esta pila queda en una carpeta:

```text
output/descartados/segmentacion/microsam/v2/resolucion-nativa/canales-g10/
├── version-2.json             # Procedencia, calibración y huellas de V1
├── dapi.tif                   # Señal de trabajo de la pila
├── cellpose-v1.tif            # Copia para comparar por corte
├── exclusion.tif
└── propuesta-001/
    ├── mascara.tif            # V2 sin suavizar, un núcleo en Z/Y/X
    ├── sesion.json            # Puntos, cajas, parámetros, versiones y huellas
    ├── indice-3d.html         # Abrir en el navegador
    ├── superficie-3d.html
    ├── mascara-suavizada.tif  # Solo si se pidió la comparación
    ├── superficie-suavizada.html
    └── comparacion-suavizado.json
```

Cada guardado crea `propuesta-002/`, `propuesta-003/`, etc.; no sobrescribe
las anteriores. El mismo comando de apertura retoma la última sesión completa
con su máscara sin suavizar, puntos, cajas y parámetros. **Guardar antes de
cerrar:** no hay guardado automático. Las exportaciones incompletas no se retoman.

Para abrir la primera propuesta:

```bash
xdg-open output/descartados/segmentacion/microsam/v2/resolucion-nativa/canales-g10/propuesta-001/indice-3d.html
```

Otras entradas y sesiones se eligen con `--entrada`, `--z` y `--salida`.
`--propuesta-2d /ruta/propuesta-001.tif` permite importar explícitamente un
corte de la misma resolución al iniciar una carpeta sin guardados. `--solo-preparar` verifica y
exporta las entradas sin abrir μSAM. Todos los resultados de V2 quedan
pendientes de revisión; no se admiten sus medidas en el análisis automáticamente.

Los controles de propagación están descritos en la
[documentación oficial de μSAM](https://computational-cell-analytics.github.io/micro-sam/).

Para comparar la tercera propuesta con extremos modelados o con un recorte
del tramo central aceptado, ver [ajuste geométrico](ajuste-geometrico.md).
