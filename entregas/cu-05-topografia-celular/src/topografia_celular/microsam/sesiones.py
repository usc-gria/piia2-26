"""Persistencia, revisión y recuperación de las máscaras y sus indicaciones."""

import csv
from html import escape
import json
from pathlib import Path

import numpy as np
import tifffile

from ..configuracion import SALIDAS, TEMPORALES, segmentacion_conservada
from ..datos.archivos import guardar_json, huella, verificar
from ..medicion.geometria import geometria
from ..medicion.suavizado import comparar
from ..medicion.superficies import extraer, figura_interactiva
from .caja import limite_primer_contorno


ETIQUETAS_REVISION = {
    "pendiente": "Pendiente",
    "admitida": "Revisada",
    "revisada": "Revisada con incidencias",
    "excluida": "Excluida",
}


class ErrorAdmision(ValueError):
    """La máscara revisada tiene una incidencia que impide admitirla al análisis."""


def importar_corte(ruta: Path, destino: Path, informe: dict) -> tuple[np.ndarray, dict]:
    """Copiar a memoria una propuesta 2D y elevar sus indicaciones a Z/Y/X."""
    registro = json.loads(ruta.with_suffix(".json").read_text())
    verificar(ruta.parent, {ruta.name: registro["sha256_propuesta"]})
    indice = informe["z_originales"].index(registro["z_original"])
    entrada = segmentacion_conservada(SALIDAS, Path(informe["entrada"]))
    origen = json.loads((entrada / "procedencia.json").read_text())
    plano = origen["planos"][indice]
    if (registro["pila"] != informe["pila"] or registro["paso_xy"] != informe["paso_xy"]
            or registro["sha256_imagen"] != plano["sha256_entrada"]
            or not np.allclose(registro["espaciado_um_yx"], informe["espaciado_um_zyx"][1:])):
        raise ValueError("La propuesta 2D no corresponde a esta pila o resolución.")
    mascara = tifffile.imread(ruta)
    if (mascara.shape != tuple(informe["forma_zyx"][1:])
            or not np.isin(mascara, (0, 1)).all() or not mascara.any()
            or np.any(mascara[tifffile.imread(destino / "exclusion.tif").astype(bool)])):
        raise ValueError("La máscara 2D tiene formato o exclusión incompatible.")
    volumen = np.zeros(informe["forma_zyx"], dtype=np.uint32)
    volumen[indice] = mascara
    puntos = registro["puntos"]
    sesion = {
        "puntos": {"coordenadas": [[indice, *p] for p in puntos["coordenadas"]],
                   "etiquetas": puntos["etiquetas"]},
        "cajas": [{"tipo": c["tipo"], "vertices": [[indice, *p] for p in c["vertices"]]}
                  for c in registro["cajas"]],
        "indice_z": indice,
        "propuesta_2d": {"ruta": str(ruta.resolve()), "sha256": huella(ruta)},
    }
    return volumen, sesion


def carpeta_nucleo(destino: Path, nucleo: int | None) -> Path:
    """Separar identidades de núcleo de las revisiones sucesivas de su máscara."""
    if nucleo is None:
        return destino
    if isinstance(nucleo, bool) or not isinstance(nucleo, int) or nucleo < 1:
        raise ValueError("El identificador del núcleo debe ser un entero positivo.")
    return destino / "nucleos" / f"nucleo-{nucleo:03d}"


def siguiente_nucleo(destino: Path, actual: int) -> int:
    """Buscar el siguiente identificador libre sin sobrescribir otro núcleo."""
    numero = actual + 1
    while carpeta_nucleo(destino, numero).exists():
        numero += 1
    return numero


def resumir_nucleos(destino: Path) -> None:
    """Exportar solo la última revisión completa de cada núcleo, sin duplicar ejemplos."""
    filas = []
    firma = huella(destino / "version-2.json")
    for carpeta in sorted((destino / "nucleos").glob("nucleo-*")):
        guardados = sorted(carpeta.glob("propuesta-*/sesion.json"))
        if not guardados:
            continue
        sesion = json.loads(guardados[-1].read_text())
        if sesion["sha256_version_2"] != firma:
            raise ValueError("Hay un núcleo guardado con otra procedencia.")
        ruta = guardados[-1].parent / "medidas.json"
        verificar(ruta.parent, sesion["archivos"])
        filas.append(json.loads(ruta.read_text()))
    elementos = "".join(
        f'<li>Núcleo {f["id_objeto"]:03d} · {escape(ETIQUETAS_REVISION[f["revision"]])} · '
        f'<a href="{f["propuesta"]}/indice-3d.html">Vista 3D</a></li>' for f in filas)
    (destino / "indice-3d.html").write_text(
        '<!doctype html><html lang="es"><meta charset="utf-8"><title>Núcleos seleccionados</title>'
        '<h1>Núcleos seleccionados</h1><p>Una entrada por núcleo; se muestra su última revisión.</p>'
        + ('<ul>' + elementos + '</ul><p><a href="medidas-nucleos.csv">Todas las medidas</a> · '
           '<a href="medidas-admitidas.csv">Medidas admitidas</a></p>' if filas else
           '<p>Todavía no hay núcleos guardados. Abre el anotador para seleccionar y segmentar.</p>')
        + '</html>', encoding="utf-8")
    if not filas:
        return
    for nombre, contenido in (("medidas-nucleos.csv", filas),
                              ("medidas-admitidas.csv", [f for f in filas if f["admitido_analisis"]])):
        # Sustituir la tabla solo después de escribirla entera; las propuestas son inmutables.
        temporal = destino / (nombre + ".tmp")
        with temporal.open("w", encoding="utf-8", newline="") as archivo:
            tabla = csv.DictWriter(archivo, fieldnames=list(filas[0]))
            tabla.writeheader()
            tabla.writerows(contenido)
        temporal.replace(destino / nombre)


def recuperar(destino: Path, nucleo: int | None = None) -> tuple[np.ndarray | None, dict]:
    """Retomar el último guardado completo; nunca borrar uno anterior al continuar."""
    candidatos = sorted(carpeta_nucleo(destino, nucleo).glob("propuesta-*/sesion.json"))
    if not candidatos:
        return None, {}
    return leer_guardado(destino, candidatos[-1])


def leer_guardado(destino: Path, ruta: Path) -> tuple[np.ndarray, dict]:
    """Leer una revisión concreta y verificar sus archivos y procedencia."""
    sesion = json.loads(ruta.read_text())
    if sesion["sha256_version_2"] != huella(destino / "version-2.json"):
        raise ValueError("El guardado no corresponde a las entradas de esta versión 2.")
    verificar(ruta.parent, sesion["archivos"])
    return tifffile.imread(ruta.parent / "mascara.tif"), sesion


def vista(mascara: np.ndarray, informe: dict, destino: Path, nombre: str,
          estado_revision: str = "pendiente") -> None:
    """Exportar una vista autónoma con escala física, sin modificar la malla."""
    superficies = extraer(mascara, informe["espaciado_um_zyx"], informe["origen_um_zyx"])
    figura = figura_interactiva(superficies, f"V2 · {informe['pila']} · {nombre}")
    pagina = figura.to_html(full_html=True, include_plotlyjs=True,
                           config={"scrollZoom": True, "displaylogo": False})
    aviso = (f"<p>Versión 2 · {escape(nombre)}. Revisión: {escape(ETIQUETAS_REVISION[estado_revision])}. "
             "Ejes en micrómetros; arrastra para girar. Los bordes del volumen pueden truncar el núcleo.</p>")
    pagina = pagina.replace("<html>", '<html lang="es">', 1)
    pagina = pagina.replace("<body>", '<body style="font-family: sans-serif">' + aviso, 1)
    destino.write_text(pagina, encoding="utf-8")


def guardar(destino: Path, mascara: np.ndarray, sesion: dict, sigma_um: float | None = None,
            nucleo: int | None = None) -> Path:
    """Guardar máscara, indicaciones y vista 3D; el suavizado se exporta por separado."""
    informe = json.loads((destino / "version-2.json").read_text())
    raiz_guardado = carpeta_nucleo(destino, nucleo)
    if informe.get("seleccion_nucleos") and nucleo is None:
        raise ValueError("Indica el núcleo que se está guardando.")
    revision = sesion.get("estado_revision", "pendiente")
    if revision not in ETIQUETAS_REVISION:
        raise ValueError("Revisión esperada: pendiente, admitida, revisada o excluida.")
    etiqueta_revision = escape(ETIQUETAS_REVISION[revision])
    verificar(destino, informe["archivos"])
    mascara = np.asarray(mascara)
    if (mascara.shape != tuple(informe["forma_zyx"])
            or any(np.any((p != 0) & (p != 1)) for p in mascara) or not mascara.any()):
        raise ValueError("Segmenta un núcleo en current_object antes de guardar.")
    limite = None
    if nucleo is not None:
        cajas = ((caja["tipo"], caja["vertices"]) for caja in sesion.get("cajas", []))
        limite = limite_primer_contorno(cajas, mascara.shape[1:])
    if limite is not None:
        if limite.rebasa(mascara):
            mascara = mascara.copy()
            limite.recortar(mascara)
        if not mascara.any():
            raise ValueError("La máscara queda vacía dentro del primer contorno.")
        sesion = {**sesion, "tipo_limite_xy": limite.tipo,
                  "limite_yx_px": [[eje.start, eje.stop] for eje in limite.region]}
    exclusion = tifffile.imread(destino / "exclusion.tif").astype(bool)
    if mascara[:, exclusion].any():
        raise ValueError("La máscara entra en la anotación excluida; corrige el contorno.")

    medidas = None
    if nucleo is not None:
        coordenadas = np.argwhere(mascara)
        bordes = bool(np.any(coordenadas.min(0) == 0)
                      or np.any(coordenadas.max(0) == np.array(mascara.shape) - 1))
        planos = np.unique(coordenadas[:, 0])
        incidencias = []
        if bordes:
            incidencias.append("borde_volumen")
        if len(planos) == 1:
            incidencias.append("un_solo_plano")
        if len(planos) != planos[-1] - planos[0] + 1:
            incidencias.append("hueco_z")
        if revision == "admitida" and incidencias:
            raise ErrorAdmision("No se puede admitir un núcleo con " + ", ".join(incidencias) + ".")
        if revision == "admitida":
            for otra in (destino / "nucleos").glob("nucleo-*"):
                if otra == raiz_guardado:
                    continue
                guardados = sorted(otra.glob("propuesta-*/sesion.json"))
                if guardados and json.loads(guardados[-1].read_text()).get("estado_revision") == "admitida":
                    registro = json.loads(guardados[-1].read_text())
                    verificar(guardados[-1].parent, registro["archivos"])
                    anterior = tifffile.imread(guardados[-1].parent / "mascara.tif")
                    if np.any(mascara.astype(bool) & anterior.astype(bool)):
                        raise ErrorAdmision(f"El núcleo se solapa con {otra.name}, ya admitido.")
        medidas = {"pila": informe["pila"], "id_objeto": nucleo,
                   **geometria(coordenadas, np.asarray(informe["espaciado_um_zyx"]),
                               np.asarray(informe["origen_um_zyx"])),
                   "n_planos": len(planos), "z_inicial": int(planos[0]), "z_final": int(planos[-1]),
                   "incidencias": "|".join(incidencias), "revision": revision,
                   "admitido_analisis": revision == "admitida", "nota": sesion.get("nota", "")}

    if sigma_um is not None and (not np.isfinite(sigma_um) or sigma_um <= 0):
        raise ValueError("Sigma debe ser positivo y finito.")
    numero = 1
    while (raiz_guardado / f"propuesta-{numero:03d}").exists():
        numero += 1
    carpeta = raiz_guardado / f"propuesta-{numero:03d}"
    carpeta.mkdir(parents=True)
    tifffile.imwrite(carpeta / "mascara.tif", mascara.astype(np.uint8 if nucleo else np.uint32),
                     compression="deflate" if nucleo else None,
                     photometric="minisblack", metadata={"axes": "ZYX"})
    (carpeta / "indice-3d.html").write_text(
        '<!doctype html><html lang="es"><meta charset="utf-8"><title>Máscara V2</title>'
        f'<h1>Versión 2 · {etiqueta_revision}</h1>'
        '<p>Máscara e indicaciones guardadas. La exportación 3D está pendiente.</p></html>',
        encoding="utf-8",
    )
    if medidas is not None:
        medidas.update(propuesta=str(carpeta.relative_to(destino)),
                       sha256_mascara=huella(carpeta / "mascara.tif"))
        guardar_json(carpeta / "medidas.json", medidas)
    guardado = {
        **sesion, "version": 2, "estado_revision": revision, "incorporado_a_v1": False,
        "id_nucleo": nucleo,
        "sha256_version_2": huella(destino / "version-2.json"),
        "espaciado_um_zyx": informe["espaciado_um_zyx"], "origen_um_zyx": informe["origen_um_zyx"],
        "coordenadas_indicaciones": "ZYX en píxeles de trabajo; Z es índice dentro del volumen",
        "planos_con_mascara": np.flatnonzero(mascara.any(axis=(1, 2))).tolist(),
        "volumen_observado_um3": float(mascara.sum() * np.prod(informe["espaciado_um_zyx"])),
        "suavizado": None, "suavizado_solicitado_um": sigma_um,
        "estado_exportacion": "pendiente",
        "archivos": {p.name: huella(p) for p in carpeta.iterdir() if p.is_file()},
    }
    # La máscara y los puntos deben poder retomarse aunque fallen las vistas
    # o se cierre el proceso durante el suavizado opcional.
    guardar_json(carpeta / "sesion.json", guardado)
    if nucleo is not None:
        resumir_nucleos(destino)
    try:
        vista(mascara, informe, carpeta / "superficie-3d.html", "sin suavizar", revision)
        enlaces = '<li><a href="superficie-3d.html">Máscara sin suavizar</a></li>'
        if sigma_um is not None:
            suavizada, comparacion = comparar(mascara, informe["espaciado_um_zyx"], sigma_um)
            if suavizada[:, exclusion].any():
                raise ValueError("El suavizado entra en la exclusión; reduce sigma o conserva la original.")
            if limite is not None and limite.rebasa(suavizada):
                raise ValueError("El suavizado rebasa el contorno; reduce sigma o conserva la original.")
            tifffile.imwrite(carpeta / "mascara-suavizada.tif", suavizada,
                             compression="deflate" if nucleo else None,
                             photometric="minisblack", metadata={"axes": "ZYX"})
            vista(suavizada, informe, carpeta / "superficie-suavizada.html", "suavizado experimental", "pendiente")
            guardar_json(carpeta / "comparacion-suavizado.json", comparacion)
            guardado["suavizado"] = comparacion
            enlaces += '<li><a href="superficie-suavizada.html">Comparación suavizada</a></li>'
            enlaces += f'<li>Cambio de volumen: {comparacion["cambio_volumen_porcentaje"]:+.2f} %</li>'
        (carpeta / "indice-3d.html").write_text(
            '<!doctype html><html lang="es"><meta charset="utf-8"><title>Máscara V2</title>'
            f'<h1>Versión 2 · {etiqueta_revision}</h1><ul>' + enlaces + '</ul></html>',
            encoding="utf-8")
        guardado["estado_exportacion"] = "completada"
    except Exception as error:
        # El fallo de un derivado no invalida el núcleo ya conservado.
        guardado["estado_exportacion"] = "error"
        guardado["error_exportacion"] = f"{type(error).__name__}: {error}"
        print(f"Núcleo guardado en {carpeta}; exportación pendiente: {error}", flush=True)
    guardado["archivos"] = {p.name: huella(p) for p in carpeta.iterdir()
                           if p.is_file() and p.name != "sesion.json" and p.suffix != ".tmp"}
    guardar_json(carpeta / "sesion.json", guardado)
    return carpeta


def iniciar(destino: Path, informe: dict, z: int, propuesta_2d: Path | None = None,
            nueva: bool = False, nucleo: int | None = None) -> tuple[np.ndarray | None, dict]:
    """Elegir entre sesión vacía, reanudación o importación de un corte guardado."""
    if nueva:
        if propuesta_2d is not None:
            raise ValueError("Una sesión nueva no puede importar una propuesta 2D.")
        return None, {}
    mascara, sesion = recuperar(destino, nucleo)
    if informe.get("origen_entrada") == "tiff_directo":
        if propuesta_2d is not None:
            raise ValueError("La importación 2D de V1 no corresponde a una pila TIFF directa.")
        return mascara, sesion
    if mascara is not None and propuesta_2d is not None:
        raise ValueError("Ya hay una sesión 3D; para importar otro corte usa otra --salida.")
    if mascara is None and propuesta_2d is not None:
        return importar_corte(propuesta_2d, destino, informe)
    if mascara is None:
        # Solo se reutilizan guardados explícitos del usuario, nunca pruebas técnicas.
        carpeta_2d = TEMPORALES / "experimentos" / "micro-sam" / destino.name / f"z{z:03d}"
        candidatas = sorted(carpeta_2d.glob("propuesta-*.tif"))
        if candidatas:
            registro = json.loads(candidatas[-1].with_suffix(".json").read_text())
            if registro["paso_xy"] == informe["paso_xy"]:
                return importar_corte(candidatas[-1], destino, informe)
    return mascara, sesion
