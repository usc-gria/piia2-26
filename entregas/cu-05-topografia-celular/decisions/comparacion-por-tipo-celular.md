# Comparar surco frente a control dentro de cada tipo celular

**Estado:** aceptada el 5 de diciembre de 2026, tras la reunión con el grupo de
investigación. Afecta a las fases 5 y 7 del
[plan de segmentación 3D](../docs/plan-segmentacion-3d.md) y al catálogo few-shot.

## Decisión

1. **Una comparación por tipo celular.** El resultado es el cambio relativo
   de cada medida entre surco y control dentro de una misma serie, con la mediana
   por imagen. Los tres efectos se muestran juntos solo para describirlos. No se
   ajusta un modelo ni una tendencia frente al ancho del surco usando varias
   series. RAW sigue siendo la comparación principal.
2. **Solo cuentan los núcleos sobre la zona grabada.** En cada pila con surcos
   se marca a mano la franja grabada, y un núcleo cuenta como «surco» si su
   centroide en XY cae dentro. En los controles lisos se usa el campo completo,
   salvo que se marque otra zona para quitar áreas sin scaffold. Es el criterio
   de «área equivalente» del artículo de referencia.
3. **El lote de MSC del 5 de diciembre no entra en las medidas 3D.** Se
   documenta como dato recibido y como trabajo futuro.

## Motivación

**Tipo celular y ancho de surco van juntos.** Cada tipo celular se cultivó
sobre un único ancho:

| Serie | Tipo celular | Surco | Fuente |
|---|---|---|---|
| `7-um` | Macrófago murino RAW 264.7 | 7 µm (carpetas `8 um surcos raw`) | Nombres de adquisición (iNOS) |
| `10-um` | Célula madre mesenquimal humana (hMSC, ATCC PCS-500-012) | G10: 10,0 ± 0,8 µm de ancho, 27,7 ± 2,6 µm de profundidad | [Artículo de referencia](https://doi.org/10.1002/adhm.202403992), Fig. 2M |
| `30-um` | Fibroblasto dérmico humano (HDF) | 30 µm | Nombres de adquisición (α-SMA, YAP) |

Con esos datos, un efecto atribuido al ancho no se distingue de la diferencia
entre macrófagos, MSC y fibroblastos. La mezcla tampoco aporta muestras:
cada tipo tiene sus propios controles.

**Zona grabada.** Los surcos ocupan una franja de la fibra, de unos 240 µm en
G10 y unos 320 µm en G80 según el artículo. A los lados, la fibra es lisa. En
los campos de 20x de HDF, la franja deja fuera parte de la fibra con núcleos.
Al marcar en `30 um HDF` una franja central de prueba quedaron dentro 102 de
los 118 núcleos admitidos o por revisar. En RAW, a 63x, el campo es de unos
185 µm y parece caer entero sobre la franja, pero hay que comprobarlo en cada
pila. En G10 las pilas ya son recortes de núcleos sobre los surcos.

**Lote de MSC a 10x.** Se recibieron siete pilas de MSC (control, G10 y G80) a
10x/0,40 en seco, con 1,515 µm por píxel y 5 µm entre planos. Un núcleo de MSC
ocupa uno o dos planos, de modo que el volumen no es medible. Las pilas sirven
para contar núcleos y medir forma 2D a escala de fibra. La carpeta
`control msc 2` llegó vacía y `control msc 1` y `control msc 3` no traen los XML
de metadatos.

## Alternativas

| Alternativa | Resultado o coste para este proyecto |
|---|---|
| Regresión del volumen frente al ancho con todas las series | Confunde tipo celular y ancho; el coeficiente no tiene interpretación. |
| Añadir el tipo celular como covariable | Con un ancho por tipo, la covariable absorbe todo el efecto del ancho. |
| Filtrar la zona grabada de forma automática | La franja se ve en HDF, pero en RAW el contraste del scaffold es tenue. Con unas 14 pilas, marcarla a mano lleva minutos y queda registrada. |
| Integrar el lote de MSC a 10x | Solo admite medidas 2D y no llega a tiempo para la presentación del 11 de diciembre. |

## Consecuencias y trabajo futuro

- `TIPOS_CELULARES` en `configuracion.py` asocia cada serie con su tipo
  celular. Los casos few-shot lo incluyen, y `preparar_solicitud` rechaza
  ejemplos de otro tipo celular.
- `cellpose/zona.py` genera la página para marcar las zonas y guarda el
  registro `output/datos/zonas-surcos.json`. La fase 5 añade la columna
  `en_zona_surco` y la fase 7 solo usa los núcleos dentro.
- Datos que pedir al grupo: el mismo tipo celular (preferiblemente RAW) con dos
  o más anchos de surco y su control, a 63x con 1 µm o menos entre planos;
  MSC en G80 a 63x, y las carpetas de control MSC completas.
