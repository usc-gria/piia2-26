"""Quitar los casquetes de los extremos en Z y marcar los núcleos que hay que mirar.

Tras el refinado, muchos núcleos acaban arriba y abajo en un plano con una
lámina pequeña y desplazada hacia un lado. En 3D se ve como un pico. En el lote
del 2 de diciembre, el plano extremo de un núcleo RAW tiene de mediana el 2 % del
área del plano mayor, y la mayoría de los saltos laterales de más de 1 µm entre
planos están en los dos planos de cada extremo.

Regla: desde cada extremo, quitar los planos cuya área sea menor que
`fraccion_area` del plano mayor, siempre que queden al menos `planos_minimos`.
Solo se quitan planos completos de los extremos; nunca se añaden vóxeles ni se
toca el contorno de los planos que quedan. Con el 10 %, el volumen baja un 1 %
de mediana en RAW. No sustituye al refinado por intensidad: los límites del
núcleo los fija el umbral del refinado. Con el umbral de borde
(`refinado-borde-f0.50`, el origen por defecto) los planos que se quitan son
sobre todo cromocentros sueltos por encima de la cara superior.

Después se marcan para revisión los núcleos con un salto lateral grande entre
planos consecutivos o con un plano intermedio mucho mayor que sus vecinos.

La salida `sin-casquetes-<variante>/` tiene el mismo formato que el refinado,
así que la página de recorte y la de zonas la aceptan con `--variante`.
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

from ..configuracion import SALIDAS
from ..datos.archivos import guardar_json, huella, verificar
from .refinado import admision
from .volumen import _tif

ORIGEN = "refinado-borde-f0.50"


@dataclass(frozen=True)
class ParametrosCasquetes:
    fraccion_area: float = 0.10    # plano extremo menor que esta fracción del plano mayor: casquete
    planos_minimos: int = 3        # nunca dejar un núcleo con menos planos
    salto_revisar_um: float = 1.5  # salto lateral del centroide entre planos que pide revisión
    pico_revisar: float = 1.15     # plano intermedio mayor que sus dos vecinos por este factor

    def __post_init__(self):
        if (not 0 <= self.fraccion_area < 1 or type(self.planos_minimos) is not int or self.planos_minimos < 1
                or not self.salto_revisar_um > 0 or not self.pico_revisar > 1):
            raise ValueError("Parámetros de casquete inválidos.")


def limites_sin_casquetes(areas: np.ndarray, parametros: ParametrosCasquetes) -> tuple[int, int]:
    """Índices del primer y último plano que se conservan dentro del perfil de áreas."""
    areas = np.asarray(areas, dtype=float)
    planos = np.flatnonzero(areas)
    if not len(planos):
        raise ValueError("El objeto no tiene vóxeles.")
    inicio, fin = int(planos[0]), int(planos[-1])
    corte = parametros.fraccion_area * areas.max()
    # Se quita cada vez el extremo más pequeño, para que el orden no favorezca un lado.
    while fin - inicio + 1 > parametros.planos_minimos and min(areas[inicio], areas[fin]) < corte:
        if areas[inicio] <= areas[fin]:
            inicio += 1
        else:
            fin -= 1
    return inicio, fin


def irregularidades(mascara: np.ndarray, espaciado_yx, parametros: ParametrosCasquetes) -> tuple[list[str], dict]:
    """Salto lateral máximo del centroide y mayor pico de área en planos intermedios."""
    planos = mascara[mascara.any(axis=(1, 2))]
    areas = planos.sum(axis=(1, 2)).astype(float)
    centros = np.array([ndi.center_of_mass(p) for p in planos]) * np.asarray(espaciado_yx)
    salto = float(np.hypot(*np.diff(centros, axis=0).T).max()) if len(planos) > 1 else 0.0
    pico = float((areas[1:-1] / np.maximum(areas[:-2], areas[2:])).max()) if len(planos) > 2 else 0.0
    incidencias = []
    if salto > parametros.salto_revisar_um:
        incidencias.append("salto_lateral_entre_planos")
    if pico > parametros.pico_revisar:
        incidencias.append("pico_de_area_intermedio")
    return incidencias, {"salto_lateral_max_um": salto, "pico_area_intermedio": pico}


def quitar(refinadas: np.ndarray, suavizadas: np.ndarray, objetos: list[dict], espaciado,
           parametros: ParametrosCasquetes = ParametrosCasquetes(),
           razon_exceso_z: float | None = None) -> tuple[np.ndarray, np.ndarray, list[dict]]:
    """Recortar los planos de casquete de cada objeto medible y actualizar su fila del informe.

    Con `razon_exceso_z` (la del refinado de origen) se vuelve a decidir
    `exceso_z_sobre_fwhm` con la extensión que queda tras el recorte.
    """
    espaciado = np.asarray(espaciado, dtype=float)
    voxel = float(np.prod(espaciado))
    refinadas, suavizadas = refinadas.copy(), suavizadas.copy()
    cajas = ndi.find_objects(refinadas)
    cajas_suaves = ndi.find_objects(suavizadas)
    filas = []
    for original in objetos:
        fila = {**original, "incidencias": list(original["incidencias"])}
        filas.append(fila)
        i = fila["id"]
        if fila.get("estado") != "medible" or i > len(cajas) or cajas[i - 1] is None:
            continue
        caja = cajas[i - 1]
        mascara = refinadas[caja] == i
        areas = mascara.sum(axis=(1, 2))
        inicio, fin = limites_sin_casquetes(areas, parametros)
        z0, z1 = caja[0].start + inicio, caja[0].start + fin
        # La suavizada tiene su propia caja: puede salir algo de la refinada en XY o en Z.
        n_suave = 0
        for etiquetas, caja_objeto in ((refinadas, caja), (suavizadas, cajas_suaves[i - 1]
                                                           if i <= len(cajas_suaves) else None)):
            if caja_objeto is None:
                continue
            region = etiquetas[caja_objeto]
            fuera = np.arange(caja_objeto[0].start, caja_objeto[0].stop)
            fuera = (fuera < z0) | (fuera > z1)
            region[fuera] = np.where(region[fuera] == i, 0, region[fuera])
            if etiquetas is suavizadas:
                n_suave = int((region == i).sum())
        conservada = mascara[inicio:fin + 1]
        n_refinado = int(conservada.sum())
        incidencias, medidas = irregularidades(conservada, espaciado[1:], parametros)
        recalculadas = ("salto_lateral_entre_planos", "pico_de_area_intermedio")
        extension = (fin - inicio + 1) * float(espaciado[0])
        if razon_exceso_z is not None and fila.get("fwhm_z_um"):
            recalculadas += ("exceso_z_sobre_fwhm",)
            if extension / fila["fwhm_z_um"] > razon_exceso_z:
                incidencias.append("exceso_z_sobre_fwhm")
        fila["incidencias"] = [n for n in fila["incidencias"] if n not in recalculadas] + incidencias
        antes = fila["volumen_refinado_um3"]
        fila.update(
            z_refinado=[int(z0), int(z1)], n_planos=fin - inicio + 1,
            extension_z_um=extension,
            relleno=n_refinado / (int(conservada.sum(axis=(1, 2)).max()) * (fin - inicio + 1)),
            volumen_refinado_um3=n_refinado * voxel, volumen_suavizado_um3=n_suave * voxel,
            cambio_suavizado_porcentaje=100 * (n_suave - n_refinado) / n_refinado,
            casquetes={"planos_abajo": int(inicio - np.flatnonzero(areas)[0]),
                       "planos_arriba": int(np.flatnonzero(areas)[-1] - fin),
                       "volumen_antes_um3": antes,
                       "cambio_volumen_porcentaje": 100 * (n_refinado * voxel / antes - 1)},
            **medidas,
        )
        fila["analisis"] = admision(fila)
    return refinadas, suavizadas, filas


def ejecutar(origen: Path, parametros: ParametrosCasquetes = ParametrosCasquetes(),
             salida: Path | None = None) -> dict:
    """Escribir `sin-casquetes-<variante>/` junto al refinado de origen."""
    informe = json.loads((origen / "refinado.json").read_text(encoding="utf-8"))
    verificar(origen, informe["archivos"])
    salida = salida or origen.parent / f"sin-casquetes-{origen.name.removeprefix('refinado-')}"
    if salida.exists() and (not salida.is_dir() or any(salida.iterdir())):
        raise ValueError(f"La salida {salida} está ocupada; usa una carpeta nueva.")
    refinadas, suavizadas, objetos = quitar(
        tifffile.imread(origen / "etiquetas-refinadas.tif"), tifffile.imread(origen / "etiquetas-suavizadas.tif"),
        informe["objetos"], informe["espaciado_trabajo_um_zyx"], parametros,
        informe.get("parametros", {}).get("razon_exceso_z"))
    resultado = {
        **{k: v for k, v in informe.items() if k not in ("archivos", "objetos", "resumen_analisis")},
        "metodo": "sin_casquetes", "origen": {"carpeta": str(origen.resolve()),
                                             "sha256_refinado": huella(origen / "refinado.json")},
        "parametros_casquetes": asdict(parametros),
        "resumen_analisis": {e: sum(o.get("analisis") == e for o in objetos) for e in ("admitido", "revisar", "excluido")},
        "objetos": objetos,
    }
    with TemporaryDirectory(prefix=".casquetes-", dir=salida.parent) as temporal:
        destino = Path(temporal) / "resultado"
        destino.mkdir()
        archivos = ("etiquetas-refinadas.tif", "etiquetas-suavizadas.tif")
        for nombre, datos in zip(archivos, (refinadas, suavizadas)):
            _tif(destino / nombre, datos)
        resultado["archivos"] = {n: huella(destino / n) for n in archivos}
        guardar_json(destino / "refinado.json", resultado)
        destino.rename(salida)
    return resultado


def principal(argumentos: list[str] | None = None) -> int:
    interfaz = argparse.ArgumentParser(description="Quitar casquetes en Z y marcar núcleos irregulares.")
    interfaz.add_argument("--entrada", type=Path, nargs="*",
                          help=f"Carpetas de refinado; por defecto, todas las `{ORIGEN}` de output/datos.")
    interfaz.add_argument("--fraccion-area", type=float, default=ParametrosCasquetes.fraccion_area)
    opciones = interfaz.parse_args(argumentos)
    parametros = ParametrosCasquetes(fraccion_area=opciones.fraccion_area)
    entradas = opciones.entrada or sorted(p.parent for p in
                                          (SALIDAS / "datos").glob(f"*/*/*/cellpose3d/{ORIGEN}/refinado.json"))
    try:
        for origen in entradas:
            resultado = ejecutar(origen, parametros)
            medibles = [o for o in resultado["objetos"] if "casquetes" in o and o["analisis"] != "excluido"]
            cambios = [o["casquetes"]["cambio_volumen_porcentaje"] for o in medibles]
            print(f"{resultado['pila']}: " + ", ".join(f"{n} {e}" for e, n in resultado["resumen_analisis"].items())
                  + (f"; volumen {np.median(cambios):+.1f} % de mediana" if cambios else ""), flush=True)
    except (ValueError, KeyError, OSError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(principal())
