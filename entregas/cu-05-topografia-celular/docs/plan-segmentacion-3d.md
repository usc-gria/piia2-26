# Plan de implementación: segmentación 3D con Cellpose-SAM

Plan del 1 de diciembre de 2026 para sustituir las máscaras de μSAM por una
segmentación 3D automática y rehacer las medidas antes de la presentación del
**11 de diciembre**. La decisión y su motivación están en el
[ADR de segmentación 3D](../decisions/segmentacion-3d-con-cellpose.md).

Este documento está pensado para que otra persona o agente continúe el trabajo
sin el contexto de la conversación en que se decidió. Cada fase tiene una
tarjeta en Trello con el mismo nombre.

## Cómo trabajar

- Leer antes `AGENTS.md` (local, ignorado en Git), el [ADR](../decisions/segmentacion-3d-con-cellpose.md)
  y la [spec de visión](../specs/vision-por-computador.md).
- Trabajar desde `entregas/cu-05-topografia-celular/`, **en la rama `main`**.
  Hacer **un commit por fase** (o por paso que deje los tests en verde), con
  mensajes `feat(cu-05): ...` / `docs(cu-05): ...` en español.
  No subir `data/`, `output/`, `tmp/` ni `var/`.
- **Entornos:** `vpc2` (Cellpose 4.2.1.1, Torch) para todo lo local y
  `topografia-microsam` solo para napari/μSAM. La `.venv` está desactualizada:
  no usarla.
- **Tests:** son `unittest`. Línea base: 87 pruebas en verde en los dos entornos.

  ```bash
  PYTHONPATH=src /home/veleiro/anaconda3/envs/vpc2/bin/python -m unittest discover -s tests
  ```

- **GPU local:** RTX 3060 Laptop con 6 GB y 14 GB de RAM. Sirve para recortes y
  pilas pequeñas. Las pilas completas de 1464 × 1464 necesitan un equipo con más
  memoria (fase 2).
- Los ensayos y diagnósticos van en `tmp/experimentos/<tema>-<fecha>/`. Los
  resultados definitivos van en `output/datos/`.
- Al terminar una fase: mover su tarjeta de Trello a **Hecho**, comentar el
  resultado con cifras y enlaces, y marcar aquí la fase como hecha.

### Qué debe hacer la persona del equipo

- Dejar preparado, antes de la fase 2, el acceso al equipo de cómputo que se
  vaya a usar. El agente no debe gestionar credenciales.
- Marcar los extremos en Z de la referencia en la fase 4 (unos 30–45 minutos).
- Revisar en napari la muestra y los casos dudosos en la fase 6.
- Confirmar con el grupo de investigación qué imágenes son réplicas
  independientes. No bloquea la segmentación, pero sí la evaluación del few-shot.

## Punto de partida

- Commits de base: `087a984`, `fc38851` y `4e53d65` (1 de diciembre).
- Ensayos locales que justifican la decisión:
  - `tmp/experimentos/diagnostico-segmentacion-2026-12-01/`: `montaje.png`
    (intensidades), `mascaras.png` (máscaras μSAM en XY/XZ), `comparacion.png`
    y `comparacion-3d.html` (μSAM frente a Cellpose 3D en `control 2 raw`).
  - `tmp/experimentos/cellpose3d-g10-2026-12-01/`: `segmentar.py`, `revisar.py`
    y figuras de `canales g10` y `canales g10 2`.
- Parámetros de los ensayos: `cpsam` en `control 2 raw` y `cpsam_v2` en G10, `do_3D=True`, `anisotropy = dz / dxy_trabajo`,
  `flow3D_smooth=1`, `cellprob_threshold=0`, `normalize=False` tras recortar por
  percentiles 1–99,8 y `max_size_fraction=1.0`.
- Problemas observados en el ensayo:
  1. Fragmentos de 33–68 µm³ junto a núcleos reales.
  2. Contorno estirado en Z por el emborronamiento axial, sobre todo por abajo
     en XZ: la máscara se extiende 3–6 µm más que la anchura a media altura
     del perfil.
  3. Bordes en dientes de sierra: cambian el volumen menos del 1 % con
     σ = 0,15 µm, pero la superficie un 13–27 %.
- Memoria: una pila RAW completa a 0,25 µm/px se convierte en unos
  520 × 732 × 732 vóxeles tras remuestrear Z, con varios GB de flujos.
  No cabe en local.

## Series y resolución de trabajo

| Serie | Pilas | Paso nativo XY / Z | Trabajo XY | Uso |
|---|---|---|---|---|
| RAW 7 µm (63x), macrófagos RAW 264.7 | `control raw`, `control 2 raw`, `control 3 raw`, `8 um surcos raw 2`, `8 um surcos raw`* | 0,126 / 1,0 µm | 0,25 µm | Principal: volumen, grosor y ejes |
| G10 10 µm (63x), hMSC | `canales g10`, `canales g10 2`, `canales g10 3`, `control 1`, `control 2`, `control 3` | 0,063 / 0,33 µm | 0,126 µm | Descriptiva: volumen completo, ejes e inclinación |
| HDF 30 µm (20x), fibroblastos dérmicos | `30 um HDF`, `30 um HDF 2`, `control 30 um HDF`, `control 30 um HDF 2` | 0,568 / 2,0 µm | nativa | Solo 2D: área máxima, elongación y orientación |

\* `8 um surcos raw` solo tiene overlays RGB. Usar la señal azul del overlay
(`--senal azul-overlay` en el lector actual) y marcar sus núcleos como de menor calidad.
Las carpetas `8 um surcos raw*` corresponden a surcos de **7 µm**
(`microsam/entrada.nombre_pila`).

Cada serie es un tipo celular distinto con un solo ancho de surco. La
comparación es siempre surco frente a control **dentro de la serie**; no se
modela el efecto del ancho entre series. Solo cuentan como «surco» los núcleos
sobre la zona grabada. Ver el [ADR de comparación por tipo celular](../decisions/comparacion-por-tipo-celular.md).

### Zona grabada (5 dic)

Marcar en cada pila la franja de surcos antes de la fase 5:

```bash
PYTHONPATH=src python -m topografia_celular.cellpose.zona --preparar
```

Genera `output/datos/revision-3d/zona-surcos/index.html` con la proyección de
máximos de las pilas aptas y los centroides de sus núcleos admitidos o por
revisar. Un clic añade un vértice e `Intro` cierra el polígono; «Todo el campo»
y «Excluir pila» cubren los otros casos. Los controles parten de «Todo el
campo». Al terminar, se descarga `zonas.json` y se aplica:

```bash
PYTHONPATH=src python -m topografia_celular.cellpose.zona --aplicar zonas.json
```

Escribe el registro común `output/datos/zonas-surcos.json` (polígonos en µm,
puntos `[y, x]`) y `cellpose3d/zona-surcos.json` en cada pila con los
identificadores dentro y fuera. `zona.en_zona(centroide_yx_um, zona)` decide
la pertenencia; una pila con surcos sin entrada en el registro queda pendiente.

## Fases

### Fase 0 · Lector unificado y preparación de la señal (2 dic)

**Objetivo:** una función que devuelva para cualquier pila el volumen DAPI en
`float32`, el espaciado Z/Y/X en µm, la máscara de exclusión y la procedencia.

- Reutilizar `microsam/entrada.describir` (TIFF directo `ch00` o `azul-overlay`,
  calibración XML) y `datos/entrada` + `datos/preprocesado` para las series
  antiguas RGB con anotaciones. No duplicar la lógica de calibración.
- Reducción en XY por factor entero (media de bloques, no saltar píxeles) hasta
  la resolución de trabajo de la tabla. Actualizar el espaciado.
- Contraste con percentiles 1–99,8 sobre los vóxeles válidos de toda la pila.
  Registrar los límites.
- Nuevo módulo sugerido: `src/topografia_celular/cellpose/volumen.py`.

**Aceptación:** tests con una pila sintética (orden Z, espaciado tras reducir,
exclusión a cero, percentiles reproducibles). Las 15 carpetas se leen sin
error, excepto las que ya se documentan como incompatibles; para esas se da
un motivo explícito.

### Fase 1 · Segmentación 3D local y flujos reutilizables (2–3 dic)

**Objetivo:** `segmentar_volumen(volumen, espaciado, parametros) → etiquetas, flujos, procedencia`.

- Reutilizar `cellpose/modelo.sesion_modelo` y `describir_modelo`, que ya
  registran la huella de los pesos y las versiones.
  `Configuracion` gana un bloque 3D: `do_3D`, `anisotropia`, `flow3D_smooth`,
  `umbral_probabilidad`, `resolucion_xy_um` y `volumen_minimo_um3`.
- **Guardar los flujos** (`dP` y `cellprob` en `float16`, comprimidos) para
  recalcular las máscaras con otros umbrales sin volver a ejecutar la red.
  Comprobar la firma de `cellpose.dynamics.compute_masks` o
  `resize_and_compute_masks` en 4.2.1.1.
- Comando: `python -m topografia_celular.cellpose.volumen --pila '<carpeta>' --salida <ruta> [--recorte z0:z1,y0:y1,x0:x1]`.
- Salida por pila: `output/datos/<serie>/<grupo>/<pila>/cellpose3d/` con
  `procedencia.json`, `etiquetas-propuesta.tif`, `flujos.npz` y `entrada.tif`.
  No tocar las carpetas de μSAM existentes.

**Aceptación:** repetir el ensayo de `control 2 raw` (recorte
`z 52:92, y 1150:1450, x 150:1000`, reducción ×2). Ese ensayo usó los pesos
`cpsam` anteriores; con `cpsam_v2` deben salir 7 ± 1 objetos con un relleno
de 0,65–0,80, y sus volúmenes quedan como nueva línea base. Recalcular desde los flujos con otro umbral
debe dar el mismo resultado que ejecutar la red con ese umbral.
`canales g10` y `canales g10 2` completos en local.

### Fase 2 · Ejecución de pilas completas en un equipo con más memoria (3 dic)

**Objetivo:** ejecutar la fase 1 sobre las pilas completas en una GPU de
≥ 24 GB con ≥ 32 GB de RAM.

- Requisito: acceso al equipo de cómputo preparado por la persona del equipo.
- La ejecución debe ser independiente del equipo concreto. El módulo sugerido
  es `src/topografia_celular/cellpose/remoto.py`, con las dependencias del
  ejecutor importadas de forma diferida y las mismas versiones que
  `pyproject.toml` (`cellpose==4.2.1.1`, `tifffile`).
- Trabajar con el volumen ya preparado en la fase 0 y recuperar etiquetas y
  flujos. Registrar en la procedencia la GPU, el entorno, las versiones y la
  duración.
- Opción de CLI: `--remoto`. Sin ella, todo sigue funcionando en local.

**Aceptación:** `canales g10 2` da en remoto el mismo resultado que en local
(igual número de objetos, volúmenes dentro de ±1 %). Las 15 pilas quedan
procesadas, o con un error documentado.

Ejemplo desde un entorno con Python 3.11 o posterior y acceso al equipo:

```bash
python -m pip install '.[remoto]'
python -m topografia_celular.cellpose.volumen --remoto --pila 'control 2 raw'
```

Por defecto, el ejecutor solicita una L40S y 32 GiB de RAM. Las variables
`TOPOGRAFIA_GPU` y `TOPOGRAFIA_MEMORIA_GIB` permiten ajustar esos recursos.
La salida tiene el mismo formato que una ejecución local y su procedencia
incluye GPU, entorno, duración y máximos de memoria observados. La barra cuenta
las tres orientaciones, el cálculo de las máscaras y el guardado. Una ejecución
conservada se puede recalcular con `--desde-flujos`.

**Verificación de paridad (1 dic):** `canales g10 2` dio los mismos cinco
objetos que la ejecución local. La mayor diferencia relativa de volumen fue
del 0,025 % y el menor IoU 3D entre máscaras emparejadas fue de 0,99975.

**Primera RAW completa (1 dic):** `control raw`, 130 × 732 × 732
vóxeles de trabajo, dio 90 propuestas en 8 min 45 s. Se observaron máximos de
14,4 GiB de RAM del proceso y 1,83 GiB asignados por PyTorch en la GPU.
Los cinco archivos de salida se recuperaron correctamente.

**Lote completo (2 dic):** las 15 pilas quedaron procesadas y se verificaron
las huellas, la forma de los TIFF y las dimensiones de los flujos. El lote
contiene 2.677 propuestas: 288 en RAW, 25 en G10 y 2.364 en HDF.

En la ejecución definitiva de `canales g10 2` con H200, los dos núcleos
conservados difirieron como máximo un 0,12 % en volumen frente a la propuesta
local, y un 0,06 % tras el refinado provisional. El fragmento 3 pasó de 42,56
a 43,27 µm³ (1,67 %); queda descartado por el filtro de 150 µm³.

### Fase 3 · Posproceso: fragmentos, borde en Z y suavizado (4 dic)

**Objetivo:** convertir la propuesta en máscaras medibles sin añadir vóxeles
fuera de la propuesta. El umbral de borde del 5 de diciembre (ver los casquetes
en la fase 4) relaja esta condición para RAW y hMSC.

1. **Volumen mínimo:** eliminar objetos de menos de 150 µm³ y registrarlos.
2. **Borde en Z por intensidad:** para cada objeto, suavizar la señal
   (σ ≈ 0,25 µm en XY y 0,5 µm en Z) y tomar como `I_ref` el percentil 90 dentro
   del núcleo erosionado. Quitar los vóxeles con intensidad menor que `f · I_ref`
   (f a calibrar en la fase 4; valores iniciales 0,3, 0,4 y 0,5). Después,
   conservar la componente conexa mayor y rellenar huecos por corte XY (los
   nucléolos son oscuros).
3. **Suavizado:** `medicion/suavizado.comparar` con σ = 0,15 µm. Guardar ambas
   versiones y el cambio de volumen.
4. **Incidencias** por objeto:
   - `toca_borde_xy`, `toca_extremo_z`, `n_planos < 3`.
   - `relleno > 0,85` (forma de cilindro sospechosa).
   - Varias componentes antes de conservar la mayor.
   - Extensión en Z menos FWHM mayor de 6 µm.
   - Volumen fuera del percentil 1–99 de la serie.

**Aceptación:** tests con un elipsoide sintético emborronado en Z (PSF gaussiana
conocida): el borde por intensidad recupera la extensión real ± 1 plano, el
suavizado con σ = 0,15 µm cambia el volumen menos del 2 % y nunca se añaden
vóxeles fuera de la propuesta. Figuras de revisión regeneradas para
`canales g10 2` sin los fragmentos 3–5.

Ejemplo con la propuesta guardada de G10:

```bash
PYTHONPATH=src python -m topografia_celular.cellpose.refinado \
  --entrada output/datos/10-um/surcos/canales-g10-2/cellpose3d --figura
```

La salida predeterminada es `refinado-f0.40/`, con las etiquetas refinadas y
suavizadas, el informe `refinado.json` y la figura si se pide. La fracción
0,4 es provisional. `--fraccion 0.3`, `--fraccion 0.5` y `--sin-recorte`
permiten generar las otras variantes en carpetas separadas. El informe conserva
los identificadores de Cellpose y las incidencias de borde de la propuesta.

Para calcular P1–P99 sobre los volúmenes refinados de una serie, pasar sus
`refinado.json` al mismo comando con `--serie REFINADO.JSON ... --salida INFORME.JSON`.
El informe de serie lista las pilas que faltan. Para el análisis definitivo,
usar una sola variante común a todas las pilas.

**Verificación (1 dic):** con la PSF sintética, ambos extremos se recuperaron
dentro de un plano en las escalas RAW y G10. El suavizado cambió el volumen
menos del 0,01 %. En `canales g10 2` quedaron los núcleos 1–2 y se descartaron
los fragmentos 3–5 (42,56, 31,91 y 35,36 µm³). El suavizado cambió sus volúmenes
un −0,4 % y un −0,6 %. Ambos conservan la incidencia de contacto con un extremo Z
de la propuesta.

### Fase 4 · Calibración mínima y comparación con μSAM (4–5 dic)

**Decisión provisional (2 dic):** se adopta la fracción **0,5**, elegida al revisar
los cortes XZ en el visor `output/datos/revision-3d/microsam-cellpose/`. Está
aplicada a las 15 pilas en `cellpose3d/refinado-f0.50/`, con `refinado-f0.40/`
como sensibilidad.

- En las pilas RAW completas, la proporción de volumen surcos/control apenas
  cambia entre 0,4 y 0,5 (1,56 frente a 1,57). El volumen absoluto baja un
  15–30 % frente a la propuesta sin refinar.
- Las paradas negativas de las sesiones μSAM **no** sirven como referencia
  de dónde termina el núcleo: eran marcas para detener la propagación.
- La anchura a media altura del perfil en Z (unos 8 µm en los controles RAW)
  queda como referencia orientativa frente a los 11–12 µm de extensión con 0,5.
- Una alternativa probada es separar ejes: XY con 0,4 y extremos en Z donde el
  perfil del núcleo baja del 40 % de su máximo. Queda pendiente de una
  referencia manual adecuada; los ensayos están en
  `tmp/experimentos/calibracion-fraccion-2026-12-02/`.

**Objetivo:** fijar `cellprob_threshold` y `f` con una referencia pequeña y
documentada.

- **Referencia:** 8 núcleos (3 de `control raw` o `control 2 raw`, 3 de
  `8 um surcos raw 2` y 2 de G10).
  - **XY:** el contorno del corte central de la máscara μSAM ya revisada. Es
    fiable en XY; el problema estaba en Z.
  - **Z:** la persona del equipo marca en napari el primer y el último corte
    con núcleo visible. Se guardan en `tmp/experimentos/calibracion-3d/referencia.json`.
- **Rejilla:** `cellprob_threshold` en {0, 1, 2} × `f` en {sin recorte, 0,3, 0,4, 0,5}.
  Recalcular desde los flujos guardados, sin repetir la red.
- **Criterios:** IoU del corte central ≥ 0,85 y error de los extremos en Z de
  como máximo 1 plano (1 µm en RAW, 0,33 µm en G10). Ante un empate, elegir la
  opción más simple.
- **Comparación con las 51 máscaras μSAM:** emparejar por solapamiento máximo y
  dar volumen, relleno, extensión en Z y diferencia relativa. Tabla y figura
  para la presentación.

- **Sensibilidad al preprocesado (observada en la fase 1):** en `canales g10 2`,
  reducir XY por media de bloques en lugar de saltar píxeles cambió el volumen
  un 25–30 %. El contorno XY es el mismo; la diferencia está en el extremo
  superior en Z, donde la señal es tenue. Calibrar siempre con el preprocesado
  definitivo de `cellpose/volumen.py` y no comparar con los ensayos del 1 de
  diciembre.

- **Visor de comparación:** el archivo local
  `output/datos/revision-3d/microsam-cellpose/index.html` permite seleccionar
  pila y núcleo. Incluye las 50 máscaras μSAM admitidas de las nueve pilas
  con anotaciones, emparejadas por solapamiento con las propuestas del lote.
  Muestra superficies, áreas por plano y cortes XY y XZ. Para abrirlo fuera
  del proyecto hay que conservar la carpeta completa, incluidos sus archivos
  auxiliares.

**Aceptación:** parámetros elegidos escritos en el ADR (sección Decisión) y en
`Configuracion`. Tabla `output/datos/comparacion-microsam-cellpose.csv` y figura.

**Recorte manual en Z (2 dic).** Para fijar los extremos de cada núcleo a mano:

```bash
PYTHONPATH=src python -m topografia_celular.cellpose.recorte --preparar
```

Genera `output/datos/revision-3d/recorte-z/index.html` con los núcleos admitidos
o por revisar del refinado 0,5 (504 en 13 pilas). Por núcleo muestra XZ, YZ,
XY y el perfil de intensidad en Z. Un clic mueve el límite más cercano;
`↑/↓` y `Mayús+↑/↓` ajustan el último y el primer plano, `Intro` acepta y
`D` descarta. Las decisiones se guardan en el navegador y se exportan con
«Descargar recortes.json». Después:

```bash
PYTHONPATH=src python -m topografia_celular.cellpose.recorte --aplicar recortes.json
```

Escribe `cellpose3d/recorte-manual-<variante>/` con las máscaras recortadas y el
volumen antes y después de cada núcleo. Solo quita planos; si el refinado
cambia después de preparar la página, se rechaza el archivo. El `recortes.json`
del 2 de diciembre no se llegó a aplicar: quitaba una mediana de un plano por
núcleo y solo cubría 2 núcleos RAW.

**Casquetes y revisión de marcados (5 dic).** Al mirar las máscaras del
refinado 0,5, los «picos» que se ven en 3D resultaron ser láminas pequeñas en
los extremos. En RAW, 234 de los 283 saltos laterales de más de 1 µm entre
planos consecutivos están en los dos planos de cada extremo. En esos planos, la
máscara ocupa de mediana el 7 % del área del plano mayor. Pesan alrededor del 4 % del
volumen. Ser más restrictivo en Z en general no está justificado: la extensión
de las máscaras es unas 1,45 veces la FWHM del perfil, y un elipsoide sin
emborronamiento ya da √2 ≈ 1,41 con este perfil (media sobre la huella XY).

```bash
PYTHONPATH=src python -m topografia_celular.cellpose.casquetes
```

Lee cada `refinado-f0.50/` y escribe `sin-casquetes-f0.50/` con el mismo
formato. Desde cada extremo quita los planos con menos del 10 % del área del
plano mayor, empezando por el más pequeño y dejando al menos 3 planos. Marca
como `revisar` los núcleos con un salto lateral del centroide de más de 1,5 µm
entre planos (`salto_lateral_entre_planos`) o con un plano intermedio 1,15 veces
mayor que sus dos vecinos (`pico_de_area_intermedio`). Resultado del lote: el
volumen baja de mediana un 0,8–1,1 % en RAW y quedan 22 núcleos RAW y 3 de G10
por revisar, todos de controles. Con los umbrales del 15 % y el 20 %, el
volumen bajaba un 1,7 % y un 2,6 % en RAW sin quitar muchos más saltos.

La página de recorte parte ahora de `sin-casquetes-f0.50` y añade una vista 3D
giratoria del borde de la máscara: azul lo que se conserva, gris los planos
fuera de los límites marcados y naranja los casquetes quitados. Incluye
**todos** los núcleos admitidos o por revisar (504 en 13 pilas), para poder
comprobar también que ninguno sean dos núcleos unidos. Los dudosos llevan ⚠,
el selector de pila indica cuántos hay y «Solo dudosos» los recorre primero.
`--solo-revisar` y `--series` permiten generar una página reducida.

Los límites se pueden **ampliar** hasta donde llegaba el refinado 0,5 antes de
quitar los casquetes: al aplicar, esos planos se recuperan del refinado de
origen, nunca de más allá. Para decidirlo, el plano XY muestra la señal del
microscopio en el plano bajo el ratón (cortes laterales, perfil, rueda, barra o
`AvPág`/`RePág`), con el contorno actual en azul y el casquete quitado en naranja.
Con los mosaicos de planos, la página ocupa unos 45 MB en local.

Las decisiones de cada variante se guardan aparte en el navegador. Como todos los
dudosos son controles, las correcciones deben aplicarse con el mismo criterio
en surcos para no corregir solo una condición.

**Umbral de borde a media altura (5 dic).** En la página se vio que en el
núcleo 1 de `control 1` (hMSC) el «pico» no era un pico. En los planos
13–16 y 23–25 el contorno del núcleo se ve nítido en el microscopio, pero la
máscara se quedaba en islas alrededor de los cromocentros. Las causas:

- La propuesta de Cellpose ya se queda corta en esos planos (en el plano 24,
  4.385 px frente a unos 9.500 de la sección), y el refinado por percentil no
  puede salir de ella.
- El umbral es único para todo el núcleo (0,5 × P90) y no tiene en cuenta que
  el fondo baja en los planos tenues.
- Por encima del plano 26 se ve un disco del mismo tamaño o mayor, con el borde
  cada vez más blando. Es luz desenfocada, no núcleo: la nitidez del borde
  baja a la mitad en los planos 13 y 31.

`refinado --umbral borde --fraccion 0.5` (salida `refinado-borde-f0.50/`) toma
como núcleo los vóxeles cuya señal suavizada supera el fondo local de su plano
más la mitad del contraste entre nucleoplasma (mediana de la huella central
erosionada) y fondo (mediana de un anillo de 1,5–4 µm alrededor, sin otros
núcleos). Es la isosuperficie a media altura, el criterio habitual de borde de
un objeto emborronado, y fija a la vez el contorno XY y los límites en Z. Puede
crecer hasta 1,5 µm fuera de la huella de la propuesta, nunca dentro de otro
núcleo, y registra el porcentaje que queda fuera (`fuera_de_propuesta_porcentaje`;
21 % en el núcleo del ejemplo). Después `casquetes` quita los extremos como antes
(`sin-casquetes-borde-f0.50/`) y vuelve a decidir `exceso_z_sobre_fwhm` con la
extensión que queda. Quedan por revisar 18 núcleos RAW y 2 de hMSC. Los planos de la cara superior siguen viéndose
irregulares: la isosuperficie corta ahí una cara casi horizontal, y eso no sesga
el volumen.

Solo se aplica a RAW y hMSC (63x). En HDF (20x en seco, 2 µm entre planos) el
emborronamiento axial supera el grosor del núcleo y la isosuperficie se alarga
en Z (de 11 a 14 planos de mediana); allí solo se usan medidas 2D y se conserva
`sin-casquetes-f0.50`. `VARIANTES_POR_SERIE` en `cellpose/recorte.py` fija la
variante de cada serie para la página de recorte y las zonas.

| Serie | Variante | Control (µm³) | Surco (µm³) | Surco/control |
|---|---|---|---|---|
| RAW | `sin-casquetes-f0.50` | 533 | 819 | +54 % |
| RAW | `sin-casquetes-borde-f0.50` | 631 | 913 | +45 % |
| hMSC | `sin-casquetes-f0.50` | 388 | 547 | +41 % |
| hMSC | `sin-casquetes-borde-f0.50` | 570 | 692 | +21 % |

Mediana de las medianas por imagen, con los núcleos admitidos o por revisar
dentro de la zona grabada (RAW: 171 núcleos en 3 controles y 36 en 2 surcos;
hMSC: 3 en 2 controles y 6 en 3 surcos). En RAW el efecto apenas cambia. En
hMSC se reduce a la mitad, porque los núcleos de control, aplanados, tenían más
planos de transición. Con tan pocos núcleos de hMSC, la cifra solo es
orientativa. Las decisiones que se hubieran guardado en la página sobre
`sin-casquetes-f0.50` no pasan a la nueva variante en RAW ni en hMSC.

**Comprobación con la cromatina en foco (5 dic).** Para distinguir el núcleo del
halo sin depender del umbral, `cellpose/cromatina.py` busca los cromocentros en
el plano en el que se ven nítidos. Son los máximos locales en 3D de un paso banda
en XY (σ 0,25–0,8 µm), con una ventana de ±1,5 µm en Z, dentro de la huella del
núcleo. Un plano con cromatina en foco es núcleo. El halo repite las manchas de
abajo en la misma posición XY, más anchas y tenues, pero no tiene manchas
propias. En el núcleo 1 de `control 1`, las 25 manchas más fuertes tienen el foco
entre los planos 13 y 28, y ninguna en 29–33. Su diámetro aparente pasa de
1,2 µm en foco a 2,3 µm a 2 µm de distancia.

El ancho axial de los cromocentros es de unos 2,5 µm. Los metadatos indican un
confocal STELLARIS 8, objetivo 63x/1,30 de glicerol y pinhole de 1 unidad
Airy, con el que cabría esperar menos de 1 µm. La diferencia apunta a un medio
de montaje distinto del glicerol (pendiente de confirmar con el grupo). Si es
acuoso, además, el paso real en Z sería alrededor de un 10 % menor que el nominal.

```bash
PYTHONPATH=src python -m topografia_celular.cellpose.cromatina
```

Escribe `output/datos/revision-3d/cromatina-en-foco.json`. Un núcleo pide
revisión (`cromatina_en_foco_fuera_de_limites`) si hay cromatina en foco a más
de max(1 plano, 0,5 µm) fuera de sus límites. La página de recorte lo marca con
⚠ y dibuja en el perfil las manchas (puntos morados) y su rango (barra morada).

| Variante | Serie | Condición | Núcleos | Con cromatina fuera de la máscara | Máscara más allá de la cromatina (mediana, suma de los dos lados) |
|---|---|---|---|---|---|
| `sin-casquetes-f0.50` | RAW | control | 171 | 92 a 1 plano; 0 por encima de la tolerancia | 0,0 µm |
| `sin-casquetes-f0.50` | RAW | surco | 37 | 23 a 1 plano; 0 por encima de la tolerancia | −1,0 µm |
| `sin-casquetes-f0.50` | hMSC | control | 3 | 3; 2 por encima de la tolerancia | −0,7 µm |
| `sin-casquetes-f0.50` | hMSC | surco | 8 | 0 | 1,7 µm |
| `sin-casquetes-borde-f0.50` | RAW | control | 171 | 71 a 1 plano; 0 por encima de la tolerancia | 0,0 µm |
| `sin-casquetes-borde-f0.50` | RAW | surco | 37 | 14 a 1 plano; 0 por encima de la tolerancia | 0,0 µm |
| `sin-casquetes-borde-f0.50` | hMSC | control | 3 | 0 | 1,0 µm |
| `sin-casquetes-borde-f0.50` | hMSC | surco | 8 | 0 | 2,8 µm |

En RAW, un plano equivale a 1 µm, el paso de la pila. Con la variante anterior,
la máscara cortaba cromatina en los tres controles de hMSC y en ningún surco, lo
que inflaba el efecto. Con el umbral de borde, ningún núcleo deja cromatina en
foco fuera de sus límites. Queda una asimetría en hMSC: la máscara pasa 2,8 µm de
la cromatina en surcos y 1,0 µm en controles. Puede deberse a la inclinación de
los núcleos dentro del surco, que alarga en Z el extremo más allá del último
cromocentro. También puede deberse a láminas tenues en los extremos: en el
núcleo 2 de `canales g10 3`, los planos 71–73 son dudosos (unos 4 % del volumen).
El efecto de hMSC se presenta como orientativo y, si se recortan esos planos en
la página, también en controles con el mismo criterio.

**Prueba de deconvolución (5 dic).** Se deconvolucionaron cuatro núcleos de hMSC
con Richardson-Lucy (30 iteraciones) y una PSF gaussiana de 0,3 µm en XY y
2,0, 2,5 o 3,0 µm en Z. Después se segmentaron con el mismo umbral de borde.
El experimento está en `tmp/experimentos/deconvolucion/`, sin versionar.

| Núcleo | Sin deconvolución | PSF Z 2,0 µm | PSF Z 2,5 µm | PSF Z 3,0 µm |
|---|---|---|---|---|
| `control 1` · 1 | 608 µm³ | 536 | 466 | 396 |
| `control 3` · 1 | 524 µm³ | 411 | 348 | 312 |
| `canales g10 3` · 2 | 874 µm³ | 803 | 760 | 719 |
| `canales g10 2` · 1 | 653 µm³ | 633 | 620 | 599 |

El halo baja (en `control 1`, del 45 % al 21–35 % del contraste a 2,5 µm del
centro) y los cromocentros pasan de 2,4 a 1,5 µm de alto. Pero el volumen depende
de la PSF supuesta, y mucho más en los controles, aplanados (−12 a −40 %), que en
los núcleos de G10, de unas 20 µm de alto en Z (−3 a −18 %). Con estos cuatro
núcleos, el cociente surco/control pasa de +35 % a +52–86 %. Además, con 2,5 y
3,0 µm la máscara de `control 1` termina por debajo del cromocentro que se ve en
foco en el plano 28. Eso indica que la PSF real no es simétrica, lo esperable con
un medio de montaje distinto del glicerol. Sin una PSF medida (microesferas o la
deconvolución del fabricante con el índice del medio correcto) la deconvolución
no sirve para el resultado. Sí muestra que el desenfoque axial afecta más a los
núcleos planos y que el volumen absoluto de hMSC tiene una incertidumbre de ese
orden.

**Revisión manual en Z (5 dic).** Se revisaron en la página los 504 núcleos de
las 13 pilas. Las decisiones están en `output/datos/revision-3d/recorte-z/recortes-2026-12-05.json`,
copia del archivo descargado. En `control 1` se actualizó la huella del refinado:
la variante se regeneró después de marcarla solo para recalcular
`exceso_z_sobre_fwhm`, y las máscaras y los límites son los mismos. La salida
está en `recorte-manual-<variante>/` en cada pila.

- **RAW:** se aceptaron todos los límites y se descartaron 2 núcleos de
  `control raw` (19 y 59, con salto lateral entre planos).
- **hMSC:** se ajustaron los límites de 5 núcleos: los dos de `control 1`, el de
  `control 3`, el de `canales g10` y el 1 de `canales g10 3`. Se descartaron el
  único núcleo de `canales g10 2` y el 12 de `canales g10 3`, que está fuera de
  la zona. En el núcleo 1 de `control 1` el último plano baja de 28 a 26 y deja
  fuera el cromocentro en foco del plano 28 (unos 25 µm³).
- **HDF:** se aceptaron todos los límites y se descartaron 45 núcleos; solo
  cuentan para las medidas 2D.

| Serie | Antes de la revisión | Después de la revisión |
|---|---|---|
| RAW | 631 → 913 µm³, +45 % (171 y 36 núcleos) | 631 → 913 µm³, +45 % (169 y 36 núcleos) |
| hMSC | 570 → 692 µm³, +21 % (3 y 6 núcleos) | 547 → 733 µm³, +34 % (3 y 5 núcleos) |

Mediana de las medianas por imagen, control → surco, dentro de la zona grabada.
En hMSC, el salto se debe sobre todo a que `canales g10 2` se queda sin núcleos y
sale de la comparación. Con su núcleo, los recortes por sí solos darían +23 %.
Con 2 imágenes por condición, el efecto de hMSC sigue siendo orientativo. El de
RAW no cambia con la revisión.

### Fase 5 · Medidas por núcleo (6 dic)

Una tabla por pila (`medidas.csv`) y otra por serie, con:

- `volumen_um3` (sin suavizar) y `volumen_suavizado_um3`.
- `grosor_z_fwhm_um`: anchura a media altura del perfil de intensidad en Z sobre
  la huella XY, restando el fondo de un anillo exterior e interpolando.
- `area_max_um2` y el corte en que ocurre.
- Ejes `a ≥ b ≥ c` y relaciones (`medicion/geometria.geometria`).
- `inclinacion_grados`: ángulo entre el eje menor y Z. Requiere que `geometria`
  devuelva también los autovectores (`eigh`).
- `volumen_tramo_7um`: centrado en el centro de masas en Z, con la lógica de
  pesos de `medicion/tramos.medir_tramo`. Solo para comparar.
- Incidencias, estado de revisión, `admitido_analisis` y huella de la máscara.
- `en_zona_surco`: centroide XY dentro de la zona del registro
  `output/datos/zonas-surcos.json` (`cellpose/zona.en_zona`). Vacío si la pila
  no tiene zona; esas pilas no entran en la comparación.
- En **HDF** se marcan como no admitidas las medidas 3D. Se calculan el área
  máxima, la elongación y la orientación en XY sobre el corte de área máxima.
- En **G10**, el grosor por FWHM no representa el grosor del núcleo inclinado:
  usar el eje `c` y la inclinación.

**Aceptación:** tests con elipsoides sintéticos rotados (ejes invariantes a la
rotación ± 3 % e inclinación correcta ± 3°) y con un elipsoide emborronado
(FWHM conocido ± 0,5 µm).

### Fase 6 · Revisión visual (7 dic)

- Muestra aleatoria del 10 % por pila (mínimo 3, semilla 2026) más todos los
  núcleos con incidencias. Partir de la variante de cada serie
  (`VARIANTES_POR_SERIE`); la muestra debe
  cubrir controles y surcos por igual, porque las incidencias de casquete
  solo aparecen en controles.
- Visor en napari (`topografia-microsam`) con la señal, las etiquetas editables
  y la lista de núcleos que revisar. Guardar `etiquetas-revisadas.tif` y una
  columna `revision` (`admitida`, `corregida`, `descartada` + nota). Se puede
  reutilizar la interfaz de `microsam/interfaz.py` para las correcciones.
- Recalcular las medidas de los corregidos.

**Aceptación:** todas las incidencias tienen una decisión. Se informa del
porcentaje de la muestra aleatoria que necesitó corrección, que sirve como
indicador de calidad para la presentación.

### Fase 7 · Integración con comparación y few-shot (8 dic)

- `medicion/comparacion.py`: resúmenes por condición con la mediana por imagen
  de volumen, grosor y ejes, solo con núcleos `en_zona_surco`. Una comparación
  surco/control por tipo celular, con su cambio relativo; RAW como principal y
  G10 y HDF aparte. No se ajustan tendencias frente al ancho entre series.
- `prediccion/casos.py`: regenerar `output/datos/few-shot/casos-por-imagen.json`
  desde las nuevas tablas, con `tipo_celular` en cada caso. Mantener la
  agrupación por carpeta y la advertencia de que la independencia de las
  réplicas está pendiente.
- Trasladar las tablas de tramos y las sesiones μSAM a `output/descartados/` con
  un registro de rutas, como en `tmp/experimentos/2026-11-10/traslados.json`.
- Regenerar las figuras de `presentacion/figuras/resultados/`.

**Aceptación:** los comandos de `ARCHITECTURE.md` funcionan sobre las nuevas
tablas y las figuras se regeneran sin pasos manuales.

### Fase 8 · Documentación y cierre (9 dic; margen el 10)

- Actualizar la [spec de visión](../specs/vision-por-computador.md) (segmentar,
  asociar entre capas, criterios), `ARCHITECTURE.md`, `README.md` y
  `docs/procesamiento.md` con los comandos nuevos.
- ADR con los parámetros definitivos y las cifras de la fase 4.
- Sección de limitaciones para la presentación:
  - 8 bits con poco rango útil.
  - Emborronamiento axial.
  - HDF solo en 2D.
  - Sin ground truth: la calibración es mínima.

**Aceptación:** tests en verde en los dos entornos y documentación sin
referencias a comandos retirados.

## Riesgos y salidas

| Riesgo | Salida |
|---|---|
| Sin acceso a un equipo con más memoria | Procesar por bloques en XY con solape (64 px) en local y unir por solapamiento. Más lento, pero viable. |
| El criterio por intensidad agujerea los núcleos | Rellenar huecos en 3D y por corte, o usar solo `cellprob_threshold`. |
| Calibración sin una opción que cumpla los criterios | Elegir la mejor, documentar el error obtenido y presentarlo como incertidumbre. |
| Falta tiempo antes del 11 | Prioridad: fases 0–5 en RAW, comparación con μSAM y figuras. G10 descriptivo y HDF 2D pueden quedar como trabajo en curso. |

## Estado

| Fase | Tarjeta | Estado |
|---|---|---|
| 0 · Lector y preparación | [Trello](https://trello.com/c/PBlANcFx) | Hecha el 1 dic: `cellpose/volumen.py`, `--comprobar` lee las 15 carpetas |
| 1 · Segmentación 3D local | [Trello](https://trello.com/c/sGbTGc5M) | Hecha el 1 dic: `--pila`, `--recorte`, `--desde-flujos`; G10 y G10 2 en `output/datos/10-um/surcos/*/cellpose3d/` |
| 2 · Pilas completas | [Trello](https://trello.com/c/cTLgEuDb) | Hecha el 2 dic: 15 pilas verificadas y control de paridad de G10 documentado |
| 3 · Posproceso | [Trello](https://trello.com/c/9fqIwzAJ) | Hecha. Admisión automática (2 dic): 493 admitidos, 11 por revisar y 2.173 excluidos; `30 um HDF 2` no apta |
| 4 · Calibración y comparación | [Trello](https://trello.com/c/SyMmqfTc) | En curso: fracción provisional 0,5 aplicada a las 15 pilas (`refinado-f0.50`); 0,4 como sensibilidad |
| Zona grabada | — | Hecha el 5 dic: 6 pilas con surcos marcadas y registro en `output/datos/zonas-surcos.json` |
| Casquetes | — | Hecha el 5 dic: `sin-casquetes-f0.50` en las 15 pilas; página con los 504 núcleos y 25 dudosos de RAW y G10 |
| Umbral de borde | — | Hecho el 5 dic: `sin-casquetes-borde-f0.50` para RAW y hMSC; HDF sigue con `sin-casquetes-f0.50` |
| Cromatina en foco | — | Hecha el 5 dic: ningún núcleo de RAW ni hMSC deja cromatina en foco fuera de los límites; marcada en la página |
| Revisión manual en Z | — | Hecha el 5 dic: 504 núcleos revisados; `recorte-manual-<variante>/` en las 13 pilas |
| 5 · Medidas | [Trello](https://trello.com/c/WaRhva8g) | Pendiente |
| 6 · Revisión | [Trello](https://trello.com/c/w0Exd1Kx) | Pendiente |
| 7 · Integración | [Trello](https://trello.com/c/LYfruOib) | Pendiente |
| 8 · Documentación | [Trello](https://trello.com/c/2LfRstR9) | Pendiente |
