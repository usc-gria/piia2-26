"""Posproceso de la propuesta 3D: fragmentos, borde en Z por intensidad y suavizado.

El borde en Z de Cellpose sigue el emborronamiento axial del microscopio: la
máscara se alarga 3-6 µm por encima y por debajo de la anchura a media altura
del perfil. Aquí se recorta cada núcleo con un umbral relativo a su propia
intensidad, sin añadir nunca vóxeles fuera de la propuesta, y después se suaviza
el contorno con un sigma físico pequeño. Cada paso queda registrado por objeto.
"""

from dataclasses import asdict, dataclass
from pathlib import Path
import argparse
import json
import sys
from tempfile import TemporaryDirectory

import numpy as np
from scipy import ndimage as ndi
import tifffile

from ..datos.archivos import guardar_json, huella, verificar
from ..medicion.suavizado import comparar
from ..medicion.geometria import geometria
from .volumen import PILAS_NO_APTAS, SERIES, _tif


@dataclass(frozen=True)
class ParametrosRefinado:
    volumen_minimo_um3: float = 150.0
    fraccion_intensidad: float | None = 0.4  # Provisional hasta la calibración; None omite el umbral.
    sigma_senal_um_zyx: tuple[float, float, float] = (0.5, 0.25, 0.25)
    percentil_referencia: float = 90.0
    sigma_suavizado_um: float = 0.15
    relleno_sospechoso: float = 0.85
    razon_exceso_z: float = 2.0          # extensión en Z / FWHM; en el lote el P95 no pasa de 1,92
    solidez_minima: float = 0.6          # volumen / envolvente convexa; los núcleos RAW y G10 superan 0,7
    eje_menor_minimo_um: float = 2.5     # por debajo, lámina o fragmento (los núcleos miden ≥ 3 µm)

    def __post_init__(self):
        sigmas = np.asarray(self.sigma_senal_um_zyx)
        if (sigmas.shape != (3,) or not np.isfinite(sigmas).all() or np.any(sigmas < 0)
                or not np.isfinite(self.sigma_suavizado_um) or self.sigma_suavizado_um <= 0):
            raise ValueError("Se requieren sigmas válidos en µm y un suavizado mayor que cero.")
        f = self.fraccion_intensidad
        if f is not None and not 0 < f <= 1:
            raise ValueError("La fracción de intensidad debe ser mayor que cero y como máximo uno.")
        if (not np.isfinite(self.volumen_minimo_um3) or self.volumen_minimo_um3 < 0
                or not 0 <= self.percentil_referencia <= 100
                or not 0 < self.relleno_sospechoso <= 1
                or not np.isfinite(self.razon_exceso_z) or self.razon_exceso_z < 1
                or not 0 <= self.solidez_minima <= 1
                or not np.isfinite(self.eje_menor_minimo_um) or self.eje_menor_minimo_um < 0):
            raise ValueError("Los límites de volumen, percentil, relleno, exceso en Z o forma son inválidos.")


def anchura_media_altura(perfil: np.ndarray, paso_um: float) -> float | None:
    """FWHM de un perfil con interpolación lineal en los flancos; None si no cruza la mitad."""
    perfil = np.asarray(perfil, dtype=float)
    if perfil.size < 3 or not np.isfinite(perfil).all():
        return None
    base, pico = float(perfil.min()), float(perfil.max())
    if pico <= base:
        return None
    mitad = base + (pico - base) / 2
    i = int(perfil.argmax())
    izquierda = np.flatnonzero(perfil[:i] < mitad)
    derecha = np.flatnonzero(perfil[i:] < mitad)
    if not len(izquierda) or not len(derecha):
        return None
    a = izquierda[-1]
    b = i + derecha[0]
    xa = a + (mitad - perfil[a]) / (perfil[a + 1] - perfil[a])
    xb = b - 1 + (perfil[b - 1] - mitad) / (perfil[b - 1] - perfil[b])
    return float((xb - xa) * paso_um)


def recortar_por_intensidad(objeto: np.ndarray, senal: np.ndarray, espaciado,
                            parametros: ParametrosRefinado) -> tuple[np.ndarray, dict]:
    """Aplicar el umbral y conservar la componente mayor con sus huecos XY rellenos."""
    f = parametros.fraccion_intensidad
    datos = {"intensidad_referencia": None, "umbral": None}
    conservado = objeto
    if f is not None:
        suave = ndi.gaussian_filter(senal, np.asarray(parametros.sigma_senal_um_zyx) / espaciado)
        nucleo = ndi.binary_erosion(objeto)
        referencia = float(np.percentile(suave[nucleo if nucleo.any() else objeto],
                                        parametros.percentil_referencia))
        umbral = f * referencia
        conservado = objeto & (suave >= umbral) & (suave > 0)
        datos.update(intensidad_referencia=referencia, umbral=umbral)
    componentes, n = ndi.label(conservado)
    if n > 1:
        mayor = np.bincount(componentes.ravel())[1:].argmax() + 1
        conservado = componentes == mayor
    # Los nucléolos son oscuros. El elemento plano evita conectar huecos por Z.
    estructura_xy = ndi.generate_binary_structure(2, 1)[None]
    conservado = ndi.binary_fill_holes(conservado, structure=estructura_xy) & objeto
    return conservado, {**datos, "componentes_tras_umbral": n}


# Incidencias que sacan un objeto del análisis y las que solo piden revisarlo.
EXCLUYENTES = ("toca_borde_xy", "toca_extremo_z", "eje_menor_insuficiente", "sin_senal",
               "volumen_inferior_al_minimo", "pila_no_apta")
REVISABLES = ("menos_de_3_planos", "forma_de_cilindro", "perfil_z_sin_media_altura",
              "exceso_z_sobre_fwhm", "forma_poco_convexa", "volumen_fuera_p1_p99_serie", "suavizado_vacio",
              # Añadidas por `casquetes.py` tras quitar los planos de los extremos.
              "salto_lateral_entre_planos", "pico_de_area_intermedio")


def admision(fila: dict) -> str:
    """Estado para el análisis: excluido, revisar o admitido (antes de la revisión visual)."""
    incidencias = set(fila.get("incidencias", ()))
    if fila.get("estado") != "medible" or incidencias & set(EXCLUYENTES):
        return "excluido"
    return "revisar" if incidencias & set(REVISABLES) else "admitido"


def forma(objeto: np.ndarray, espaciado: np.ndarray) -> tuple[float, float | None]:
    """Eje menor del elipsoide equivalente y solidez (volumen / envolvente convexa)."""
    from scipy.spatial import ConvexHull, QhullError

    coordenadas = np.argwhere(objeto).astype(float)
    eje_menor = geometria(coordenadas, espaciado, np.zeros(3))["eje_c_um"]
    superficie = np.argwhere(objeto & ~ndi.binary_erosion(objeto)) * espaciado
    try:
        solidez = float(len(coordenadas) * np.prod(espaciado) / ConvexHull(superficie).volume)
    except (QhullError, ValueError, ZeroDivisionError):
        solidez = None
    return float(eje_menor), solidez


def refinar(etiquetas: np.ndarray, senal: np.ndarray, espaciado,
            parametros: ParametrosRefinado = ParametrosRefinado()) -> tuple[np.ndarray, np.ndarray, list[dict]]:
    """Devolver dos máscaras contenidas por ID en la propuesta y un informe por objeto."""
    espaciado = np.asarray(espaciado, dtype=float)
    if (etiquetas.ndim != 3 or senal.shape != etiquetas.shape or not etiquetas.size
            or etiquetas.dtype.kind not in "ui" or etiquetas.min() < 0):
        raise ValueError("Se requieren etiquetas enteras no negativas y señal con la misma forma ZYX.")
    if espaciado.shape != (3,) or not np.isfinite(espaciado).all() or np.any(espaciado <= 0):
        raise ValueError("Se requiere espaciado positivo Z/Y/X en µm.")
    voxel = float(np.prod(espaciado))
    refinadas = np.zeros_like(etiquetas)
    suavizadas = np.zeros_like(etiquetas)
    sigmas = np.maximum(parametros.sigma_senal_um_zyx, parametros.sigma_suavizado_um)
    margen = np.ceil(4 * sigmas / espaciado).astype(int) + 1
    informe = []
    for i, caja in enumerate(ndi.find_objects(etiquetas), start=1):
        if caja is None:
            continue
        mascara = etiquetas[caja] == i
        volumen = int(mascara.sum()) * voxel
        incidencias = []
        if any(caja[e].start == 0 or caja[e].stop == etiquetas.shape[e] for e in (1, 2)):
            incidencias.append("toca_borde_xy")
        # Que la propuesta llegue al primer o último plano suele ser la cola emborronada:
        # se registra aquí y se decide con la máscara refinada (más abajo).
        propuesta_en_extremo = caja[0].start == 0 or caja[0].stop == etiquetas.shape[0]
        fila = {"id": i, "volumen_propuesta_um3": volumen, "incidencias": incidencias,
                "z_propuesta": [caja[0].start, caja[0].stop - 1],
                "propuesta_toca_extremo_z": propuesta_en_extremo}
        informe.append(fila)
        if volumen < parametros.volumen_minimo_um3:
            fila["estado"] = "descartado_fragmento"
            incidencias.append("volumen_inferior_al_minimo")
            continue

        # El perfil usa toda Z sobre la huella XY, también si el objeto acaba antes.
        huella_xy = mascara.any(axis=0)
        perfil = np.mean(senal[:, caja[1], caja[2]], axis=(1, 2), where=huella_xy, dtype=np.float64)
        fwhm = anchura_media_altura(perfil, espaciado[0])
        fila["fwhm_z_um"] = fwhm
        region = tuple(slice(max(0, c.start - m), min(n, c.stop + m))
                       for c, n, m in zip(caja, etiquetas.shape, margen))
        propuesta = etiquetas[region] == i
        sub_senal = senal[region].astype(np.float32, copy=False)
        if not np.isfinite(sub_senal).all():
            raise ValueError(f"La señal cerca del objeto {i} contiene valores no finitos.")
        objeto, datos = recortar_por_intensidad(propuesta, sub_senal, espaciado, parametros)
        # Varias componentes tras el umbral es lo habitual con nucléolos y colas: se registra, no es incidencia.
        fila.update(datos)
        if not objeto.any():
            fila["estado"] = "descartado_sin_senal"
            incidencias.append("sin_senal")
            continue

        etiquetas_refinadas = refinadas[region]
        etiquetas_refinadas[objeto] = i
        suave, _ = comparar(objeto, espaciado, parametros.sigma_suavizado_um, permitir_vacia=True)
        suave = suave.astype(bool) & propuesta
        etiquetas_suavizadas = suavizadas[region]
        etiquetas_suavizadas[suave] = i
        n_refinado, n_suave = int(objeto.sum()), int(suave.sum())
        if not n_suave:
            incidencias.append("suavizado_vacio")
        areas = objeto.sum(axis=(1, 2))
        planos = np.flatnonzero(areas)
        n_planos = len(planos)
        z0, z1 = (int(z + region[0].start) for z in planos[[0, -1]])
        extension = float((z1 - z0 + 1) * espaciado[0])
        relleno = n_refinado / (int(areas.max()) * (z1 - z0 + 1))
        if z0 == 0 or z1 == etiquetas.shape[0] - 1:
            incidencias.append("toca_extremo_z")   # el núcleo refinado puede estar truncado
        if n_planos < 3:
            incidencias.append("menos_de_3_planos")
        if relleno > parametros.relleno_sospechoso:
            incidencias.append("forma_de_cilindro")
        if fwhm is None:
            incidencias.append("perfil_z_sin_media_altura")
        elif extension / fwhm > parametros.razon_exceso_z:
            incidencias.append("exceso_z_sobre_fwhm")
        eje_menor, solidez = forma(objeto, espaciado)
        if eje_menor < parametros.eje_menor_minimo_um:
            incidencias.append("eje_menor_insuficiente")
        if solidez is not None and solidez < parametros.solidez_minima:
            incidencias.append("forma_poco_convexa")
        fila.update(estado="medible", z_refinado=[z0, z1], n_planos=n_planos,
                    eje_menor_um=eje_menor, solidez=solidez,
                    volumen_refinado_um3=n_refinado * voxel, volumen_suavizado_um3=n_suave * voxel,
                    cambio_suavizado_porcentaje=100 * (n_suave - n_refinado) / n_refinado,
                    extension_z_um=extension, relleno=relleno)
    for fila in informe:
        fila["analisis"] = admision(fila)
    return refinadas, suavizadas, informe


def resumir_serie(informes: list[dict]) -> dict:
    """Calcular P1–P99 sobre los núcleos medibles de una misma serie y variante."""
    if not informes:
        raise ValueError("Hace falta al menos un refinado de la serie.")
    serie = informes[0]["serie"]
    pilas = {i["carpeta"] for i in informes}
    esperadas = {pila for pila, (nombre, _) in SERIES.items() if nombre == serie}
    if not esperadas or not pilas <= esperadas or any(i["serie"] != serie for i in informes):
        raise ValueError("Selecciona pilas de una misma serie conocida.")
    if (len(pilas) != len(informes) or any(i["recorte_px_nativos_zyx"] is not None
                                          or i["parametros"] != informes[0]["parametros"] for i in informes)):
        raise ValueError("Selecciona una variante con los mismos parámetros por pila completa.")
    objetos = [{**o, "pila": i["pila"], "incidencias": list(o["incidencias"])}
               for i in informes for o in i["objetos"]]
    # Los percentiles se calculan sin los objetos ya excluidos (bordes, láminas, pilas no aptas).
    volumenes = [o["volumen_refinado_um3"] for o in objetos if admision(o) != "excluido"]
    limites = np.percentile(volumenes, [1, 99]).tolist() if volumenes else None
    if limites is not None:
        for objeto in objetos:
            if admision(objeto) != "excluido" and not limites[0] <= objeto["volumen_refinado_um3"] <= limites[1]:
                objeto["incidencias"].append("volumen_fuera_p1_p99_serie")
    for objeto in objetos:
        objeto["analisis"] = admision(objeto)
    return {"serie": serie, "pilas": sorted(pilas), "pilas_sin_informe": sorted(esperadas - pilas),
            "parametros": informes[0]["parametros"], "n_medibles": len(volumenes),
            "percentiles_volumen_um3": limites, "objetos": objetos}


def ejecutar(entrada: Path, salida: Path | None = None,
             parametros: ParametrosRefinado = ParametrosRefinado(), *, figura: bool = False) -> dict:
    """Refinar los TIFF verificados de una carpeta cellpose3d."""
    ruta_procedencia = entrada / "procedencia.json"
    procedencia = json.loads(ruta_procedencia.read_text(encoding="utf-8"))
    verificar(entrada, {n: procedencia["archivos"][n] for n in ("entrada.tif", "etiquetas-propuesta.tif")})
    if salida is None:
        f = parametros.fraccion_intensidad
        sufijo = "sin-recorte" if f is None else f"f{f:.2f}"
        salida = entrada / f"refinado-{sufijo}"
    if salida.exists() and (not salida.is_dir() or any(salida.iterdir())):
        raise ValueError(f"La salida {salida} está ocupada; usa una carpeta nueva.")
    senal = tifffile.imread(entrada / "entrada.tif").astype(np.float32)
    senal /= 65535
    etiquetas = tifffile.imread(entrada / "etiquetas-propuesta.tif")
    espaciado = procedencia["espaciado_trabajo_um_zyx"]
    refinadas, suavizadas, informe = refinar(etiquetas, senal, espaciado, parametros)
    carpeta = procedencia["carpeta"]
    if carpeta in PILAS_NO_APTAS:
        for fila in informe:
            fila["incidencias"].append("pila_no_apta")
            fila["analisis"] = admision(fila)
    resultado = {
        "metodo": "refinado_cellpose_3d", "pila": procedencia["pila"], "carpeta": carpeta,
        "serie": SERIES.get(carpeta, (None, None))[0], "estado_revision": "pendiente",
        "recorte_px_nativos_zyx": procedencia["recorte_px_nativos_zyx"],
        "propuesta": {"carpeta": str(entrada.resolve()), "sha256_procedencia": huella(ruta_procedencia)},
        "espaciado_trabajo_um_zyx": espaciado, "parametros": asdict(parametros),
        "pila_no_apta": PILAS_NO_APTAS.get(carpeta),
        "resumen_analisis": {e: sum(o["analisis"] == e for o in informe) for e in ("admitido", "revisar", "excluido")},
        "objetos": informe,
    }
    salida.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".refinado-", dir=salida.parent) as temporal:
        destino = Path(temporal) / "resultado"
        destino.mkdir()
        archivos = ["etiquetas-refinadas.tif", "etiquetas-suavizadas.tif"]
        for nombre, datos in zip(archivos, (refinadas, suavizadas)):
            _tif(destino / nombre, datos)
        if figura:
            from .revision import dibujar_refinado

            archivos.append("revision.png")
            dibujar_refinado(senal, etiquetas, refinadas, suavizadas, resultado, destino / archivos[-1])
        resultado["archivos"] = {n: huella(destino / n) for n in archivos}
        guardar_json(destino / "refinado.json", resultado)
        destino.rename(salida)
    return resultado


def principal(argumentos: list[str] | None = None) -> int:
    interfaz = argparse.ArgumentParser(description="Refinar la propuesta 3D de Cellpose-SAM.")
    modo = interfaz.add_mutually_exclusive_group(required=True)
    modo.add_argument("--entrada", type=Path, help="Carpeta cellpose3d de una pila.")
    modo.add_argument("--serie", type=Path, nargs="+", metavar="REFINADO.JSON",
                      help="Calcular P1–P99 para los refinados de una misma serie.")
    interfaz.add_argument("--salida", type=Path, help="Carpeta nueva o archivo JSON para --serie.")
    umbral = interfaz.add_mutually_exclusive_group()
    umbral.add_argument("--fraccion", type=float, default=ParametrosRefinado.fraccion_intensidad,
                        help="Fracción de la intensidad propia del núcleo para el borde en Z.")
    umbral.add_argument("--sin-recorte", action="store_true", help="Omitir el umbral de intensidad.")
    interfaz.add_argument("--sigma", type=float, default=ParametrosRefinado.sigma_suavizado_um)
    interfaz.add_argument("--volumen-minimo", type=float, default=ParametrosRefinado.volumen_minimo_um3)
    interfaz.add_argument("--figura", action="store_true", help="Guardar los cortes XY, XZ e YZ de revisión.")
    opciones = interfaz.parse_args(argumentos)
    try:
        if opciones.serie:
            if opciones.salida is None:
                interfaz.error("--serie requiere un archivo --salida.")
            informes = [json.loads(p.read_text(encoding="utf-8")) for p in opciones.serie]
            resultado = resumir_serie(informes)
            resultado["informes"] = {str(p.resolve()): huella(p) for p in opciones.serie}
            with TemporaryDirectory(prefix=".refinado-", dir=opciones.salida.parent) as temporal:
                archivo = Path(temporal) / "serie.json"
                guardar_json(archivo, resultado)
                opciones.salida.hardlink_to(archivo)
            print(f"{resultado['serie']}: {resultado['n_medibles']} núcleos medibles; "
                  f"faltan {len(resultado['pilas_sin_informe'])} pilas.")
            return 0
        parametros = ParametrosRefinado(volumen_minimo_um3=opciones.volumen_minimo,
                                        fraccion_intensidad=None if opciones.sin_recorte else opciones.fraccion,
                                        sigma_suavizado_um=opciones.sigma)
        resultado = ejecutar(opciones.entrada, opciones.salida, parametros, figura=opciones.figura)
    except (ValueError, KeyError, OSError, MemoryError, RuntimeError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    print(f"{resultado['pila']}: " + ", ".join(f"{n} {e}" for e, n in resultado["resumen_analisis"].items()))
    for o in resultado["objetos"]:
        if o["estado"] != "medible":
            print(f"  id {o['id']:3d}  {o['estado']}  ({o['volumen_propuesta_um3']:.2f} µm³)")
            continue
        print(f"  id {o['id']:3d}  {o['volumen_propuesta_um3']:8.1f} → {o['volumen_refinado_um3']:8.1f} µm³ "
              f"(suav. {o['cambio_suavizado_porcentaje']:+.1f} %)  z {o['z_propuesta']} → {o['z_refinado']}  "
              f"FWHM {o['fwhm_z_um'] if o['fwhm_z_um'] is None else round(o['fwhm_z_um'], 1)} µm  [{o['analisis']}] {','.join(o['incidencias'])}")
    return 0


if __name__ == "__main__":
    sys.exit(principal())
