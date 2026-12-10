"""Superficies de las etiquetas guardadas para inspección tridimensional."""

from dataclasses import dataclass
from html import escape
from importlib import metadata
from importlib import import_module
from pathlib import Path
from urllib.parse import quote

import numpy as np

from ..datos.archivos import guardar_json, huella


@dataclass
class Superficie:
    identificador: int
    vertices_xyz: np.ndarray
    caras: np.ndarray
    toca_borde: bool


def extraer(etiquetas: np.ndarray, espaciado_zyx, origen_zyx) -> list[Superficie]:
    """Extraer la isosuperficie 0.5 sin suavizar, rellenar ni reducir la rejilla."""
    from skimage.measure import marching_cubes

    etiquetas = np.asarray(etiquetas)
    espaciado, origen = np.asarray(espaciado_zyx, dtype=float), np.asarray(origen_zyx, dtype=float)
    if (etiquetas.ndim != 3 or min(etiquetas.shape) < 1
            or not np.issubdtype(etiquetas.dtype, np.integer) or np.any(etiquetas < 0)):
        raise ValueError("Se requieren etiquetas enteras no negativas en Z/Y/X.")
    if (espaciado.shape != (3,) or origen.shape != (3,) or not np.isfinite(espaciado).all()
            or not np.isfinite(origen).all() or np.any(espaciado <= 0)):
        raise ValueError("Se requieren espaciados positivos y un origen finito en Z/Y/X.")

    superficies = []
    # Evitar que unique aplane y ordene una copia de toda la pila en memoria.
    identificadores = set()
    for plano in etiquetas:
        identificadores.update(np.unique(plano).tolist())
    for identificador in sorted(identificadores):
        if identificador == 0:
            continue
        objeto = etiquetas == identificador
        region = []
        for eje in range(3):
            presencia = np.flatnonzero(objeto.any(axis=tuple(e for e in range(3) if e != eje)))
            region.append(slice(int(presencia[0]), int(presencia[-1]) + 1))
        toca_borde = any(r.start == 0 or r.stop == n for r, n in zip(region, etiquetas.shape))

        # El margen permite dibujar incluso objetos truncados. Su tapa en el marco
        # no demuestra que el núcleo real esté cerrado; se registra toca_borde.
        recorte = np.pad(objeto[tuple(region)], 1, constant_values=False).astype(np.float32)
        vertices, caras, _, _ = marching_cubes(
            recorte, level=0.5, spacing=tuple(espaciado), step_size=1, allow_degenerate=False,
        )
        desplazamiento = np.array([r.start - 1 for r in region]) * espaciado + origen
        vertices = (vertices + desplazamiento)[:, ::-1]
        superficies.append(Superficie(int(identificador), vertices, caras, toca_borde))
    return superficies


def figura_interactiva(superficies: list[Superficie], nombre: str):
    """Permitir giro, zoom y selección de objetos con proporciones físicas iguales."""
    import plotly.graph_objects as go

    figura = go.Figure()
    for superficie in superficies:
        x, y, z = superficie.vertices_xyz.T
        i, j, k = superficie.caras.T
        figura.add_trace(go.Mesh3d(
            x=x, y=y, z=z, i=i, j=j, k=k, intensity=z, coloraxis="coloraxis",
            name=f"Objeto {superficie.identificador}", flatshading=True,
            lighting=dict(ambient=0.65, diffuse=0.7, specular=0.1, roughness=0.9),
            hovertemplate=(f"Objeto asociado {superficie.identificador}<br>"
                           "X: %{x:.2f} µm<br>Y: %{y:.2f} µm<br>Z: %{z:.2f} µm<extra></extra>"),
        ))
    botones = [dict(label="Todos los objetos", method="update",
                    args=[{"visible": [True] * len(superficies)}])]
    for posicion, superficie in enumerate(superficies):
        botones.append(dict(label=f"Objeto {superficie.identificador}", method="update",
                            args=[{"visible": [i == posicion for i in range(len(superficies))]}]))
    figura.update_layout(
        title=dict(text=f"{escape(nombre)} · máscara 3D", x=0.03),
        scene=dict(xaxis_title="X (µm)", yaxis_title="Y (µm)", zaxis_title="Z (µm)",
                   aspectmode="data", camera=dict(eye=dict(x=1.6, y=-1.8, z=1.1))),
        coloraxis=dict(colorscale="Viridis", colorbar=dict(title="Z (µm)")),
        updatemenus=[dict(buttons=botones, direction="down", x=0, y=1.08, xanchor="left")],
        margin=dict(l=0, r=30, t=100, b=0), height=700, template="plotly_white",
    )
    if superficies:
        figura.update_layout(coloraxis=dict(
            cmin=min(s.vertices_xyz[:, 2].min() for s in superficies),
            cmax=max(s.vertices_xyz[:, 2].max() for s in superficies),
        ))
    if not superficies:
        figura.add_annotation(text="La pila no contiene máscaras.", x=0.5, y=0.5, showarrow=False)
    return figura


def dibujar(superficies: list[Superficie], nombre: str, destino: Path,
            aviso: str = "Asociación automática pendiente de revisión") -> None:
    """Guardar dos ángulos de la superficie con la misma escala en X/Y/Z."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import MaxNLocator
    from mpl_toolkits.mplot3d.art3d import Poly3DCollection

    figura = plt.figure(figsize=(12, 6), layout="constrained")
    if not superficies:
        figura.text(0.5, 0.5, "La pila no contiene máscaras.", ha="center")
    else:
        puntos = np.concatenate([s.vertices_xyz for s in superficies])
        minimo, maximo = puntos.min(axis=0), puntos.max(axis=0)
        amplitud = maximo - minimo
        margen = np.maximum(amplitud * 0.04, 0.05)
        normalizar = plt.Normalize(minimo[2], maximo[2])
        for posicion, azimut in enumerate((-55, 35), 1):
            eje = figura.add_subplot(1, 2, posicion, projection="3d")
            for superficie in superficies:
                triangulos = superficie.vertices_xyz[superficie.caras]
                colores = plt.cm.viridis(normalizar(triangulos[:, :, 2].mean(axis=1)))
                eje.add_collection3d(Poly3DCollection(
                    triangulos, facecolors=colores, edgecolors="none", rasterized=True,
                ))
            eje.set_xlim(minimo[0] - margen[0], maximo[0] + margen[0])
            eje.set_ylim(minimo[1] - margen[1], maximo[1] + margen[1])
            eje.set_zlim(minimo[2] - margen[2], maximo[2] + margen[2])
            eje.set_box_aspect(amplitud + 2 * margen)
            eje.set(xlabel="X (µm)", ylabel="Y (µm)", zlabel="Z (µm)", title=f"Vista {posicion}")
            for eje_coordenada, cantidad in ((eje.xaxis, 3), (eje.yaxis, 4), (eje.zaxis, 4)):
                eje_coordenada.set_major_locator(MaxNLocator(cantidad))
            eje.view_init(elev=25, azim=azimut)
        barra = figura.colorbar(plt.cm.ScalarMappable(norm=normalizar, cmap="viridis"),
                                ax=figura.axes, shrink=0.65, pad=0.04)
        barra.set_label("Z (µm)")
    figura.suptitle(f"{nombre} · superficie de las máscaras\n{aviso}")
    figura.savefig(destino, dpi=150)
    plt.close(figura)


def guardar(etiquetas: np.ndarray, procedencia: dict, salida: Path) -> dict:
    """Exportar HTML autónomo, imagen y parámetros de la superficie mostrada."""
    try:
        # Verificar el extra antes de generar ninguna salida parcial.
        for dependencia in ('plotly', 'skimage', 'matplotlib'):
            import_module(dependencia)
    except ImportError as error:
        raise RuntimeError("Las superficies requieren instalar el extra [revision].") from error

    superficies = extraer(etiquetas, procedencia["spacing_mascara_um_zyx"],
                         procedencia["origen_mascara_um_zyx"])
    figura = figura_interactiva(superficies, procedencia["pila"])
    aviso = (
        "<p>Arrastra para girar; usa la rueda para acercar. Selecciona un objeto en el desplegable. "
        "El color indica Z en micrómetros. Máscaras automáticas pendientes de revisión; "
        "los IDs pueden corresponder a fragmentos. Sin suavizado ni relleno de huecos. "
        "Los objetos que alcanzan un borde pueden estar truncados.</p>"
    )
    pagina = figura.to_html(full_html=True, include_plotlyjs=True, config={
        "responsive": True, "displaylogo": False, "scrollZoom": True,
        "toImageButtonOptions": {"format": "png", "filename": "mascara-3d"},
    })
    pagina = pagina.replace("<html>", '<html lang="es">', 1)
    pagina = pagina.replace("<head>", '<head><meta charset="utf-8"><title>'
                            + escape(procedencia["pila"]) + ' · máscara 3D</title>', 1)
    pagina = pagina.replace("<body>", '<body style="font-family: sans-serif">' + aviso, 1)
    (salida / "superficie-3d.html").write_text(pagina, encoding="utf-8")
    dibujar(superficies, procedencia["pila"], salida / "superficie-3d.png")
    informe = {
        "estado": "visualizacion_pendiente_revision", "pila": procedencia["pila"],
        "archivo_mascaras": "mascaras-asociadas.tif",
        "sha256_mascaras": huella(salida / "mascaras-asociadas.tif"),
        "metodo": "marching_cubes", "nivel": 0.5, "paso_malla": 1,
        "suavizado": False, "relleno_huecos": False,
        "espaciado_um_zyx": procedencia["spacing_mascara_um_zyx"],
        "origen_um_zyx": procedencia["origen_mascara_um_zyx"], "ejes_vertices": "XYZ",
        "parametros_cellpose": procedencia["parametros_cellpose"],
        "versiones": {p: metadata.version(p) for p in ("plotly", "scikit-image", "matplotlib")},
        "objetos": [{"id_objeto": s.identificador, "vertices": len(s.vertices_xyz),
                     "triangulos": len(s.caras), "toca_borde": s.toca_borde} for s in superficies],
        "limitacion": "La malla representa etiquetas, no una reconstrucción validada del núcleo real. "
                      "El margen de fondo cierra las superficies truncadas en el marco.",
    }
    guardar_json(salida / "superficies.json", informe)
    return informe


def indice(salida: Path, pilas: list[dict]) -> None:
    """Reunir las vistas del lote con enlaces relativos que funcionan sin servidor."""
    entradas = []
    for pila in pilas:
        carpeta = quote(pila["carpeta"])
        nombre = escape(pila["pila"])
        entradas.append(
            f'<li><h2>{nombre}</h2><p>{pila["objetos_asociados"]} objetos asociados · '
            f'{pila["planos"]} cortes</p><a href="{carpeta}/superficie-3d.html">'
            f'Abrir vista interactiva de {nombre}</a><br>'
            f'<a href="{carpeta}/superficie-3d.html"><img src="{carpeta}/superficie-3d.png" '
            f'alt="Dos ángulos de la máscara de {nombre}" loading="lazy"></a></li>'
        )
    pagina = (
        '<!doctype html><html lang="es"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<title>Revisión 3D de las máscaras</title><style>'
        'body{font-family:system-ui,sans-serif;max-width:1200px;margin:2rem auto;padding:0 1rem}'
        'ul{list-style:none;padding:0;display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,400px),1fr));gap:2rem}'
        'img{max-width:100%;height:auto}h2{margin-bottom:.3rem}'
        '</style></head><body><h1>Revisión 3D de las máscaras</h1>'
        '<p>Abre una pila para girar y acercar la superficie. El color indica Z en micrómetros. '
        'Las máscaras y sus asociaciones están pendientes de revisión; un objeto puede ser un fragmento.</p>'
        '<ul>' + "\n".join(entradas) + '</ul></body></html>\n'
    )
    (salida / "indice-3d.html").write_text(pagina, encoding="utf-8")
