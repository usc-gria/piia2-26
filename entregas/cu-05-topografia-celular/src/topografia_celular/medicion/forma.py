"""Aproximación geométrica de extremos inciertos conservando los cortes aceptados."""

import argparse
from html import escape
from importlib import metadata
import json
from pathlib import Path

import numpy as np
from scipy import ndimage as ndi
from scipy.optimize import least_squares
import tifffile

from ..datos.archivos import guardar_json, huella, verificar
from ..microsam.sesiones import vista
from .superficies import dibujar as dibujar_superficie, extraer


def distancia(mascara: np.ndarray, espaciado) -> np.ndarray:
    """Distancia firmada en unidades físicas, incluyendo fondo fuera del marco."""
    acolchada = np.pad(mascara, 1, constant_values=False)
    campo = (ndi.distance_transform_edt(acolchada, sampling=espaciado)
             - ndi.distance_transform_edt(~acolchada, sampling=espaciado))
    return campo[1:-1, 1:-1]


def elipse(mascara: np.ndarray, espaciado) -> tuple[np.ndarray, np.ndarray]:
    """Plantilla elíptica con orientación y área aproximadas de la sección de unión."""
    coordenadas = np.argwhere(mascara).astype(float)
    centro = coordenadas.mean(axis=0)
    fisicas = (coordenadas - centro) * espaciado
    covarianza = fisicas.T @ fisicas / len(fisicas) + np.diag(espaciado**2 / 12)
    valores, vectores = np.linalg.eigh(covarianza)
    semiejes = 2 * np.sqrt(valores)
    area = float(mascara.sum() * np.prod(espaciado))
    semiejes *= np.sqrt(area / (np.pi * np.prod(semiejes)))
    rejilla = np.stack(np.indices(mascara.shape), axis=-1)
    locales = ((rejilla - centro) * espaciado) @ vectores
    plantilla = ((locales / semiejes)**2).sum(axis=-1) <= 1
    return plantilla, centro


def aproximar(mascara: np.ndarray, espaciado_zyx, fiables: tuple[int, int],
              limites: tuple[int, int]) -> tuple[np.ndarray, np.ndarray, dict]:
    """Cerrar los extremos con secciones que disminuyen sin alterar el tramo fiable.

    Es una hipótesis de forma. El tamaño sigue sqrt(1-t²), como las secciones
    de un elipsoide. Una intersección progresiva impide ensanchar la plantilla
    al alejarse del tramo aceptado; no se usa la señal para justificar el relleno.
    """
    mascara = np.asarray(mascara)
    espaciado = np.asarray(espaciado_zyx, dtype=float)
    a, b = fiables
    inicio, fin = limites
    if (mascara.ndim != 3 or not np.isin(mascara, (0, 1)).all()
            or espaciado.shape != (3,) or not np.isfinite(espaciado).all()
            or np.any(espaciado <= 0)
            or not 0 <= inicio < a < b < fin < mascara.shape[0]):
        raise ValueError("Se requiere un objeto binario 3D y límites exteriores al tramo fiable.")
    if not mascara[a:b+1].any(axis=(1, 2)).all():
        raise ValueError("Todas las capas del tramo fiable deben contener máscara.")

    original = mascara.astype(bool)
    recortada = np.zeros_like(original)
    recortada[a:b+1] = original[a:b+1]
    modelo = recortada.copy()
    centros = np.array([np.argwhere(capa).mean(axis=0) for capa in original[a:b+1]])
    zs = np.arange(a, b+1, dtype=float) * espaciado[0]
    zs -= zs.mean()
    pendientes = []
    for eje in range(2):
        posiciones = centros[:, eje] * espaciado[eje+1]
        inicial = np.polyfit(zs, posiciones, 1)
        ajuste = least_squares(lambda p: p[0]*zs+p[1]-posiciones, inicial,
                               loss="soft_l1", f_scale=espaciado[eje+1])
        pendientes.append(float(ajuste.x[0]))
    pendientes = np.array(pendientes)

    rejilla = np.indices(original.shape[1:], dtype=float)
    for ancla, extremo, sentido in ((a, inicio, -1), (b, fin, 1)):
        plantilla, centro = elipse(original[ancla], espaciado[1:])
        campo_original = distancia(original[ancla], espaciado[1:])
        campo_elipse = distancia(plantilla, espaciado[1:])
        anterior = original[ancla].copy()
        for z in range(ancla+sentido, extremo, sentido):
            t = abs(z-ancla) / abs(extremo-ancla)
            escala = np.sqrt(1-t*t)
            coordenadas = (rejilla-centro[:, None, None])/escala + centro[:, None, None]
            # Transición gradual de la sección real a una sección elíptica.
            peso = t*t*(3-2*t)
            campo = (1-peso)*campo_original + peso*campo_elipse
            candidata = ndi.map_coordinates(campo, coordenadas, order=1,
                                             mode="constant", cval=-1e6) > 0
            candidata &= anterior
            anterior = candidata
            desplazamiento = pendientes*(z-ancla)*espaciado[0]/espaciado[1:]
            modelo[z] = ndi.shift(candidata.astype(np.uint8), desplazamiento,
                                   order=0, mode="constant", cval=0) > 0

    voxel = float(np.prod(espaciado))
    informe = {
        "metodo": "extremos_con_perfil_semieliptico_y_secciones_anidadas",
        "estado": "aproximacion_geometrica_no_validada", "estado_revision": "pendiente",
        "tramo_fiable_indices_inclusivos": [a, b],
        "limites_cierre_indices_vacios": [inicio, fin],
        "tramo_fiable_sin_modificar": bool(np.array_equal(modelo[a:b+1], original[a:b+1])),
        "pendiente_centro_yx_um_por_um_z": pendientes.tolist(),
        "volumen_mascara_sam_um3": float(original.sum()*voxel),
        "volumen_aproximacion_um3": float(modelo.sum()*voxel),
        "volumen_tramo_conservado_um3": float(recortada.sum()*voxel),
        "volumen_extremos_modelados_um3": float((modelo.sum()-recortada.sum())*voxel),
        "voxeles_anadidos_respecto_sam": int((modelo & ~original).sum()),
        "voxeles_retirados_respecto_sam": int((original & ~modelo).sum()),
        "limitacion": "Los extremos son una hipótesis de forma, no señal recuperada. "
                      "El recorte mide solo el tramo conservado; no el volumen total del núcleo. "
                      "Los límites provienen de indicaciones de parada, no de una frontera anatómica confirmada.",
        "perfiles": [],
    }
    for z in range(len(original)):
        region = "conservada" if a <= z <= b else ("modelada" if inicio < z < fin else "fuera_limites")
        fila = {"indice_z": z, "region": region}
        for nombre, volumen in (("sam", original), ("aproximacion", modelo), ("recorte", recortada)):
            puntos = np.argwhere(volumen[z])
            fila[f"area_{nombre}_um2"] = float(len(puntos)*np.prod(espaciado[1:]))
            extension = ((puntos.max(0)-puntos.min(0)+1)*espaciado[1:] if len(puntos) else (0, 0))
            fila[f"extension_yx_{nombre}_um"] = list(map(float, extension))
        informe["perfiles"].append(fila)
    return modelo.astype(np.uint32), recortada.astype(np.uint32), informe


def contradicciones(mascara: np.ndarray, puntos: dict) -> list[dict]:
    """Señalar indicaciones que la hipótesis geométrica deja de respetar."""
    conflictos = []
    for coordenadas, etiqueta in zip(puntos.get("coordenadas", []), puntos.get("etiquetas", [])):
        posicion = np.rint(coordenadas).astype(int)
        if np.any(posicion < 0) or np.any(posicion >= mascara.shape):
            raise ValueError("Hay una indicación fuera del volumen.")
        dentro = bool(mascara[tuple(posicion)])
        if dentro != (etiqueta == "positive"):
            conflictos.append({"coordenadas_zyx": coordenadas, "etiqueta": etiqueta})
    return conflictos


def dibujar(imagen, original, modelo, informe: dict, salida: Path) -> None:
    """Comparar perfiles físicos y contornos sin ocultar los extremos propuestos."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    perfiles = informe["perfiles"]
    fig, ejes = plt.subplots(1, 3, figsize=(13, 4), layout="constrained")
    for nombre, color, texto in (("sam", "#c46c18", "SAM original"),
                                  ("aproximacion", "#007d99", "Extremos modelados")):
        zs = [p["indice_z"] for p in perfiles]
        ejes[0].plot(zs, [p[f"area_{nombre}_um2"] for p in perfiles], color=color, label=texto)
        for eje in (0, 1):
            ejes[eje+1].plot(zs, [p[f"extension_yx_{nombre}_um"][eje] for p in perfiles], color=color)
    a, b = informe["tramo_fiable_indices_inclusivos"]
    for eje, titulo in zip(ejes, ("Área por capa (µm²)", "Extensión Y (µm)", "Extensión X (µm)")):
        eje.axvspan(a, b, color="gray", alpha=.12)
        eje.set(title=titulo, xlabel="Índice de corte Z")
        eje.grid(alpha=.2)
    ejes[0].legend()
    fig.suptitle("La franja gris se conserva exactamente; los extremos son una hipótesis")
    fig.savefig(salida / "perfiles.png", dpi=150)
    plt.close(fig)

    elegidos = sorted(set([max(0, a-6), a-1, (a+b)//2, b+2, min(len(imagen)-1, b+7),
                           min(len(imagen)-1, b+12), min(len(imagen)-1, b+15)]))
    fig, ejes = plt.subplots(1, len(elegidos), figsize=(12, 6), layout="constrained")
    for eje, z in zip(np.atleast_1d(ejes), elegidos):
        eje.imshow(imagen[z], cmap="gray", vmin=0, vmax=255)
        for mascara, color in ((original, "#ff9200"), (modelo, "#00c3df")):
            if mascara[z].any():
                eje.contour(mascara[z], levels=[.5], colors=[color], linewidths=.8)
        eje.set_title(f"Z={z}")
        eje.axis("off")
    fig.suptitle("Naranja: SAM · Cian: aproximación geométrica · misma señal de fondo")
    fig.savefig(salida / "contornos.png", dpi=150)
    plt.close(fig)


def ejecutar(argumentos: list[str] | None = None) -> int:
    interfaz = argparse.ArgumentParser(description=__doc__)
    interfaz.add_argument("--propuesta", required=True, type=Path)
    interfaz.add_argument("--fiables", required=True, nargs=2, type=int, metavar=("Z_INICIO", "Z_FIN"))
    interfaz.add_argument("--limites", nargs=2, type=int, help="Cortes vacíos de cierre; por defecto, paradas del usuario.")
    opciones = interfaz.parse_args(argumentos)
    propuesta = opciones.propuesta.resolve()
    raiz = propuesta.parent
    sesion = json.loads((propuesta / "sesion.json").read_text())
    verificar(propuesta, sesion["archivos"])
    informe_pila = json.loads((raiz / "version-2.json").read_text())
    if sesion["sha256_version_2"] != huella(raiz / "version-2.json"):
        raise ValueError("La propuesta no corresponde a las entradas de esta pila.")
    verificar(raiz, informe_pila["archivos"])
    z_originales = informe_pila["z_originales"]
    fiables = tuple(z_originales.index(z) for z in opciones.fiables)
    limites = opciones.limites
    if limites is None:
        puntos = sesion["puntos"]
        grupos = {}
        for coordenadas, etiqueta in zip(puntos["coordenadas"], puntos["etiquetas"]):
            grupos.setdefault(int(round(coordenadas[0])), []).append(etiqueta)
        paradas = [z for z, etiquetas in grupos.items() if set(etiquetas) == {"negative"}]
        inferiores = [z for z in paradas if z < fiables[0]]
        superiores = [z for z in paradas if z > fiables[1]]
        if not inferiores or not superiores:
            raise ValueError("Faltan paradas a ambos lados; indica los cortes de cierre con --limites.")
        limites = (max(inferiores), min(superiores))
    else:
        limites = tuple(z_originales.index(z) for z in limites)

    original = tifffile.imread(propuesta / "mascara.tif")
    modelo, recorte, informe = aproximar(original, informe_pila["espaciado_um_zyx"], fiables, limites)
    exclusion = tifffile.imread(raiz / "exclusion.tif").astype(bool)
    if modelo[:, exclusion].any():
        raise ValueError("La aproximación entra en la exclusión; revisar antes de exportar.")
    informe.update(propuesta_origen=str(propuesta), sha256_mascara_sam=huella(propuesta / "mascara.tif"),
                   z_originales=z_originales, espaciado_um_zyx=informe_pila["espaciado_um_zyx"],
                   origen_um_zyx=informe_pila["origen_um_zyx"],
                   contradicciones_indicaciones=contradicciones(modelo, sesion["puntos"]),
                   versiones={p: metadata.version(p) for p in ("numpy", "scipy", "scikit-image", "plotly")},
                   sha256_codigo=huella(Path(__file__)))
    numero = 1
    while (raiz / f"ajuste-geometrico-{numero:03d}").exists():
        numero += 1
    salida = raiz / f"ajuste-geometrico-{numero:03d}"
    salida.mkdir()
    for nombre, mascara, texto in (("aproximacion", modelo, "extremos modelados; centro conservado"),
                                   ("recorte", recorte, "solo tramo conservado; núcleo truncado")):
        tifffile.imwrite(salida / f"{nombre}.tif", mascara, photometric="minisblack", metadata={"axes": "ZYX"})
        vista(mascara, informe_pila, salida / f"{nombre}-3d.html", texto)
    dibujar(tifffile.imread(raiz / "dapi.tif"), original, modelo, informe, salida)
    dibujar_superficie(extraer(modelo, informe_pila["espaciado_um_zyx"], informe_pila["origen_um_zyx"]),
                       "Aproximación geométrica", salida / "aproximacion-3d.png",
                       aviso=f"Z={opciones.fiables[0]}–{opciones.fiables[1]} conservado; "
                             "extremos modelados. Pendiente de revisión.")
    pagina = (
        '<!doctype html><html lang="es"><meta charset="utf-8"><title>Ajuste geométrico</title>'
        '<style>body{font-family:system-ui;max-width:1100px;margin:2rem auto;padding:1rem}img{max-width:100%}</style>'
        '<h1>Aproximación de los extremos · pendiente de revisión</h1>'
        f'<p>Referencia: {escape(propuesta.name)}. Z={opciones.fiables[0]}–{opciones.fiables[1]} sin modificar.</p>'
        '<p>El cierre es una hipótesis geométrica, no señal recuperada. El recorte conserva solo un tramo; '
        'sus tapas planas en el 3D no representan el extremo real del núcleo.</p>'
        '<ul><li><a href="aproximacion-3d.html">Girar aproximación con extremos modelados</a></li>'
        '<li><a href="recorte-3d.html">Girar solo el tramo conservado</a></li>'
        f'<li><a href="../{propuesta.name}/superficie-3d.html">Girar SAM original</a></li></ul>'
        f'<p>Volumen SAM: {informe["volumen_mascara_sam_um3"]:.2f} µm³ · '
        f'Aproximación: {informe["volumen_aproximacion_um3"]:.2f} µm³ · '
        f'Tramo conservado: {informe["volumen_tramo_conservado_um3"]:.2f} µm³.</p>'
        f'<p>Indicaciones que contradice el modelo: {len(informe["contradicciones_indicaciones"])}. '
        'Revisar informe.json antes de aceptar la hipótesis.</p>'
        '<img src="aproximacion-3d.png" alt="Aproximación geométrica en dos ángulos">'
        '<img src="perfiles.png" alt="Perfiles de área y extensión por corte">'
        '<img src="contornos.png" alt="Comparación de contornos sobre la señal"></html>'
    )
    (salida / "indice-3d.html").write_text(pagina, encoding="utf-8")
    informe["archivos"] = {p.name: huella(p) for p in salida.iterdir() if p.is_file()}
    guardar_json(salida / "informe.json", informe)
    print(f"Ajuste geométrico conservado en {salida}")
    return 0


def principal() -> None:
    try:
        raise SystemExit(ejecutar())
    except (ValueError, RuntimeError) as error:
        raise SystemExit(str(error)) from error


if __name__ == "__main__":
    principal()
