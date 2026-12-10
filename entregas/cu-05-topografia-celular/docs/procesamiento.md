# Procesamiento de pilas nucleares

## Organización del código

El [piloto Cellpose](../src/topografia_celular/cellpose/) conserva el
procesamiento inicial por planos y la asociación de máscaras en Z. Comparte
los lectores y el preprocesado del paquete [`datos/`](../src/topografia_celular/datos/).
Los nombres del proyecto, comentarios y documentación están en español. Los
parámetros de bibliotecas y el esquema previo del inventario conservan sus
nombres para mantener compatibilidad con Cellpose, TIFF y el notebook.

| Módulo | Responsabilidad |
|---|---|
| `configuracion.py` | Parámetros de ejecución y rutas predeterminadas. |
| `entrada.py` | Lectura Leica/TIFF, canal DAPI, orden Z y comprobación de dimensiones. |
| `preprocesado.py` | Propuesta de exclusión, proyección al submuestreo y contraste. |
| `modelo.py` | Carga de Cellpose, inferencia por plano y liberación de recursos. |
| `exportacion.py` | Procedencia, incidencias por instancia y escritura segura del registro JSON. |
| `ejecucion.py` | Preparación de pilas, procesamiento y seguimiento del lote. |
| `cli.py` | Argumentos y comandos de terminal. |
| `auditoria.py` | Inventario de todos los canales y overlays de las exportaciones. |
| `revision.py` | Integridad del lote guardado, calibración, exclusiones y vistas físicas. |
| `asociacion.py` | Identidad entre capas y registro de huecos o asociaciones ambiguas. |
| `continuidad.py` | Propuestas de contorno por interpolación entre vecinos del mismo objeto. |
| `superficies.py` | Mallas calibradas de las etiquetas, visor 3D autónomo y vistas PNG. |
| `medidas.py` | Volumen observado y geometría del elipsoide equivalente. |
| `postproceso.py` | Comando para verificar, asociar y exportar resultados provisionales. |

## Entorno y comandos

Desde la carpeta del equipo y con el entorno `vpc2` activo:

```bash
python -m pip install --no-deps --no-build-isolation -e .
python -m topografia_celular --todas --solo-validar
python -m topografia_celular --todas --paso-xy 2
```

Para guardar un lote completo en una carpeta fácil de localizar, desde esa
misma carpeta y con `vpc2` activo:

```bash
python -m topografia_celular --todas --salida output/datos/segmentacion/lote-nuevo
```

Este comando procesa todas las pilas y todos sus planos DAPI. En los datos
actuales son seis pilas y 407 planos, con el paso XY 2 del piloto. La ejecución
ya realiza la comprobación previa antes de cargar el modelo. La carpeta
`output/datos/segmentacion/lote-nuevo/` debe ser nueva; para repetir el lote se usa otro nombre
o se omite `--salida`, que genera una carpeta con fecha.

Al terminar, `output/datos/segmentacion/lote-nuevo/resumen.json` debe indicar
`"estado": "completado"`, con seis pilas en estado `completada` y 407 planos
guardados en total. El mensaje «Validada» solo indica la comprobación previa,
no que la segmentación haya terminado.

En un entorno nuevo, `python -m pip install -e '.[cellpose]'` instala el paquete
y las dependencias de inferencia; el notebook requiere además sus dependencias
en `notebooks/requirements-base.txt`.

La comprobación previa recorre las seis pilas antes de cargar el modelo. Los
pesos se cargan una sola vez por lote. La primera inferencia puede descargarlos
si todavía no están en la caché local.

Para comprobar una parte de una pila sin sobrescribir ejecuciones anteriores:

```bash
python -m topografia_celular --pila "control 1" --z-inicio 20 --z-fin 30 --salida tmp/experimentos/control-1-parcial
python -m topografia_celular.auditoria
```

`--z-fin` es exclusivo. El rango limita lo que se segmenta; la validación y el
contraste global siguen usando la adquisición completa. La normalización por
plano se selecciona con `--normalizacion plano`. El umbral de puntuación
predeterminado es 1.1 y el de flujo es 0.4; que una configuración funcione
visualmente en un caso no demuestra su exactitud en las demás pilas.

`--diametro` permite indicar el tamaño aparente en píxeles de la imagen de
trabajo que usa Cellpose para su reescalado interno. Por defecto no se fuerza
un diámetro. Es un ajuste del modelo, no una medida física del núcleo. Un ajuste
que recupera un corte puede empeorar otros; revisar la pila completa antes de
adoptarlo. Ver la [documentación de ajustes de Cellpose](https://cellpose.readthedocs.io/en/latest/settings.html).

`--umbral-probabilidad` conserva el nombre de la interfaz anterior, pero compara
la **puntuación del modelo**, no una probabilidad limitada a `[0, 1]` ni la
intensidad DAPI. Puede ser negativo o mayor que uno. Subirlo excluye píxeles de
menor puntuación; también puede recortar núcleos tenues o dejar un plano vacío.
`--umbral-flujo` controla otro filtro: la coherencia de cada máscara con los
flujos predichos. No equivale a un umbral de brillo.

Para comparar un ajuste conservando la ejecución anterior:

```bash
python -m topografia_celular --pila "canales g10" --umbral-probabilidad 1.1 --salida tmp/experimentos/prueba-umbral-nueva
```

En la comparación local del 10/11/2026, el umbral 1.1 eliminó una prolongación
espuria en el corte Z=25 de `canales g10`, sin añadir planos vacíos en sus 49
cortes. El umbral 2 también eliminó esa prolongación, pero perdió detecciones
en Z=4, Z=12 y Z=47. Esto identifica un candidato para esa pila; sus contornos
y vistas XZ/YZ siguen pendientes de corrección y revisión. No se establece
1.1 como configuración validada para las seis pilas. Se adopta como valor
predeterminado para la siguiente ejecución exploratoria,
conservando el lote anterior con 0.5. Las comparaciones y
ejecuciones se conservan en `tmp/experimentos/2026-11-10/revision-lote/umbral-extension/`,
`tmp/experimentos/2026-11-10/piloto-umbral1-1/` y `tmp/experimentos/2026-11-10/revision-umbral1-1/`.

## Exclusión de anotaciones

La detección automática propone un rectángulo alrededor del texto y la barra
del margen inferior. Debe revisarse visualmente. Si ocupa más del 12% de la
imagen, la comprobación se detiene para que se defina una exclusión manual con
`--pila` y `--roi y0,y1,x0,x1`. No se reutiliza una ROI manual para todas las
pilas, que tienen dimensiones distintas. `--sin-exclusion` permite desactivarla
de forma explícita cuando corresponda.

La ROI siempre está en píxeles nativos. Primero se construye su máscara nativa
y después se aplica el mismo submuestreo que a la imagen. Esa máscara se utiliza
para el contraste, la entrada al modelo y la salida; las anotaciones no deben
quedar desplazadas cuando `--paso-xy` es mayor que uno.

## Salidas y progreso

Cada ejecución crea una carpeta nueva en `output/datos/segmentacion/`, o en la
ruta indicada con `--salida`. Se rechazan rutas existentes y salidas dentro de
los datos originales. En un lote hay una subcarpeta por pila; en una ejecución
individual se usa la subcarpeta `mascaras/`.
Con `--solo-validar`, la salida predeterminada va a `tmp/validaciones/`.
Las comparaciones de parámetros y pilotos deben indicar `--salida
tmp/experimentos/nombre-del-ensayo`; `output/` se reserva para lotes conservados,
sus medidas y las vistas que se van a revisar.

```text
lote-<fecha-UTC>/
  resumen.json
  control-1/
    procedencia.json
    zona-excluida.tif
    mascara-z000.tif
    mascara-z001.tif
    ...
  canales-g10/
    ...
```

Cada máscara usa `uint32`: cero es fondo y los valores positivos son instancias
locales al plano. El JSON conserva el orden Z, unidades, espaciado de trabajo
Z/Y/X, desplazamiento del primer plano, parámetros, versiones, exclusión y
huellas de los archivos de entrada y de los pesos. Se registran las instancias
que tocan un borde o la zona excluida, sin eliminarlas automáticamente.

`resumen.json` distingue comprobación previa, ejecución y fallo. Cada pila
conserva su progreso en `procedencia.json` después de cada plano. Si una falla,
se continúa con las siguientes y el programa devuelve código 1. Una interrupción
con Ctrl+C detiene el lote, conserva el progreso y devuelve código 130. Las
pilas que no llegaron a ejecutarse quedan pendientes.

Conservar el progreso no implica reanudar automáticamente una ejecución. Para
repetir una pila fallida, usar `--pila` con una carpeta nueva y revisar el error
anterior. Una carpeta parcial no debe consumirse como una pila completa: el
módulo posterior debe comprobar `estado_ejecucion == "completada"`.

Estas son propuestas automáticas 2D pendientes de revisión. El postproceso
siguiente permite asociarlas y medirlas sin volver a ejecutar Cellpose.

## Asociación y medidas

```bash
python -m topografia_celular.postproceso --entrada output/datos/segmentacion/lote-nuevo --salida output/datos/revision-3d/nueva
```

Para una pila piloto y sus vistas físicas:

```bash
python -m topografia_celular.postproceso --entrada output/datos/segmentacion/lote-nuevo --pila "canales g10" --salida tmp/experimentos/piloto-nuevo --figuras
```

Las carpetas de salida deben ser nuevas y estar fuera de la entrada y de
`data/`. La opción `--solo-comprobar` comprueba el lote sin asociar ni medir.
Las figuras requieren `matplotlib`, incluido en el entorno del notebook o en
`python -m pip install -e '.[revision]'`.

Antes de medir se comprueban el estado del lote, rango Z, dimensiones, etiquetas,
áreas registradas, exclusión nativa, calibración y hashes de los TIFF/XML de
origen. Se guardan también huellas de las máscaras consumidas. Si el lote no
registraba fechas de modificación anteriores, no se afirma haberlas comprobado
retrospectivamente.

La asociación compara las regiones por su solapamiento dividido por el área
menor. Una coincidencia debe superar `--umbral` (0.25 por defecto) y ser única
en ambas direcciones. Una fusión o división inicia nuevas trayectorias y marca
todas las implicadas como ambiguas. El umbral es una regla operativa pendiente
de revisión, no una métrica de exactitud frente a una referencia.

`--huecos 1` permite mantener el ID si falta una detección intermedia; ese plano
sigue vacío. No se interpolan vóxeles ni se recupera señal no segmentada. Si la
región reaparece justo después del hueco permitido, se señala una posible
fragmentación sin fusionar las trayectorias.

Se exportan `mascaras-asociadas.tif` con ejes Z/Y/X, `asociaciones.csv` con la
correspondencia entre ID local y global, `asociacion.json` con parámetros/eventos
y `medidas.csv`, tanto por pila como combinado. Cada fila es un objeto asociado
automáticamente; una trayectoria fragmentada no demuestra un núcleo independiente.

El volumen observado es `n_voxeles × Δz × Δy × Δx`. Los ejes `a ≥ b ≥ c` son
los **diámetros** de un elipsoide equivalente según segundos momentos: se calcula
la covarianza de los centros físicos, se añade `diag(Δz², Δy², Δx²)/12` para
representar la extensión de los vóxeles y se usa `2√(5λ)` por autovalor. El
elipsoide es equivalente por momentos; su volumen no tiene por qué coincidir
con el del contorno segmentado. Los centros se expresan respecto a los ejes
de la imagen, incluyendo el desplazamiento del rango Z solicitado.

Se señalan bordes XY/Z, exclusiones, regiones discontinuas, objetos de un plano,
huecos, asociaciones ambiguas y posibles fragmentaciones. Todas las filas salen
con `revision=pendiente` y `admitido_analisis=False`, incluso sin incidencias
automáticas. Revisar las máscaras y corregirlas antes de utilizar esas medidas
como ejemplos del predictor. El código comprueba cálculos y trazabilidad;
una ejecución completada no demuestra exactitud de la segmentación.

## Superficie 3D de las máscaras

```bash
python -m topografia_celular.postproceso --entrada output/descartados/segmentacion/cellpose/umbral-1-1 --salida output/datos/revision-3d/nueva --figuras --superficies
```

`--superficies` añade `superficie-3d.html`, `superficie-3d.png` y
`superficies.json` a cada pila. Requiere el extra `[revision]`, con Matplotlib,
scikit-image y Plotly. El HTML incorpora su biblioteca y sus mallas: se puede
abrir directamente en el navegador sin conexión ni servidor. Permite girar,
acercar y seleccionar un objeto asociado. El PNG muestra dos ángulos.
El archivo `indice-3d.html` de la salida reúne los enlaces y las imágenes de
todas las pilas.

Se extrae una isosuperficie 0.5 mediante
[marching cubes de scikit-image](https://scikit-image.org/docs/stable/api/skimage.measure.html#skimage.measure.marching_cubes).
Los vértices respetan el espaciado y el origen de las máscaras; se representan
en X/Y/Z y micrómetros, con la misma escala física en los tres ejes. El color
indica la coordenada Z. No se suaviza, simplifica ni rellena la segmentación;
se conservan los salientes y las regiones separadas por cortes vacíos. La
superficie interpola la frontera entre vóxeles y sirve para inspección; los
volúmenes se siguen calculando con el recuento de vóxeles, no con esa malla.

Un margen de fondo permite dibujar los objetos que alcanzan el marco. Eso
cierra gráficamente las superficies truncadas, sin demostrar que el núcleo
termine ahí; se registra `toca_borde`. Los IDs pueden representar fragmentos
por fallos de detección o asociación. `superficies.json` registra el algoritmo,
los parámetros, las versiones, la calibración y la huella del TIFF visualizado.
Estas vistas muestran las etiquetas actuales, sin incorporar las propuestas
de interpolación de `continuidad.py`.

## Propuestas por continuidad en Z

`continuidad.proponer` recibe una pila con IDs **ya asociados**, el índice del
corte, el ID del objeto, su espaciado Z/Y/X y la exclusión. Compara la máscara
actual con una forma intermedia entre sus dos vecinos inmediatos. Para construir
esa forma interpola distancias firmadas al contorno, calculadas en micrómetros,
en lugar de copiar directamente la máscara anterior. La transformación de
distancia usa la [API de SciPy](https://docs.scipy.org/doc/scipy/reference/generated/scipy.ndimage.distance_transform_edt.html).

Devuelve una máscara booleana propuesta y un informe con solapamiento entre
vecinos, discrepancia respecto al corte actual, píxeles añadidos/retirados y
cambio hipotético de volumen. Estas comparaciones expresan concordancia
geométrica; no son exactitud frente a una referencia manual. El método exige
que el objeto esté presente en ambos vecinos y no extrapola en los extremos.
Se señalan colisiones con otras etiquetas, exclusiones y regiones discontinuas.
Los IDs locales coincidentes de Cellpose no sirven como identidad 3D.

La función no modifica la pila ni alimenta el cálculo de medidas. Las propuestas
se conservan separadas y requieren revisar la señal del corte actual y las
asociaciones. Un borde puede cambiar por la forma real del núcleo; además, un
error compartido por varios vecinos puede mantenerse al interpolar. La
interpolación geométrica por sí sola no comprueba esa señal.

En el ensayo local del 10/11/2026, con umbral 1.1, la propuesta para `canales
g10` Z=12 completa un entrante profundo tomando Z=11 y Z=13. Z=12 conserva una
sola componente; la separación en dos componentes se encuentra en Z=16. Para
Z=18 la prolongación incorrecta persiste porque también está en Z=17 y Z=19.
En `control 1` del lote inicial (umbral 0.5), Z=15 permite proponer el núcleo
superior a partir de Z=14 y Z=16. No se completa el inferior: su detección
también falta en Z=14 y su identidad entre vecinos no está resuelta. Las
máscaras, cambios, comparaciones y procedencia del ensayo se guardan en
`tmp/experimentos/2026-11-10/revision-continuidad/`, sin reemplazar originales ni medidas.

## Verificación

```bash
python -m unittest discover -s tests -v
```

Las pruebas sintéticas comprueban coordenadas de exclusión, contraste, escala,
exportación, conservación de originales, carga única del modelo, fallos e
interrupciones. No miden la calidad biológica de la segmentación.
Las pruebas de continuidad comprueban propuestas para huecos y entrantes,
conservación de originales, detección de colisiones y la limitación ante un
error repetido en los vecinos.

## Archivos versionados

Se versionan el código, las pruebas, las dependencias (`pyproject.toml` y
`uv.lock`), la documentación técnica y los notebooks sin salidas de ejecución.
Las notas internas de planificación, seguimiento y referencias de Trello se
conservan localmente y están excluidas por nombre en `.gitignore`.
`output/`, `data/`, `tmp/`, `.venv/`, cachés Python y metadatos de instalación
quedan fuera de Git. El inventario del auditor se guarda en
`output/datos/inventarios/inventario-metadatos.json`; los pesos y cachés siguen en `tmp/`.

Los notebooks pueden incluir imágenes experimentales en sus salidas aunque
`data/` esté ignorada. Antes de preparar un commit, conservar la versión
ejecutada en `output/datos/notebooks/` y limpiar las salidas del notebook versionado.
