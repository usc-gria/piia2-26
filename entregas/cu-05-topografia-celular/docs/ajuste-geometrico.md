# Aproximación de extremos inciertos

La tercera propuesta de μSAM contiene cortes centrales que el usuario considera
aceptables y cambios bruscos de forma en los extremos. La comparación conserva
**Z=13–30 exactamente**, según el intervalo elegido por el usuario. Esto es una
aceptación visual del tramo, no una referencia independiente de exactitud.

## Dos variantes conservadas aparte

- **Aproximación geométrica:** mantiene el centro y cierra los extremos mediante
  secciones decrecientes con perfil `sqrt(1-t²)`, inspirado en un elipsoide.
  Los cortes de cierre se toman de las indicaciones de parada del usuario:
  Z=6 y Z=46. No equivalen a extremos anatómicos confirmados.
- **Recorte:** conserva únicamente Z=13–30. Su volumen corresponde al tramo
  conservado y no al núcleo completo. El renderizado lo cierra con tapas planas,
  que tampoco representan una frontera biológica.

No se sobrescribe la propuesta 003 ni se incorpora ninguna de estas variantes
a las medidas aceptadas del proyecto. Los ajustes usan otra carpeta numerada,
fuera de las propuestas que el anotador retoma automáticamente.

## Cómo se construye la aproximación

Se estima una dirección del centro con regresión robusta en coordenadas físicas
sobre las secciones centrales. Cada extremo arranca de su sección de unión
(Z=13 o Z=30), que se va encogiendo hasta el corte de cierre.

La plantilla transita de la sección observada a una elipse de área y orientación
similares mediante campos de distancia físicos. Las secciones se intersectan
progresivamente en el sistema de la plantilla para impedir nuevos ensanchamientos
al alejarse del centro. Después se aplica el desplazamiento de la línea central.
Esto impone una regularidad geométrica; no reconstruye señal ausente ni prueba
que el núcleo real tenga esa forma. No se impone una esfera perfecta.

Se comparan las indicaciones del usuario con el modelo. En el primer ajuste,
**dos puntos positivos de Z=7 quedan fuera**. El informe los conserva como
contradicciones para revisión; no se mueven los puntos ni se altera la máscara
para ocultar el desacuerdo.

## Reproducir y revisar

Desde la carpeta del proyecto, en `vpc2` o en un entorno con el extra `[revision]`:

```bash
python -m topografia_celular.forma \
  --propuesta output/descartados/segmentacion/microsam/v2/resolucion-nativa/canales-g10/propuesta-003 \
  --fiables 13 30
```

Si no hay indicaciones de parada a ambos lados del tramo, hay que proporcionar
los cortes vacíos de cierre con `--limites Z_INICIO Z_FIN`. No se deducen de la
desaparición del contraste. Cada ejecución crea un ajuste nuevo.

Resultado del primer ajuste:

```text
output/descartados/segmentacion/microsam/v2/resolucion-nativa/canales-g10/ajuste-geometrico-001/
├── indice-3d.html       # Enlaces a las variantes y a SAM original; volúmenes y advertencias
├── aproximacion.tif    # Centro conservado y extremos modelados
├── aproximacion-3d.html
├── aproximacion-3d.png  # Dos ángulos con escala física
├── recorte.tif         # Solo Z=13–30
├── recorte-3d.html
├── perfiles.png        # Área y extensiones físicas por corte
├── contornos.png       # Contornos comparados sobre el DAPI
└── informe.json        # Procedencia, método, volúmenes, cambios, conflictos y huellas
```

El volumen del modelo es 763.76 µm³; 314.10 µm³ proceden de sus extremos
modelados (aproximadamente un 41 %). El tramo conservado suma 449.66 µm³ y
la máscara SAM original 767.41 µm³. La similitud entre el volumen original y
el modelado no demuestra que los contornos sean correctos: hay píxeles añadidos
y retirados en lugares diferentes. Los tres valores permanecen pendientes
de revisión y tienen significados distintos.
