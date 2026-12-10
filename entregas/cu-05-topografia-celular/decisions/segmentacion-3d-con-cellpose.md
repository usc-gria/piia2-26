# Segmentación 3D automática con Cellpose-SAM

**Estado:** aceptada el 1 de diciembre de 2026; pendiente de implementar según el
[plan de segmentación 3D](../docs/plan-segmentacion-3d.md). Sustituye a
[la segmentación revisable con μSAM](segmentacion-revisable-con-microsam.md) como
fuente principal de máscaras y deja [el volumen a profundidad común](volumen-a-profundidad-comun.md)
como medida de comparación.

## Decisión

Segmentar cada pila completa con Cellpose-SAM (`cpsam_v2`, Cellpose 4.2.1.1) en
modo `do_3D=True`, con la anisotropía de la calibración Leica. μSAM y napari
quedan para corregir los núcleos que el control de calidad marque como dudosos.

- **Resolución de trabajo:** 0,25 µm/px en XY para las series de 63x con
  0,126 µm/px (RAW) y 0,126 µm/px para G10 y sus controles (0,063 µm/px nativos).
- **Contraste:** percentiles 1–99,8 sobre todos los vóxeles válidos de la pila.
- **Posproceso:** volumen mínimo de 150 µm³, criterio de borde en Z por
  intensidad propia de cada núcleo y suavizado fijo de σ = 0,15 µm. Se guardan
  la máscara sin suavizar y la suavizada.
- **Parámetros:** se fijan tras una calibración con 5–10 núcleos revisados a mano.
  Después no se cambian sin repetir la calibración.
- **Medidas:** volumen del núcleo completo, grosor en Z por anchura a media
  altura del perfil de intensidad, área máxima, ejes del elipsoide equivalente
  e inclinación del eje menor respecto a Z. El volumen del tramo central de 7 µm
  se conserva solo para comparar con los resultados anteriores.
- **Series:** RAW de 7 µm como serie principal, HDF de 30 µm solo con medidas 2D
  y G10 como resultado descriptivo con volumen completo e inclinación.
- **Ejecución:** las pilas completas necesitan más memoria que el equipo local
  (≥ 32 GB de RAM y una GPU de ≥ 24 GB). Pruebas y recortes en local con el
  entorno `vpc2`.

## Motivación

El diagnóstico del 1 de diciembre comparó las 51 máscaras guardadas con μSAM
con un ensayo de Cellpose-SAM 3D:

| Indicador | μSAM guardado | Cellpose-SAM 3D |
|---|---|---|
| Relleno: volumen / (área máxima × cortes) | 0,92 | 0,68–0,75 |
| Área de los cortes extremos / área máxima | 0,95 | 0,01–0,30 |
| `control 2 raw`, núcleo 2 | 879 µm³ | 700 µm³ |

Un elipsoide tiene un relleno de 0,67 y un cilindro de 1. SAM es un modelo 2D:
la propagación copia el contorno de corte en corte y la extensión en Z depende
de dónde se detiene la propagación o la revisión. El resultado son núcleos con
forma de cilindro y un sobrevolumen de hasta el 26 %. Cellpose en 3D ejecuta la
red sobre los planos XY, XZ e YZ, combina los flujos en un campo 3D y cierra
los núcleos siguiendo la intensidad.

Cellpose no resuelve el emborronamiento axial del microscopio: la máscara se
extiende 3–6 µm más que la anchura a media altura del perfil de intensidad.
Por eso se añade el criterio de borde en Z. En RAW la ventana de 7 µm ya cubre
el 69–87 % del volumen de Cellpose, así que ampliarla añadiría sobre todo señal
emborronada.

En G10 los núcleos se apoyan en las paredes del surco y aparecen inclinados en
XZ. Una ventana horizontal los corta en diagonal; con pasos de 0,33 µm en Z se
puede medir el núcleo completo con ejes independientes de la orientación.

La serie HDF (20x/0,75 en seco, 2 µm entre planos) tiene unos 5 cortes por
núcleo: un plano de error cambia el grosor en torno al 25 %.

## Alternativas

| Alternativa | Resultado o coste para este proyecto |
|---|---|
| Mantener μSAM con propagación | Contornos XY correctos, extremos en Z decididos por la persona que revisa y sesgo de cilindro. Un núcleo por sesión limita el número de núcleos. |
| Cellpose 2D por planos con asociación | Mismo problema en los extremos y fragmentación entre capas ya observada en el piloto. |
| Deconvolución previa | Ataca la causa física del emborronamiento. Requiere una PSF y validación; queda como trabajo futuro. |
| Subir `cellprob_threshold` | Encoge la máscara de forma global. Se evalúa en la calibración frente al criterio por intensidad. |
| Fine-tuning de Cellpose-SAM | Requiere anotaciones 3D de referencia que no existen. |

## Consecuencias

- Las 50 medidas admitidas con μSAM se conservan como referencia en
  `output/descartados/` y se presentan junto a la comparación con Cellpose.
- `prediccion/casos.py` y `medicion/comparacion.py` pasan a leer las nuevas tablas.
- La revisión visual pasa de todos los núcleos a una muestra más los casos dudosos.
- La precisión del borde en Z sigue limitada por la adquisición: 8 bits con
  poco rango útil y 1 µm entre planos en RAW.

## Referencias

- Ensayos del 1 de diciembre: `tmp/experimentos/diagnostico-segmentacion-2026-12-01/`
  y `tmp/experimentos/cellpose3d-g10-2026-12-01/` (locales, excluidos de Git).
- [Cellpose-SAM](https://github.com/MouseLand/cellpose) · `CellposeModel.eval(do_3D=True, anisotropy=...)`.
