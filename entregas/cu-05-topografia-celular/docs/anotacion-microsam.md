# Corrección interactiva con μSAM

El primer ensayo usa `canales g10`, Z=18, donde Cellpose incluye una prolongación
superior. Se empieza por un corte 2D para comprobar si los puntos o cajas ayudan.
La máscara resultante es una propuesta de ese objeto y corte, no una corrección
aceptada ni una sustitución de toda la pila.

## Entorno

Se utiliza un entorno Conda separado del de Cellpose. Para reproducir la
instalación desde la carpeta del equipo:

```bash
conda env create -f entorno-microsam.yml
conda activate topografia-microsam
python -m pip install --no-deps --no-build-isolation -e .
```

El entorno usa Python 3.11, μSAM 1.8.14 y PyTorch con CUDA. Para volver a abrir
el ensayo basta con activar el entorno; no hay que recrearlo ni reinstalar el
paquete en cada sesión. El modelo `vit_b_lm` está adaptado a microscopía óptica.
La primera carga puede descargar sus pesos; se guardan en
`tmp/modelos/micro-sam/`, y los embeddings en la carpeta del ensayo.

## Abrir y segmentar

```bash
conda activate topografia-microsam
python -m topografia_celular.anotacion
```

El comando prepara el corte y abre el anotador 2D. `--solo-preparar` permite
exportar las entradas desde el entorno actual sin instalar μSAM ni abrir una
ventana. `--z 12` selecciona el otro corte con un entrante profundo. Los datos
se leen del lote con umbral 1.1 y se comprueba su integridad antes de abrirlos.

1. Seleccionar `point_prompts`, en modo de añadir puntos. Poner un punto positivo
   (verde) dentro del cuerpo del núcleo, lejos del borde.
2. Pulsar **T** para elegir el tipo negativo (rojo) y poner un punto en la
   prolongación superior que se quiere excluir. El lanzador deselecciona
   previamente los puntos existentes para que el cambio no reclasifique el
   último punto colocado. Otra pulsación de T vuelve al tipo positivo.
3. Pulsar **S**, o `Segment Object`, para calcular la máscara. Si el resultado
   todavía incluye fondo o deja señal nuclear fuera, añadir puntos negativos
   o positivos respectivamente y volver a pulsar **S**.
4. Como alternativa, dibujar un rectángulo en la capa `prompts` alrededor del
   núcleo. Se puede combinar con puntos. Revisar que la caja no recorte la
   parte del núcleo que sí se quiere conservar.
5. Activar y desactivar `Cellpose original (comparación)` para contrastar los
   contornos sobre la misma señal. Esa capa es una copia; los archivos de
   origen no se modifican.
6. Pulsar **Guardar propuesta** en el panel `Guardar ensayo`. Se guarda el
   objeto de `current_object`, sus puntos y cajas. Para este flujo no hace falta
   pulsar `Commit [C]`, que mueve el resultado a otra capa y limpia las indicaciones.

La tecla T cambia el tipo de indicación y la S recalcula la segmentación; no
confundirlas con las herramientas generales de edición de etiquetas de napari.
Estos controles se describen en la
[documentación oficial de μSAM](https://computational-cell-analytics.github.io/micro-sam/).

## Dónde se guarda

El ensayo inicial está en `tmp/experimentos/micro-sam/canales-g10/z018/`:

- `dapi.tif`, `cellpose.tif` y `exclusion.tif`: entradas del ensayo.
- `ensayo.json`: plano, escala, hashes y parámetros del lote de origen.
- `guia-puntos.png`: ejemplo orientativo de un punto dentro y otro fuera.
- `embeddings.zarr/`: caché de la imagen calculada por μSAM.
- `propuesta-001.tif` y `propuesta-001.json`: primera propuesta guardada y sus
  indicaciones. Los siguientes guardados usan otro número, sin sobrescribirla.

Las coordenadas de puntos y cajas se registran en Y/X y píxeles de trabajo;
se conserva el espaciado para relacionarlas con las unidades físicas. No se
guardan propuestas vacías, con varios IDs o dentro de la exclusión. Todas
quedan pendientes de revisión y fuera del lote y sus medidas.

Tras revisar varios cortes, se decidirá si conviene extender la segmentación
interactiva en Z. Una corrección en Z=18 no arregla automáticamente Z=17 y Z=19.

Para trabajar sobre toda la pila conservando este ensayo, usar la
[segunda versión con μSAM 3D](segmentacion-v2.md). Antes de cambiar de ventana,
guardar la propuesta 2D para poder reutilizarla junto con sus puntos y cajas.
