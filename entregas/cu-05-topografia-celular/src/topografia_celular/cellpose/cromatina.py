"""Comprobación independiente de los límites en Z: ¿dónde está la cromatina en foco?

Los cromocentros son manchas de ~1 µm. Una mancha está en el plano en el que se
ve más nítida; por encima y por debajo, el emborronamiento axial la repite en la
misma posición XY, más ancha y más tenue. Si en un plano aparece cromatina en
foco, ese plano es núcleo. El halo desenfocado no tiene manchas en foco propias.

Por eso se buscan máximos locales en 3D de un filtro paso banda (diferencia de
gaussianas en XY) dentro de la huella del núcleo, con una ventana de ±1,5 µm en
Z. Cada máximo es una mancha en su plano de foco. Se descartan las que no llegan
a `fraccion` de las cinco más fuertes del núcleo. El rango de planos con
cromatina en foco se compara con los límites de la máscara: si queda cromatina
fuera más allá de `max(1 plano, tolerancia_um)`, el núcleo pide revisión.

No sustituye a la segmentación: el borde del núcleo queda algo más allá del
último cromocentro, así que la máscara puede pasar del rango sin error.
"""

from dataclasses import asdict, dataclass
from pathlib import Path
import argparse
import json
import sys

import numpy as np
from scipy import ndimage as ndi
import tifffile

from ..configuracion import SALIDAS
from ..datos.archivos import guardar_json

INCIDENCIA = "cromatina_en_foco_fuera_de_limites"
SERIES = ("7-um", "10-um")   # 63x: los cromocentros se resuelven; en HDF (20x) no


@dataclass(frozen=True)
class ParametrosCromatina:
    sigma_fino_um: float = 0.25        # paso banda: quita el ruido de píxel...
    sigma_grueso_um: float = 0.8       # ...y el fondo del nucleoplasma
    ventana_z_um: float = 1.5          # una mancha es máximo en ±1,5 µm de Z
    radio_xy_um: float = 0.5
    erosion_huella_um: float = 0.4     # evita la respuesta del filtro en el borde del núcleo
    fraccion: float = 0.3              # frente a la media de las cinco manchas más fuertes
    extension_z_um: float = 3.0        # se busca también fuera de la máscara
    tolerancia_um: float = 0.5
    manchas_minimas: int = 3

    def __post_init__(self):
        if (not 0 < self.sigma_fino_um < self.sigma_grueso_um or not self.ventana_z_um > 0
                or not self.radio_xy_um > 0 or not self.erosion_huella_um >= 0 or not 0 < self.fraccion < 1
                or not self.extension_z_um >= 0 or not self.tolerancia_um >= 0 or self.manchas_minimas < 1):
            raise ValueError("Parámetros de cromatina inválidos.")


def manchas_en_foco(senal: np.ndarray, huella: np.ndarray, espaciado,
                    parametros: ParametrosCromatina = ParametrosCromatina()) -> np.ndarray:
    """Plano de foco e intensidad de cada mancha: filas (z, valor) en coordenadas de `senal`."""
    dz, dy, dx = (float(e) for e in espaciado)
    senal = np.asarray(senal, dtype=np.float32)
    fino = ndi.gaussian_filter(senal, (0, parametros.sigma_fino_um / dy, parametros.sigma_fino_um / dx))
    dog = fino - ndi.gaussian_filter(senal, (0, parametros.sigma_grueso_um / dy, parametros.sigma_grueso_um / dx))
    ventana = (2 * max(1, round(parametros.ventana_z_um / dz)) + 1,
               2 * max(1, round(parametros.radio_xy_um / dy)) + 1, 2 * max(1, round(parametros.radio_xy_um / dx)) + 1)
    # Fuera de la región cuenta como infinito: un plano del borde no es máximo por estar cortado.
    maximos = (dog == ndi.maximum_filter(dog, ventana, mode="constant", cval=np.inf)) & (dog > 0) & huella[None]
    z, y, x = np.nonzero(maximos)
    valores = dog[z, y, x]
    if not len(valores):
        return np.zeros((0, 2))
    referencia = np.sort(valores)[-5:].mean()
    conservar = valores >= parametros.fraccion * referencia
    return np.column_stack([z[conservar], valores[conservar]])


def comparar(senal: np.ndarray, mascara: np.ndarray, caja: tuple[slice, slice, slice], espaciado,
             parametros: ParametrosCromatina = ParametrosCromatina()) -> dict | None:
    """Rango de cromatina en foco de un núcleo frente a sus límites; None si hay pocas manchas.

    `mascara` es el núcleo dentro de `caja` (la caja de la pila completa en `senal`).
    """
    dz, dy, _ = (float(e) for e in espaciado)
    huella = mascara.any(axis=0)
    paso = round(parametros.erosion_huella_um / dy)
    if paso:
        huella = ndi.binary_erosion(huella, iterations=paso)
    extension = round(parametros.extension_z_um / dz)
    z0, z1 = max(0, caja[0].start - extension), min(senal.shape[0], caja[0].stop + extension)
    manchas = manchas_en_foco(senal[z0:z1, caja[1], caja[2]], huella, espaciado, parametros)
    if len(manchas) < parametros.manchas_minimas:
        return None
    planos = manchas[:, 0].astype(int) + z0
    con_mascara = np.flatnonzero(mascara.any(axis=(1, 2))) + caja[0].start
    inicio, fin = int(con_mascara[0]), int(con_mascara[-1])
    abajo, arriba = max(0, inicio - int(planos.min())), max(0, int(planos.max()) - fin)
    tolerancia = max(1, int(np.floor(parametros.tolerancia_um / dz + 1e-6)))
    return {"z_cromatina": [int(planos.min()), int(planos.max())], "planos_manchas": sorted(planos.tolist()),
            "n_manchas": int(len(planos)), "planos_fuera_abajo": abajo, "planos_fuera_arriba": arriba,
            "fuera": max(abajo, arriba) > tolerancia}


def comprobar_pila(cellpose3d: Path, variante: str,
                   parametros: ParametrosCromatina = ParametrosCromatina()) -> list[dict]:
    """Comparación para los núcleos admitidos o por revisar de una variante."""
    carpeta = cellpose3d / variante
    informe = json.loads((carpeta / "refinado.json").read_text(encoding="utf-8"))
    senal = tifffile.memmap(cellpose3d / "entrada.tif", mode="r")
    etiquetas = tifffile.imread(carpeta / "etiquetas-refinadas.tif")
    cajas = ndi.find_objects(etiquetas)
    filas = []
    for o in informe["objetos"]:
        if o.get("analisis") not in ("admitido", "revisar") or cajas[o["id"] - 1] is None:
            continue
        caja = cajas[o["id"] - 1]
        resultado = comparar(senal, etiquetas[caja] == o["id"], caja, informe["espaciado_trabajo_um_zyx"], parametros)
        filas.append({"id": o["id"], "z_refinado": o["z_refinado"], **(resultado or {"z_cromatina": None})})
    return filas


def principal(argumentos: list[str] | None = None) -> int:
    from .recorte import carpetas_cellpose, variante_de

    interfaz = argparse.ArgumentParser(description="Comparar los límites en Z con la cromatina en foco.")
    interfaz.add_argument("--series", nargs="+", default=list(SERIES))
    interfaz.add_argument("--variante", help="Por defecto, la de análisis de cada serie.")
    interfaz.add_argument("--salida", type=Path, default=SALIDAS / "datos" / "revision-3d" / "cromatina-en-foco.json")
    opciones = interfaz.parse_args(argumentos)
    parametros = ParametrosCromatina()
    resultado = {"parametros": asdict(parametros), "pilas": {}}
    try:
        for cellpose3d in carpetas_cellpose():
            if cellpose3d.parent.parent.parent.name not in opciones.series:
                continue
            variante = variante_de(cellpose3d, opciones.variante)
            if not (cellpose3d / variante / "refinado.json").is_file():
                continue
            filas = comprobar_pila(cellpose3d, variante, parametros)
            pila = json.loads((cellpose3d / "procedencia.json").read_text(encoding="utf-8"))["pila"]
            resultado["pilas"][pila] = {"variante": variante, "nucleos": filas}
            medidos = [f for f in filas if f["z_cromatina"]]
            print(f"{pila}: {len(medidos)} de {len(filas)} con manchas; "
                  f"{sum(f['fuera'] for f in medidos)} con cromatina en foco fuera de los límites", flush=True)
        opciones.salida.parent.mkdir(parents=True, exist_ok=True)
        guardar_json(opciones.salida, resultado)
    except (ValueError, KeyError, OSError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    print(f"Resultado: {opciones.salida}")
    return 0


if __name__ == "__main__":
    sys.exit(principal())
