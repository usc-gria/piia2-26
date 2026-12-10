# Revisión del lote nuevo y opciones para few-shot

Revisión del 17 de noviembre de 2026. Es una inspección de archivos y señal,
no una validación de máscaras ni una evaluación predictiva. Posteriormente se
ha adaptado el [anotador para seleccionar núcleos](seleccion-nucleos.md).
La elección del LLM y la evaluación siguen pendientes.

## Incorporación de los originales

Se ha incorporado `OneDrive_2_17-11-2026.zip` desde Descargas a `data/`,
conservando las carpetas y los nombres originales. El ZIP contiene 1.861 archivos
y una entrada de directorio. Se añadieron **1.218 archivos**, distribuidos en
**9 carpetas nuevas**. Otros **643 archivos ya eran idénticos** a los existentes;
no se sobrescribieron. El ZIP original permanece en Descargas.

El manifiesto local `output/descartados/inventarios/inventario-importacion-2026-11-17.json` registra
el SHA-256 del ZIP, tamaños, CRC32 y la acción aplicada a cada archivo.
Los originales siguen excluidos de Git.

## Qué contiene el lote nuevo

Las dimensiones y calibraciones siguientes proceden del XML Leica. El paso
se calcula como `Length / (NumberOfElements - 1)`, convertido de metros a µm.
Todos los TIFF nuevos se han abierto para comprobar sus cabeceras. Las
secuencias utilizadas para las vistas tienen todos los índices Z previstos.

| Carpeta | Z × Y × X | Paso XY (µm) | Paso Z (µm) | Exportaciones |
|---|---|---|---|---|
| `30 um HDF` | 22 × 1024 × 1024 | 0,56818 | 1,99986 | ch00 y overlay |
| `30 um HDF 2` | 93 × 1024 × 1024 | 0,56818 | 1,99986 | ch00 y overlay |
| `control 30 um HDF` | 48 × 1024 × 1024 | 0,56818 | 1,99986 | ch00 y overlay |
| `control 30 um HDF 2` | 33 × 1024 × 1024 | 0,56818 | 1,99986 | ch00 y overlay |
| `8 um surcos raw` | 49 × 1024 × 1024 | 0,18038 | 0,99993 | Solo overlay RGB |
| `8 um surcos raw 2` | 61 × 1464 × 1464 | 0,12613 | 0,99993 | ch00 y overlay |
| `control raw` | 130 × 1464 × 1464 | 0,12613 | 0,99993 | ch00 y overlay |
| `control 2 raw` | 86 × 1464 × 1464 | 0,12613 | 0,99993 | ch00 y overlay |
| `control 3 raw` | 89 × 1464 × 1464 | 0,12613 | 0,99993 | ch00 y overlay |

Son **611 posiciones Z nuevas**: 562 disponen de ch00 separado y 49 solo de
overlay. No representan 611 muestras independientes. El lote previo conserva
sus 407 planos DAPI; los datos ahora abarcan 15 carpetas.

Las exportaciones ch00 nuevas son monocromas uint8; los overlays son RGB uint8.
El nombre de carpeta `raw` no demuestra que sean datos originales del detector
sin transformación: lo inspeccionado son estos TIFF de 8 bits.

## Observaciones visuales y prioridad propuesta

- **`8 um surcos raw 2`: primera candidata para ensayar el flujo.** Hay varios
  objetos separados con contornos centrales claros y ch00 independiente. Un
  candidato alrededor de X=85, Y=130 µm tiene señal central clara hacia Z=34–41,
  pero pierde definición antes y después. Es un ejemplo de que una buena vista
  central no basta para decidir dónde termina el núcleo en 3D. Las coordenadas
  son aproximadas y relativas al campo; no son coordenadas absolutas de platina.
- **Controles RAW: candidatos para acompañar el ensayo.** Hay muchos objetos,
  varios aislados y otros en contacto, cortados por el marco o con menor
  definición. El plano de mejor señal varía con la posición del objeto; se ve
  especialmente en `control 3 raw`. No se debe iniciar toda la selección en un
  único Z ni considerar esa variación una medida de deformación nuclear.
- **`8 um surcos raw`: útil para revisión visual, con una limitación adicional.**
  Solo se recibió el overlay. La componente azul permite inspeccionar objetos
  con apariencia nuclear, pero hay una barra de escala integrada y debe
  confirmarse la identidad de la señal. Preferible solicitar ch00 separado.
- **Series HDF: conservar como bloque aparte.** Contienen muchos objetos, pero
  muestrean XY y Z con menos detalle. En `30 um HDF 2` hay abundante señal de
  fondo y estructuras alargadas en ch00. No sería mi primera prueba de volumen
  nuclear 3D. Esto no implica que todas sus células sean inutilizables.

Estas observaciones proceden de proyecciones máximas XY/XZ, cortes individuales
y secuencias de cortes de candidatos ilustrativos. Las proyecciones se usan
para navegar, no para medir el volumen. El contraste se ajustó por pila; el
blanco de una vista no demuestra saturación del TIFF. No se ha calculado un
recuento validado de núcleos ni admitido ningún objeto para análisis.

Las vistas, los scripts de inspección y el inventario detallado están en
`tmp/experimentos/revision-datos-2026-11-17/`. `resumen-9-pilas.png` compara las
nueve pilas; cada PNG individual muestra XY, un corte y XZ con escala física.
Los archivos `*-detalle-z.png` permiten revisar candidatos a lo largo de Z.

## Seleccionar objetos con μSAM

La propuesta es hacer **segmentación semiautomática de núcleos seleccionados**:

1. Usar una vista del campo para marcar candidatos e identificar su mejor Z.
2. Asignar a cada candidato un ID, una caja o punto inicial y su pila de origen.
3. Segmentar un núcleo con μSAM, propagar en Z y corregir los cortes necesarios.
4. Revisar separación de vecinos, bordes del campo y ambos extremos en Z.
5. Guardar la máscara, las indicaciones y la decisión de admisión o exclusión.
6. Extraer las medidas de las máscaras admitidas conservando su calibración.

En el anotador 3D, varios positivos pueden pertenecer al mismo objeto; no hay
que marcar distintos núcleos como si fueran indicaciones de un único objeto.
La documentación oficial describe el flujo de [anotación de μSAM](https://computational-cell-analytics.github.io/micro-sam/micro_sam.html#annotator-3d).
El lanzador del proyecto guarda actualmente un núcleo por sesión y depende de
un lote V1 previo. Para las imágenes nuevas convendría poder abrir la señal
directamente, sin exigir una segmentación Cellpose de todo el campo, y registrar
varios candidatos con guardados separados.

Si se recortan regiones para trabajar más cómodamente, hay que conservar margen
XY suficiente, el desplazamiento respecto al campo y la continuidad del objeto
en Z. No se deben confundir extremos difusos con señal recuperada mediante una
hipótesis geométrica.

Para reducir el sesgo de selección, definir las mismas reglas de visibilidad y
separación para cada condición. No seleccionar por ser redondos, pequeños o por
encajar con la respuesta esperada. Registrar candidatos excluidos y motivos.
Si solo se admiten núcleos claramente visibles, las conclusiones describirán
esa población seleccionada; no automáticamente todos los núcleos de la muestra.

## Más núcleos y ejemplos few-shot

Más núcleos revisados permiten describir mejor la variación dentro de un campo
y estabilizar su resumen. Sin embargo, 30 núcleos del mismo campo siguen
compartiendo la muestra, la condición y la adquisición. No deben repartirse al
azar entre contexto y prueba como si fueran 30 experimentos independientes.

Mantener la separación por muestra experimental y sus campos relacionados.
Para la primera versión, usar la mediana de volumen y ejes de los núcleos
admitidos de cada muestra, como establece la spec. Si todavía no se conocen las
réplicas, demostrar el funcionamiento de la integración con esa limitación
explícita, sin presentar una prueba de generalización.

No mezclar automáticamente series HDF, RAW y el lote anterior para aprender
solo topografía → morfología. Las etiquetas podrían indicar diferencias
biológicas, además de las diferencias de adquisición observadas.

## Información de las muestras

El equipo indica que no dispone de una ficha adicional. Los nombres se
conservan como etiquetas de origen; no se ha deducido una identidad biológica.

- `8 um surcos raw` y su segunda serie corresponden a surcos de **7 µm de
  anchura nominal**, coherente con **7uM** en los TIFF. Se conservan las carpetas
  originales.
- Las etiquetas **HDF** y **RAW** podrían representar tipos celulares distintos;
  hay que confirmar su significado y las condiciones de cultivo.
- Los XML HDF identifican DAPI; los RAW identifican **ALEXA 405** en azul, además
  de FITC y ALEXA 594 en otros canales. Confirmar qué señal marca el núcleo y
  pedir la exportación separada cuando solo existe overlay.
- Confirmar qué carpetas son campos de una misma muestra y cuáles corresponden
  a réplicas biológicas independientes. Una carpeta con sufijo `2` no lo prueba.
  El 23 de noviembre se comprobó que `control 2 raw` y `control 3 raw`
  comparten núcleos en la zona de solapamiento al alinear sus proyecciones
  del canal ch00. Para el piloto se puede usar una sola de esas capturas.
  Si se usan ambas, agruparlas y contar una sola vez los núcleos repetidos.
  La segunda pila de surcos se adquirió a más de 2,7 mm de esos controles
  según los XML. La pertenencia a una misma preparación experimental sigue
  pendiente de confirmación.

Pregunta preparada para quien proporcionó las imágenes:

> ¿Podéis indicarnos para cada carpeta el tipo celular, la condición y geometría
> del scaffold, y qué carpetas pertenecen a la misma muestra?
> En las series RAW, ¿qué marca la señal azul ALEXA 405? De la primera
> serie de surcos solo tenemos overlays; ¿podéis enviarnos el canal nuclear
> separado?

## Compatibilidad con el procesador Cellpose

Incorporar originales a `data/` no los convierte en entradas compatibles con
el procesador actual. La comprobación de lectura, sin ejecutar modelos, detecta:

- El buscador de planos exige `_ch00_SV.tif`, pero las nuevas series ch00 usan
  `_ch00.tif`.
- El lector exige una etiqueta DAPI y rechaza los XML con ALEXA 405.
- El flujo no contempla una pila que solo tenga overlays.

El anotador μSAM dispone ahora de una entrada directa independiente, descrita
en [selección de núcleos](seleccion-nucleos.md). El lector Cellpose conserva
sus requisitos originales. Por tanto, **`--todas` sobre `data/` incluye pilas que ese lector rechaza**.
Hasta adaptar y decidir la identificación de señal, seleccionar explícitamente
una pila del lote anterior, por ejemplo `--pila 'canales g10'`. No se ha relajado
la validación ni equiparado ALEXA 405 a DAPI automáticamente.

## Acceso gratuito al LLM

Opciones comprobadas en documentación oficial el 17 de noviembre de 2026.
Los límites y modelos dependen del proveedor y de la cuenta; no se ha creado
ninguna cuenta, activado facturación ni enviado datos.

| Opción | Acceso disponible | Valoración para el prototipo |
|---|---|---|
| Groq | API con plan gratuito y límites por modelo | Primera candidata para probar el flujo numérico sin cargar un LLM en el equipo. Elegir un modelo que admita el esquema de salida. |
| Gemini API / AI Studio | Cuota gratuita para determinados modelos; disponible también en el EEE | Alternativa para pruebas propias. Sus términos distinguen probar el servicio de ofrecer un cliente a usuarios en el EEE. |
| Azure for Students | 100 USD de crédito durante 12 meses, sin tarjeta al registrarse, sujeto a verificación y elegibilidad | Útil si se consigue acceso al servicio/modelo requerido; los créditos no garantizan ese acceso. Más configuración para este primer piloto. |
| LLM local | Sin coste por llamada; consumo del propio equipo | Alternativa si no se obtiene una API. El equipo tiene una RTX 3060 portátil de 6 GiB; habría que probar un modelo cuantizado que quepa con el contexto. No se ha medido su calidad ni latencia. |

Groq documenta el [plan gratuito y sus límites](https://console.groq.com/docs/rate-limits)
y las [salidas estructuradas](https://console.groq.com/docs/structured-outputs).
Gemini documenta su [cuota gratuita](https://ai.google.dev/gemini-api/docs/billing)
y las [condiciones de uso](https://ai.google.dev/gemini-api/terms), incluidas
las condiciones para ofrecer clientes en el EEE. La oferta de
[Azure for Students](https://azure.microsoft.com/en-us/pricing/offers/ms-azr-0170p/)
detalla crédito, plazo y elegibilidad.

Preferir un plan gratuito con cuota renovable a depender de una promoción de
duración desconocida. Para este pipeline el LLM necesita descriptores y medidas
de los ejemplos, no las imágenes originales. Guardar modelo, prompt, respuesta
y parámetros, y comparar con la media de entrenamiento en los mismos casos.

La recomendación provisional es **ensayar selección manual + μSAM en RAW y
probar una API gratuita para few-shot**, manteniendo separados los bloques y
sin cerrar todavía la elección del modelo ni atribuir efectos a la topografía.
