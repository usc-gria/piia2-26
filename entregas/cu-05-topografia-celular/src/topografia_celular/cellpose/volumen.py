"""Lectura unificada de pilas y preparación del volumen para Cellpose-SAM en 3D.

Las exportaciones del lote G10 son RGB con anotaciones y se leen con
`datos.entrada`; las del lote nuevo son monocromas (o solo overlay) y se leen
con `microsam.entrada.describir`. Ambas acaban en el mismo volumen Z/Y/X con
su calibración, exclusión y procedencia.
"""

from dataclasses import asdict, dataclass, field
from pathlib import Path
import argparse
import json
import math
import sys
import time

import numpy as np
import tifffile

from ..configuracion import DATOS, SALIDAS, Configuracion
from ..datos.archivos import guardar_json, huella, verificar
from ..datos.entrada import leer_metadatos, leer_plano_dapi, listar_planos, validar_cabeceras
from ..datos.preprocesado import mascara_exclusion, proponer_exclusion
from ..microsam.entrada import describir, nombre_pila

PERCENTILES = (1.0, 99.8)

# Serie y condición de cada carpeta; la salida reproduce la organización de output/datos.
SERIES = {
    "control raw": ("7-um", "controles"), "control 2 raw": ("7-um", "controles"),
    "control 3 raw": ("7-um", "controles"), "8 um surcos raw": ("7-um", "surcos"),
    "8 um surcos raw 2": ("7-um", "surcos"),
    "control 1": ("10-um", "controles"), "control 2": ("10-um", "controles"),
    "control 3": ("10-um", "controles"), "canales g10": ("10-um", "surcos"),
    "canales g10 2": ("10-um", "surcos"), "canales g10 3": ("10-um", "surcos"),
    "control 30 um HDF": ("30-um", "controles"), "control 30 um HDF 2": ("30-um", "controles"),
    "30 um HDF": ("30-um", "surcos"), "30 um HDF 2": ("30-um", "surcos"),
}


# Pilas que se segmentan pero no se usan para medir, con el motivo que se registra en cada objeto.
PILAS_NO_APTAS = {
    "30 um HDF 2": ("El canal DAPI está dominado por una lámina continua que sigue los surcos "
                    "(probable autofluorescencia del scaffold); las propuestas no son núcleos."),
}


@dataclass
class PilaLeida:
    """Señal nativa de una pila, sin normalizar ni reducir."""
    carpeta: Path
    volumen: np.ndarray                 # uint8 Z/Y/X
    exclusion: np.ndarray               # bool Y/X, True = píxel sin señal utilizable
    espaciado_um_zyx: tuple[float, float, float]
    formato: str                        # "rgb_anotado", "ch00" o "azul-overlay"
    archivos: list[Path] = field(default_factory=list)
    roi_excluida: tuple[int, int, int, int] | None = None


@dataclass
class VolumenPreparado:
    """Entrada lista para el modelo: float32 en [0, 1] y calibración de trabajo."""
    senal: np.ndarray
    exclusion: np.ndarray
    espaciado_um_zyx: tuple[float, float, float]
    procedencia: dict


def destino_por_defecto(carpeta: Path, salidas: Path) -> Path:
    """Ruta `output/datos/<serie>/<grupo>/<pila>` usada por las campañas anteriores."""
    serie, grupo = SERIES.get(carpeta.name, ("sin-serie", "sin-grupo"))
    nombre = nombre_pila(carpeta).lower().replace(" ", "-")
    return salidas / "datos" / serie / grupo / nombre


def resolucion_trabajo(paso_xy_um: float) -> float:
    """Resolución XY de trabajo acordada en el ADR según el objetivo de la serie."""
    if paso_xy_um < 0.09:      # 63x con zoom 2: G10 y controles 1-3
        return 0.126
    if paso_xy_um < 0.2:       # 63x con zoom 1: serie RAW
        return 0.25
    return paso_xy_um          # 20x: serie HDF a resolución nativa


def _formato(carpeta: Path) -> str:
    ch00 = sorted(carpeta.glob("*_ch00*.tif"))
    if not ch00:
        if any(carpeta.glob("*_overlay.tif")):
            return "azul-overlay"
        raise ValueError(f"{carpeta.name}: no hay planos ch00 ni overlays.")
    with tifffile.TiffFile(ch00[0]) as tif:
        return "rgb_anotado" if tif.pages[0].ndim == 3 else "ch00"


def leer_pila(carpeta: Path) -> PilaLeida:
    """Leer cualquier carpeta de `data/` sin modificar los originales."""
    carpeta = Path(carpeta)
    formato = _formato(carpeta)
    if formato == "rgb_anotado":
        metadatos = leer_metadatos(carpeta)
        nz, ny, nx = metadatos["shape_zyx"]
        planos = listar_planos(carpeta, metadatos["channel"], nz)
        validar_cabeceras(planos, (ny, nx))
        roi = proponer_exclusion(planos, (ny, nx))
        exclusion = mascara_exclusion((ny, nx), roi, 1)
        volumen = np.empty((nz, ny, nx), dtype=np.uint8)
        for z, ruta in planos:
            volumen[z], _ = leer_plano_dapi(ruta)
        esp = metadatos["spacing_um"]
        espaciado = (esp["Z"], esp["Y"], esp["X"])
        archivos = [metadatos["numeric_xml"], metadatos["properties_xml"], *(p for _, p in planos)]
    else:
        descripcion, planos = describir(carpeta, formato)
        ny, nx = descripcion["forma_zyx"][1:]
        roi = proponer_exclusion(planos, (ny, nx)) if formato == "azul-overlay" else None
        exclusion = mascara_exclusion((ny, nx), roi, 1)
        volumen = np.empty(descripcion["forma_zyx"], dtype=np.uint8)
        for z, ruta in planos:
            imagen = tifffile.imread(ruta)
            volumen[z] = imagen[..., 2] if formato == "azul-overlay" else imagen
        espaciado = tuple(float(v) for v in descripcion["espaciado_um_zyx"])
        archivos = [*descripcion["xmls"], *(p for _, p in planos)]
    volumen[:, exclusion] = 0
    if not volumen.any():
        raise ValueError(f"{carpeta.name}: la señal está vacía tras la exclusión.")
    return PilaLeida(carpeta, volumen, exclusion, espaciado, formato, archivos,
                     tuple(int(v) for v in roi) if roi is not None else None)


def reducir_xy(volumen: np.ndarray, exclusion: np.ndarray, factor: int) -> tuple[np.ndarray, np.ndarray]:
    """Media por bloques factor × factor; un bloque con algún píxel excluido queda excluido.

    Se recortan los últimos píxeles que no completan un bloque para no inventar señal.
    """
    if factor < 1:
        raise ValueError("El factor de reducción debe ser >= 1.")
    nz, ny, nx = volumen.shape
    my, mx = ny // factor, nx // factor
    if my == 0 or mx == 0:
        raise ValueError("La reducción deja la imagen vacía.")
    excl = exclusion[:my * factor, :mx * factor].reshape(my, factor, mx, factor).any(axis=(1, 3))
    salida = np.empty((nz, my, mx), dtype=np.float32)
    for z in range(nz):   # plano a plano para no duplicar en memoria las pilas grandes
        plano = volumen[z, :my * factor, :mx * factor].astype(np.float32)
        salida[z] = plano.reshape(my, factor, mx, factor).mean(axis=(1, 3))
    salida[:, excl] = 0
    return salida, excl


def preparar_volumen(pila: PilaLeida, resolucion_xy_um: float | None = None,
                     percentiles: tuple[float, float] = PERCENTILES) -> VolumenPreparado:
    """Reducir XY a la resolución de trabajo y normalizar con un contraste común a toda la pila."""
    dz, dy, dx = pila.espaciado_um_zyx
    if not math.isclose(dy, dx, rel_tol=1e-3):
        raise ValueError(f"Píxeles no cuadrados ({dy} × {dx} µm); no contemplado.")
    objetivo = resolucion_trabajo(dx) if resolucion_xy_um is None else resolucion_xy_um
    factor = max(1, round(objetivo / dx))
    senal, exclusion = reducir_xy(pila.volumen, pila.exclusion, factor)
    validos = senal[:, ~exclusion]
    inferior, superior = (float(v) for v in np.percentile(validos, percentiles))
    if not superior > inferior:
        raise ValueError(f"{pila.carpeta.name}: rango de intensidad nulo; revisa canal y exclusión.")
    np.subtract(senal, inferior, out=senal)
    np.divide(senal, superior - inferior, out=senal)
    np.clip(senal, 0, 1, out=senal)
    senal[:, exclusion] = 0
    espaciado = (dz, dy * factor, dx * factor)
    procedencia = {
        "pila": nombre_pila(pila.carpeta), "carpeta": pila.carpeta.name, "formato": pila.formato,
        "forma_nativa_zyx": list(pila.volumen.shape), "espaciado_nativo_um_zyx": list(pila.espaciado_um_zyx),
        "factor_xy": factor, "forma_trabajo_zyx": list(senal.shape), "espaciado_trabajo_um_zyx": list(espaciado),
        "recorte_borde_px_yx": [pila.volumen.shape[1] - senal.shape[1] * factor,
                                pila.volumen.shape[2] - senal.shape[2] * factor],
        "contraste": {"percentiles": list(percentiles), "limites_uint8": [inferior, superior],
                      "ambito": "vóxeles válidos de toda la pila tras reducir"},
        "roi_excluida_px_nativos_y0y1x0x1": pila.roi_excluida,
    }
    return VolumenPreparado(senal, exclusion, espaciado, procedencia)


def huellas_originales(pila: PilaLeida) -> dict:
    return {str(p.relative_to(pila.carpeta)): huella(p) for p in pila.archivos}


def recortar(pila: PilaLeida, recorte: tuple[slice, slice, slice] | None) -> PilaLeida:
    """Trabajar sobre una región nativa Z/Y/X; se usa en ensayos y calibraciones."""
    if recorte is None:
        return pila
    volumen = pila.volumen[recorte]
    if volumen.size == 0:
        raise ValueError("El recorte no contiene vóxeles.")
    return PilaLeida(pila.carpeta, np.ascontiguousarray(volumen), pila.exclusion[recorte[1:]],
                     pila.espaciado_um_zyx, pila.formato, pila.archivos, pila.roi_excluida)


def leer_recorte(texto: str | None) -> tuple[slice, slice, slice] | None:
    """Convertir `z0:z1,y0:y1,x0:x1` (píxeles nativos) en cortes de NumPy."""
    if not texto:
        return None
    partes = texto.split(",")
    if len(partes) != 3:
        raise ValueError("El recorte se indica como z0:z1,y0:y1,x0:x1.")
    cortes = []
    for parte in partes:
        inicio, fin = (int(v) if v else None for v in parte.split(":"))
        cortes.append(slice(inicio, fin))
    return tuple(cortes)


# ---------------------------------------------------------------- segmentación

@dataclass(frozen=True)
class Parametros3D:
    """Parámetros de Cellpose-SAM en 3D. Se fijan tras la calibración de la fase 4."""
    modelo: str = "cpsam_v2"
    flow3D_smooth: float = 1.0
    umbral_probabilidad: float = 0.0
    umbral_flujo: float = 0.4
    volumen_minimo_cellpose_um3: float = 10.0  # solo motas; el filtro de 150 µm³ es del posproceso
    niter: int = 200
    batch_size: int = 8


def inferir_flujos(modelo, preparado: VolumenPreparado, parametros: Parametros3D) -> tuple[np.ndarray, np.ndarray]:
    """Ejecutar la red en XY, ZY y ZX; devolver flujos 3D y probabilidad en float16.

    Cellpose remuestrea Z con `anisotropy` para trabajar con vóxeles cúbicos y
    devuelve los flujos ya en la rejilla de trabajo. Se guardan en float16 y las
    máscaras se calculan siempre desde esa copia, para que recalcularlas más
    tarde dé exactamente el mismo resultado.
    """
    dz, dy, _ = preparado.espaciado_um_zyx
    _, flujos, _ = modelo.eval(
        preparado.senal, z_axis=0, do_3D=True, anisotropy=dz / dy, normalize=False,
        diameter=None, flow3D_smooth=parametros.flow3D_smooth, batch_size=parametros.batch_size,
        compute_masks=False)
    dP, probabilidad = np.asarray(flujos[1]), np.asarray(flujos[2])
    if dP.shape != (3, *preparado.senal.shape) or probabilidad.shape != preparado.senal.shape:
        raise ValueError(f"Flujos inesperados: {dP.shape}, {probabilidad.shape}")
    return dP.astype(np.float16), probabilidad.astype(np.float16)


def mascaras_desde_flujos(dP: np.ndarray, probabilidad: np.ndarray, espaciado_um_zyx,
                          parametros: Parametros3D, dispositivo=None) -> np.ndarray:
    """Seguir los flujos en 3D y agrupar vóxeles en núcleos (sin volver a ejecutar la red)."""
    import torch
    from cellpose import dynamics

    voxel = float(np.prod(espaciado_um_zyx))
    etiquetas = dynamics.resize_and_compute_masks(
        dP.astype(np.float32), probabilidad.astype(np.float32), niter=parametros.niter,
        cellprob_threshold=parametros.umbral_probabilidad, flow_threshold=parametros.umbral_flujo,
        do_3D=True, min_size=max(1, int(round(parametros.volumen_minimo_cellpose_um3 / voxel))),
        max_size_fraction=1.0, resize=None, device=dispositivo or torch.device("cpu"))
    etiquetas = np.asarray(etiquetas)
    if etiquetas.shape != probabilidad.shape:
        raise ValueError(f"Etiquetas con forma inesperada: {etiquetas.shape}")
    return etiquetas.astype(np.uint32)


def resumir_objetos(etiquetas: np.ndarray, espaciado_um_zyx) -> list[dict]:
    """Volumen, extensión en Z, relleno y contacto con el borde de cada objeto."""
    from scipy import ndimage as ndi

    voxel = float(np.prod(espaciado_um_zyx))
    objetos = []
    for i, caja in enumerate(ndi.find_objects(etiquetas), start=1):
        if caja is None:
            continue
        m = etiquetas[caja] == i
        areas = m.sum(axis=(1, 2))
        areas = areas[areas > 0]
        objetos.append({
            "id": i, "n_voxeles": int(m.sum()), "volumen_um3": round(float(m.sum() * voxel), 2),
            "z": [int(caja[0].start), int(caja[0].stop - 1)], "n_planos": int(len(areas)),
            "relleno": round(float(areas.sum() / (areas.max() * len(areas))), 3),
            "toca_borde_xy": bool(caja[1].start == 0 or caja[2].start == 0
                                  or caja[1].stop == etiquetas.shape[1] or caja[2].stop == etiquetas.shape[2]),
            "toca_extremo_z": bool(caja[0].start == 0 or caja[0].stop == etiquetas.shape[0]),
        })
    return objetos


def _tif(ruta: Path, datos: np.ndarray) -> None:
    tifffile.imwrite(ruta, datos, photometric="minisblack", metadata={"axes": "ZYX" if datos.ndim == 3 else "YX"})


def guardar(destino: Path, preparado: VolumenPreparado, etiquetas: np.ndarray, dP: np.ndarray,
            probabilidad: np.ndarray, procedencia: dict) -> dict:
    """Escribir la propuesta en una carpeta nueva; nunca sobrescribir resultados anteriores."""
    if destino.exists() and any(destino.iterdir()):
        raise ValueError(f"La salida {destino} ya contiene archivos; usa una carpeta nueva.")
    destino.mkdir(parents=True, exist_ok=True)
    _tif(destino / "entrada.tif", np.round(preparado.senal * 65535).astype(np.uint16))
    _tif(destino / "exclusion.tif", preparado.exclusion.astype(np.uint8))
    _tif(destino / "etiquetas-propuesta.tif",
         etiquetas.astype(np.uint16 if etiquetas.max() < 2 ** 16 else np.uint32))
    np.savez_compressed(destino / "flujos.npz", dP=dP, probabilidad=probabilidad)
    procedencia = {**procedencia, "archivos": {
        nombre: huella(destino / nombre)
        for nombre in ("entrada.tif", "exclusion.tif", "etiquetas-propuesta.tif", "flujos.npz")}}
    guardar_json(destino / "procedencia.json", procedencia)
    return procedencia


def preparar_segmentacion(carpeta: Path, parametros: Parametros3D,
                         recorte: tuple[slice, slice, slice] | None = None,
                         resolucion_xy_um: float | None = None) -> tuple[VolumenPreparado, dict]:
    """Preparar la entrada y registrar su procedencia en el equipo que tiene los TIFF."""
    pila = leer_pila(carpeta)
    originales = huellas_originales(pila)
    preparado = preparar_volumen(recortar(pila, recorte), resolucion_xy_um)
    dz, dy, _ = preparado.espaciado_um_zyx
    procedencia = {
        "version": 1, "metodo": "cellpose_sam_3d", "estado_revision": "propuesta",
        **preparado.procedencia,
        "recorte_px_nativos_zyx": None if recorte is None else [[c.start, c.stop] for c in recorte],
        "parametros": asdict(parametros), "anisotropia": dz / dy, "huellas_originales": originales,
    }
    return preparado, procedencia


def segmentar_preparado(preparado: VolumenPreparado, destino: Path, parametros: Parametros3D,
                        procedencia: dict, permitir_cpu: bool = False, sesion=None, *,
                        mostrar_progreso: bool = False) -> dict:
    """Inferir, calcular máscaras y guardar una entrada preparada en la rejilla de trabajo."""
    from .modelo import describir_modelo, sesion_modelo
    from .progreso import barra_segmentacion

    sesion = sesion or sesion_modelo
    inicio = time.monotonic()
    with barra_segmentacion(procedencia["pila"], mostrar_progreso) as avance:
        with sesion(Configuracion(modelo=parametros.modelo, permitir_cpu=permitir_cpu)) as (modelo, dispositivo):
            descripcion_modelo = describir_modelo(modelo, dispositivo)
            dP, probabilidad = inferir_flujos(modelo, preparado, parametros)
            segundos_red = time.monotonic() - inicio
            avance(3, "calculando máscaras")
            etiquetas = mascaras_desde_flujos(dP, probabilidad, preparado.espaciado_um_zyx, parametros, dispositivo)
        avance(4, "guardando resultados")
        procedencia = {
            **procedencia, "modelo": descripcion_modelo, "segundos_red": round(segundos_red, 1),
            "segundos_total": round(time.monotonic() - inicio, 1),
            "objetos": resumir_objetos(etiquetas, preparado.espaciado_um_zyx),
        }
        resultado = guardar(destino, preparado, etiquetas, dP, probabilidad, procedencia)
        avance(5, "terminada")
    return resultado


def segmentar(carpeta: Path, destino: Path, parametros: Parametros3D = Parametros3D(),
              recorte: tuple[slice, slice, slice] | None = None, resolucion_xy_um: float | None = None,
              permitir_cpu: bool = False, sesion=None, *, remoto: bool = False,
              mostrar_progreso: bool = False) -> dict:
    """Preparar y segmentar una pila completa o un recorte."""
    preparado, procedencia = preparar_segmentacion(carpeta, parametros, recorte, resolucion_xy_um)
    if remoto:
        from .remoto import ejecutar_remoto

        return ejecutar_remoto(preparado, destino, parametros, procedencia, mostrar_progreso=mostrar_progreso)
    return segmentar_preparado(preparado, destino, parametros, procedencia, permitir_cpu, sesion,
                               mostrar_progreso=mostrar_progreso)


def recalcular(origen: Path, destino: Path, parametros: Parametros3D) -> dict:
    """Nuevas máscaras desde los flujos guardados de otra ejecución, sin usar la GPU."""
    anterior = json.loads((origen / "procedencia.json").read_text())
    verificar(origen, anterior["archivos"])
    if parametros.modelo != anterior["parametros"]["modelo"] or \
            parametros.flow3D_smooth != anterior["parametros"]["flow3D_smooth"]:
        raise ValueError("Modelo y suavizado de flujos dependen de la red: repite la inferencia.")
    flujos = np.load(origen / "flujos.npz")
    espaciado = tuple(anterior["espaciado_trabajo_um_zyx"])
    etiquetas = mascaras_desde_flujos(flujos["dP"], flujos["probabilidad"], espaciado, parametros)
    senal = tifffile.imread(origen / "entrada.tif").astype(np.float32) / 65535
    preparado = VolumenPreparado(senal, tifffile.imread(origen / "exclusion.tif") > 0, espaciado, {})
    procedencia = {**{k: v for k, v in anterior.items() if k != "archivos"},
                   "parametros": asdict(parametros), "recalculado_desde": str(origen),
                   "objetos": resumir_objetos(etiquetas, espaciado)}
    return guardar(destino, preparado, etiquetas, flujos["dP"], flujos["probabilidad"], procedencia)


def comprobar(datos: Path = DATOS) -> int:
    """Leer y preparar todas las carpetas, informando de las que no son compatibles."""
    fallos = 0
    for carpeta in sorted(p for p in datos.iterdir() if p.is_dir()):
        try:
            pila = leer_pila(carpeta)
            preparado = preparar_volumen(pila)
            p = preparado.procedencia
            print(f"{carpeta.name:22s} {pila.formato:12s} nativa {p['forma_nativa_zyx']} "
                  f"trabajo {p['forma_trabajo_zyx']} µm {[round(v, 3) for v in p['espaciado_trabajo_um_zyx']]} "
                  f"contraste {[round(v, 1) for v in p['contraste']['limites_uint8']]}", flush=True)
            del pila, preparado
        except (ValueError, OSError) as error:
            fallos += 1
            print(f"{carpeta.name:22s} NO COMPATIBLE: {error}", flush=True)
    return 1 if fallos else 0


def principal(argumentos: list[str] | None = None) -> int:
    interfaz = argparse.ArgumentParser(description="Segmentación 3D de núcleos con Cellpose-SAM.")
    interfaz.add_argument("--datos", type=Path, default=DATOS)
    interfaz.add_argument("--comprobar", action="store_true", help="Leer y preparar todas las pilas sin segmentar.")
    interfaz.add_argument("--pila", help="Carpeta de data/ que se segmenta.")
    interfaz.add_argument("--salida", type=Path, help="Carpeta nueva; por defecto output/datos/<serie>/<grupo>/<pila>/cellpose3d.")
    interfaz.add_argument("--recorte", help="Región nativa z0:z1,y0:y1,x0:x1 para ensayos.")
    interfaz.add_argument("--resolucion-xy", type=float, help="µm/px de trabajo (por defecto, según la serie).")
    interfaz.add_argument("--umbral-probabilidad", type=float, default=Parametros3D.umbral_probabilidad)
    interfaz.add_argument("--flow3d-smooth", type=float, default=Parametros3D.flow3D_smooth)
    interfaz.add_argument("--desde-flujos", type=Path, help="Recalcular máscaras desde una ejecución anterior.")
    interfaz.add_argument("--permitir-cpu", action="store_true")
    interfaz.add_argument("--remoto", action="store_true", help="Ejecutar la segmentación en un equipo remoto.")
    opciones = interfaz.parse_args(argumentos)
    if opciones.remoto and (not opciones.pila or opciones.comprobar or opciones.desde_flujos or opciones.permitir_cpu):
        interfaz.error("--remoto requiere --pila y se usa para inferir en GPU.")
    if opciones.comprobar:
        return comprobar(opciones.datos)
    parametros = Parametros3D(umbral_probabilidad=opciones.umbral_probabilidad,
                              flow3D_smooth=opciones.flow3d_smooth)
    try:
        if opciones.desde_flujos:
            if not opciones.salida:
                interfaz.error("--desde-flujos requiere --salida.")
            resultado = recalcular(opciones.desde_flujos, opciones.salida, parametros)
        elif opciones.pila:
            carpeta = opciones.datos / opciones.pila
            salida = opciones.salida or destino_por_defecto(carpeta, SALIDAS) / "cellpose3d"
            print(f"{carpeta.name}: preparando señal.", flush=True)
            resultado = segmentar(carpeta, salida, parametros, leer_recorte(opciones.recorte),
                                  opciones.resolucion_xy, opciones.permitir_cpu, remoto=opciones.remoto,
                                  mostrar_progreso=True)
        else:
            interfaz.error("Indica --comprobar, --pila o --desde-flujos.")
    except (ValueError, RuntimeError, OSError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    objetos = resultado["objetos"]
    print(f"{resultado['pila']}: {len(objetos)} objetos · forma {resultado['forma_trabajo_zyx']} · "
          f"{resultado.get('segundos_total', 0)} s")
    for o in objetos:
        print(f"  id {o['id']:3d}  {o['volumen_um3']:8.1f} µm³  z {o['z']}  relleno {o['relleno']}"
              + ("  borde" if o["toca_borde_xy"] or o["toca_extremo_z"] else ""))
    return 0


if __name__ == "__main__":
    sys.exit(principal())
