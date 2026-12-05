"""Recorte manual de los planos Z de cada núcleo refinado.

`--preparar` genera una página local que muestra, por núcleo, los cortes XZ e
YZ con la máscara refinada, su perfil de intensidad y una vista 3D giratoria de
la superficie. La persona que revisa fija el primer y el último plano con
núcleo visible (o descarta el núcleo) y descarga `recortes.json`. `--aplicar`
lee ese archivo y quita de las máscaras los planos fuera de esos límites.
Sobre `sin-casquetes`, los límites también pueden ampliarse hasta donde llegaba
el refinado de origen: esos planos se recuperan de él. Nunca se añaden vóxeles
que no estuvieran en el refinado.

Por defecto se parte de `sin-casquetes-borde-f0.50`: el refinado con el umbral
de borde a media altura (ver `refinado.py`) sin los casquetes de los extremos
(ver `casquetes.py`). La página incluye todos los núcleos admitidos o por revisar, con los dudosos
marcados. `--solo-revisar` limita la página a estos últimos.
"""

from base64 import b64encode
from io import BytesIO
from pathlib import Path
import argparse
import json
import shutil
import sys
from tempfile import TemporaryDirectory

import numpy as np
from scipy import ndimage as ndi
import tifffile

from ..configuracion import SALIDAS
from ..datos.archivos import guardar_json, huella, verificar
from .cromatina import INCIDENCIA as CROMATINA_FUERA, SERIES as SERIES_CROMATINA, comparar as comparar_cromatina
from .volumen import _tif

VARIANTE = "sin-casquetes-borde-f0.50"
# HDF (20x en seco, 2 µm entre planos) solo admite medidas 2D: el emborronamiento
# axial es mayor que el núcleo y el umbral de borde se extiende en Z. Conserva el
# umbral por percentil, que fija el plano de área máxima igual que antes.
VARIANTES_POR_SERIE = {"30-um": "sin-casquetes-f0.50"}
WEB = Path(__file__).resolve().parent / "recorte_web"
DESTINO = SALIDAS / "datos" / "revision-3d" / "recorte-z"
MARGEN_XY_PX = 10
MARGEN_Z_PLANOS = 5
PUNTOS_SUPERFICIE = 5000
PUNTOS_CASQUETE = 1500


def _puntos(mascara: np.ndarray, maximo: int) -> list[list[int]]:
    """Vóxeles [z, y, x] de la máscara, submuestreados de forma reproducible."""
    puntos = np.argwhere(mascara)
    if len(puntos) > maximo:
        puntos = puntos[np.linspace(0, len(puntos) - 1, maximo).astype(int)]
    return puntos.tolist()


def _casquetes_quitados(cellpose3d: Path, informe: dict) -> np.ndarray | None:
    """Etiquetas del refinado de origen cuando la variante es `sin-casquetes`."""
    origen = informe.get("origen", {}).get("carpeta")
    if informe.get("metodo") != "sin_casquetes" or not origen:
        return None
    return tifffile.memmap(Path(origen) / "etiquetas-refinadas.tif", mode="r")


def _png(gris: np.ndarray) -> str:
    from PIL import Image

    buffer = BytesIO()
    Image.fromarray(gris).save(buffer, format="PNG", optimize=True)
    return "data:image/png;base64," + b64encode(buffer.getvalue()).decode()


AZUL, NARANJA = (65, 143, 247, 255), (227, 160, 8, 255)


def _contorno(mascara: np.ndarray, quitada: np.ndarray | None = None) -> str:
    """Capa RGBA transparente con el borde de la máscara y, en naranja, el de lo quitado."""
    from PIL import Image

    rgba = np.zeros((*mascara.shape, 4), dtype=np.uint8)
    if quitada is not None and quitada.any():
        rgba[quitada & ~ndi.binary_erosion(quitada)] = NARANJA
    rgba[mascara & ~ndi.binary_erosion(mascara)] = AZUL
    buffer = BytesIO()
    Image.fromarray(rgba, "RGBA").save(buffer, format="PNG", optimize=True)
    return "data:image/png;base64," + b64encode(buffer.getvalue()).decode()


def _mosaico(planos: np.ndarray) -> tuple[np.ndarray, int]:
    """Colocar los planos (Z, Y, X) en una rejilla; devuelve la imagen y el número de columnas."""
    n, alto, ancho = planos.shape[:3]
    columnas = int(np.ceil(np.sqrt(n * alto / max(ancho, 1))))
    columnas = max(1, min(n, columnas))
    filas = int(np.ceil(n / columnas))
    rejilla = np.zeros((filas * alto, columnas * ancho, *planos.shape[3:]), dtype=planos.dtype)
    for k, plano in enumerate(planos):
        f, c = divmod(k, columnas)
        rejilla[f * alto:(f + 1) * alto, c * ancho:(c + 1) * ancho] = plano
    return rejilla, columnas


def _png_rgba(rgba: np.ndarray) -> str:
    from PIL import Image

    buffer = BytesIO()
    Image.fromarray(rgba, "RGBA").save(buffer, format="PNG", optimize=True)
    return "data:image/png;base64," + b64encode(buffer.getvalue()).decode()


def planos_xy(gris: np.ndarray, mascara: np.ndarray, quitada: np.ndarray) -> dict:
    """Mosaico de todos los planos de la ventana con su contorno, para recorrerlos en la página."""
    contornos = np.zeros((*mascara.shape, 4), dtype=np.uint8)
    for k in range(len(mascara)):
        for capa, color in ((quitada[k], NARANJA), (mascara[k], AZUL)):
            if capa.any():
                contornos[k][capa & ~ndi.binary_erosion(capa)] = color
    imagen, columnas = _mosaico(gris)
    capas, _ = _mosaico(contornos)
    return {"imagen": _png(imagen), "contornos": _png_rgba(capas), "columnas": columnas,
            "alto": int(gris.shape[1]), "ancho": int(gris.shape[2])}


def carpetas_cellpose(salidas: Path = SALIDAS) -> list[Path]:
    return sorted(p.parent for p in (salidas / "datos").glob("*/*/*/cellpose3d/procedencia.json"))


def variante_de(cellpose3d: Path, variante: str | None = None) -> str:
    """La variante pedida o, si no se pide ninguna, la de análisis de la serie de la pila."""
    return variante or VARIANTES_POR_SERIE.get(cellpose3d.parent.parent.parent.name, VARIANTE)


def preparar_pila(cellpose3d: Path, variante: str | None = None, solo_revisar: bool = False) -> dict | None:
    """Imágenes y metadatos de los núcleos admitidos o por revisar de una pila."""
    variante = variante_de(cellpose3d, variante)
    carpeta = cellpose3d / variante
    informe = json.loads((carpeta / "refinado.json").read_text(encoding="utf-8"))
    if informe.get("pila_no_apta"):
        return None
    verificar(carpeta, informe["archivos"])
    procedencia = json.loads((cellpose3d / "procedencia.json").read_text(encoding="utf-8"))
    dz, dy, dx = procedencia["espaciado_trabajo_um_zyx"]
    senal = tifffile.memmap(cellpose3d / "entrada.tif", mode="r")
    etiquetas = tifffile.imread(carpeta / "etiquetas-refinadas.tif")
    origen = _casquetes_quitados(cellpose3d, informe)
    cajas = ndi.find_objects(etiquetas)
    con_cromatina = cellpose3d.parent.parent.parent.name in SERIES_CROMATINA
    nucleos = []
    for o in informe["objetos"]:
        if o.get("analisis") not in (("revisar",) if solo_revisar else ("admitido", "revisar")):
            continue
        caja = cajas[o["id"] - 1]
        z0, z1 = o["z_refinado"]
        # Los límites pueden ampliarse hasta donde llegaba el refinado antes de quitar casquetes.
        casquetes = o.get("casquetes") or {}
        z_origen = [z0 - casquetes.get("planos_abajo", 0), z1 + casquetes.get("planos_arriba", 0)]
        zr = slice(max(0, z_origen[0] - MARGEN_Z_PLANOS),
                   min(etiquetas.shape[0], z_origen[1] + 1 + MARGEN_Z_PLANOS))
        yr = slice(max(0, caja[1].start - MARGEN_XY_PX), min(etiquetas.shape[1], caja[1].stop + MARGEN_XY_PX))
        xr = slice(max(0, caja[2].start - MARGEN_XY_PX), min(etiquetas.shape[2], caja[2].stop + MARGEN_XY_PX))
        mascara = etiquetas[zr, yr, xr] == o["id"]
        sub = np.asarray(senal[zr, yr, xr], dtype=np.float32)
        bajo, alto = np.percentile(sub, (1, 99.8))
        gris = (np.clip((sub - bajo) / max(alto - bajo, 1), 0, 1) * 255).astype(np.uint8)
        cz = int(np.argmax(mascara.sum(axis=(1, 2))))
        quitada = (np.zeros_like(mascara) if origen is None
                   else (np.asarray(origen[zr, yr, xr]) == o["id"]) & ~mascara)
        # Proyección de máximos sobre la huella del núcleo (y de lo quitado): muestra toda
        # su extensión en Z, también la de partes inclinadas que no pasan por el centro.
        dentro = np.where((mascara | quitada).any(axis=0), gris, 0)
        proy_xz, proy_yz = dentro.max(axis=1), dentro.max(axis=2)
        huella_xy = mascara.any(axis=0)
        perfil = sub[:, huella_xy].mean(axis=1)
        # Superficie para la vista 3D: borde de la máscara y, si los hay, los casquetes quitados.
        superficie = _puntos(mascara & ~ndi.binary_erosion(mascara), PUNTOS_SUPERFICIE)
        quitados = _puntos(quitada, PUNTOS_CASQUETE)
        # Comprobación independiente: planos con cromatina en foco (ver `cromatina.py`).
        cromatina = (comparar_cromatina(senal, etiquetas[caja] == o["id"], caja, (dz, dy, dx))
                     if con_cromatina else None)
        incidencias, analisis = list(o["incidencias"]), o["analisis"]
        if cromatina and cromatina["fuera"]:
            incidencias.append(CROMATINA_FUERA)
            analisis = "revisar"
        # Z hacia arriba: la primera fila de la imagen es el plano más alto.
        nucleos.append({
            "id": o["id"], "analisis": analisis, "incidencias": incidencias, "cromatina": cromatina,
            "z_refinado": [z0, z1], "z_origen": z_origen, "z_ventana": [zr.start, zr.stop - 1],
            "volumen_um3": round(o["volumen_refinado_um3"], 1),
            "fwhm_z_um": None if o.get("fwhm_z_um") is None else round(o["fwhm_z_um"], 2),
            "perfil": [round(float(v), 1) for v in perfil],
            "xz": _png(proy_xz[::-1]),
            "xz_mascara": _contorno(mascara.any(axis=1)[::-1], quitada.any(axis=1)[::-1]),
            "yz": _png(proy_yz[::-1]),
            "yz_mascara": _contorno(mascara.any(axis=2)[::-1], quitada.any(axis=2)[::-1]),
            "xy_z": zr.start + cz,
            "planos_xy": planos_xy(gris, mascara, quitada),
            "superficie": superficie, "casquetes_quitados": quitados,
            "casquetes": o.get("casquetes"), "salto_lateral_max_um": o.get("salto_lateral_max_um"),
        })
    return {"pila": informe["pila"], "carpeta": procedencia["carpeta"], "serie": informe.get("serie"),
            "variante": variante, "espaciado_um_zyx": [dz, dy, dx], "n_planos": int(etiquetas.shape[0]),
            "refinado": str(carpeta.resolve()), "sha256_refinado": huella(carpeta / "refinado.json"),
            "nucleos": nucleos}


def preparar(destino: Path = DESTINO, variante: str | None = None, salidas: Path = SALIDAS,
             solo_revisar: bool = False, series: tuple[str, ...] | None = None) -> list[dict]:
    """Escribir la página y un archivo de datos por pila; sustituye solo los archivos generados."""
    destino.mkdir(parents=True, exist_ok=True)
    (destino / "pilas").mkdir(exist_ok=True)
    catalogo = []
    for cellpose3d in carpetas_cellpose(salidas):
        if not (cellpose3d / variante_de(cellpose3d, variante) / "refinado.json").is_file():
            continue
        if series and cellpose3d.parent.parent.parent.name not in series:
            continue
        datos = preparar_pila(cellpose3d, variante, solo_revisar)
        if datos is None or not datos["nucleos"]:
            continue
        nombre = cellpose3d.parent.name
        (destino / "pilas" / f"{nombre}.js").write_text(
            "window.datosPila=" + json.dumps(datos, ensure_ascii=False, separators=(",", ":")) + ";\n",
            encoding="utf-8")
        catalogo.append({"pila": datos["pila"], "serie": datos["serie"], "archivo": f"pilas/{nombre}.js",
                         "n": len(datos["nucleos"]), "variante": datos["variante"],
                         "dudosos": sum(n["analisis"] == "revisar" for n in datos["nucleos"])})
        print(f"{datos['pila']}: {len(datos['nucleos'])} núcleos", flush=True)
    (destino / "catalogo.js").write_text(
        "window.catalogo=" + json.dumps(catalogo, ensure_ascii=False) + ";\n", encoding="utf-8")
    for archivo in ("index.html", "recorte.js"):
        shutil.copyfile(WEB / archivo, destino / archivo)
    return catalogo


def restaurar_planos(etiquetas: np.ndarray, origen: np.ndarray, decisiones: dict[int, dict]) -> np.ndarray:
    """Devolver al núcleo los planos de su refinado de origen que caen dentro de los nuevos límites.

    Solo se recuperan vóxeles que el origen asignaba a ese núcleo y que siguen libres;
    nunca se añade nada que no estuviera en el refinado de origen.
    """
    resultado = etiquetas.copy()
    for identificador, decision in decisiones.items():
        if decision["estado"] != "ajustado":
            continue
        z0, z1 = int(decision["z_inicio"]), int(decision["z_fin"])
        for z in range(max(0, z0), min(etiquetas.shape[0], z1 + 1)):
            libre = (origen[z] == identificador) & (resultado[z] == 0)
            if libre.any():
                resultado[z][libre] = identificador
    return resultado


def aplicar_limites(etiquetas: np.ndarray, decisiones: dict[int, dict]) -> np.ndarray:
    """Quitar los planos fuera de [z_inicio, z_fin] o el objeto entero si se descartó."""
    resultado = etiquetas.copy()
    for identificador, decision in decisiones.items():
        objeto = resultado == identificador
        if decision["estado"] == "descartado":
            resultado[objeto] = 0
            continue
        z0, z1 = int(decision["z_inicio"]), int(decision["z_fin"])
        if not 0 <= z0 <= z1 < etiquetas.shape[0]:
            raise ValueError(f"Límites Z inválidos para el núcleo {identificador}: {z0}–{z1}.")
        fuera = np.ones(etiquetas.shape[0], bool)
        fuera[z0:z1 + 1] = False
        objeto[~fuera] = False
        resultado[objeto] = 0
    return resultado


def aplicar(recortes: Path, salidas: Path = SALIDAS) -> list[dict]:
    """Escribir `recorte-manual-<variante>/` junto a cada refinado revisado."""
    registro = json.loads(recortes.read_text(encoding="utf-8"))
    resultados = []
    for pila, datos in registro["pilas"].items():
        carpeta = Path(datos["refinado"])
        informe = json.loads((carpeta / "refinado.json").read_text(encoding="utf-8"))
        if huella(carpeta / "refinado.json") != datos["sha256_refinado"]:
            raise ValueError(f"{pila}: el refinado ha cambiado desde que se prepararon los recortes.")
        verificar(carpeta, informe["archivos"])
        decisiones = {int(k): v for k, v in datos["nucleos"].items() if v["estado"] in ("ajustado", "descartado")}
        # En `sin-casquetes`, los límites pueden llegar hasta el refinado de origen, no más allá.
        origen = Path(informe["origen"]["carpeta"]) if informe.get("metodo") == "sin_casquetes" else None
        if origen is not None:
            informe_origen = json.loads((origen / "refinado.json").read_text(encoding="utf-8"))
            if huella(origen / "refinado.json") != informe["origen"]["sha256_refinado"]:
                raise ValueError(f"{pila}: el refinado de origen ha cambiado.")
            verificar(origen, informe_origen["archivos"])
            limites_origen = {o["id"]: o.get("z_refinado") for o in informe_origen["objetos"]}
            for identificador, decision in decisiones.items():
                permitido = limites_origen.get(identificador)
                if decision["estado"] == "ajustado" and (permitido is None or not (
                        permitido[0] <= int(decision["z_inicio"]) and int(decision["z_fin"]) <= permitido[1])):
                    raise ValueError(f"{pila}: el núcleo {identificador} sale del refinado de origen.")
        espaciado = np.asarray(informe["espaciado_trabajo_um_zyx"], float)
        voxel = float(np.prod(espaciado))
        salida = carpeta.parent / f"recorte-manual-{carpeta.name.removeprefix('refinado-')}"
        if salida.exists() and any(salida.iterdir()):
            raise ValueError(f"La salida {salida} está ocupada; usa una carpeta nueva.")
        filas = {o["id"]: o for o in informe["objetos"]}
        resumen = []
        with TemporaryDirectory(prefix=".recorte-", dir=carpeta.parent) as temporal:
            destino = Path(temporal) / "resultado"
            destino.mkdir()
            for nombre in ("etiquetas-refinadas.tif", "etiquetas-suavizadas.tif"):
                etiquetas = tifffile.imread(carpeta / nombre)
                if origen is not None:
                    etiquetas = restaurar_planos(etiquetas, tifffile.imread(origen / nombre), decisiones)
                recortadas = aplicar_limites(etiquetas, decisiones)
                _tif(destino / nombre, recortadas)
                if nombre == "etiquetas-refinadas.tif":
                    volumenes = ndi.sum_labels(recortadas > 0, recortadas, index=list(decisiones)) if decisiones else []
            for (identificador, decision), voxeles in zip(decisiones.items(), volumenes):
                resumen.append({"id": identificador, **decision,
                                "volumen_antes_um3": filas[identificador]["volumen_refinado_um3"],
                                "volumen_despues_um3": float(voxeles) * voxel})
            resultado = {"metodo": "recorte_manual_z", "pila": pila, "refinado": str(carpeta),
                         "sha256_refinado": datos["sha256_refinado"], "revisor": registro.get("revisor"),
                         "fecha": registro.get("fecha"), "nucleos": resumen,
                         "sin_revisar": sorted(set(int(k) for k in datos["nucleos"]) - set(decisiones)),
                         "archivos": {n: huella(destino / n) for n in
                                      ("etiquetas-refinadas.tif", "etiquetas-suavizadas.tif")}}
            guardar_json(destino / "recorte.json", resultado)
            destino.rename(salida)
        resultados.append(resultado)
        print(f"{pila}: {sum(d['estado'] == 'ajustado' for d in decisiones.values())} ajustados, "
              f"{sum(d['estado'] == 'descartado' for d in decisiones.values())} descartados → {salida}")
    return resultados


def principal(argumentos: list[str] | None = None) -> int:
    interfaz = argparse.ArgumentParser(description="Recorte manual de los planos Z de cada núcleo.")
    modo = interfaz.add_mutually_exclusive_group(required=True)
    modo.add_argument("--preparar", action="store_true", help="Generar la página de recorte.")
    modo.add_argument("--aplicar", type=Path, metavar="RECORTES.JSON", help="Aplicar los recortes descargados.")
    interfaz.add_argument("--variante", help=f"Por defecto `{VARIANTE}`; en HDF `{VARIANTES_POR_SERIE['30-um']}`.")
    interfaz.add_argument("--destino", type=Path, default=DESTINO)
    interfaz.add_argument("--solo-revisar", action="store_true",
                          help="Incluir solo los núcleos marcados para revisión.")
    interfaz.add_argument("--series", nargs="+", metavar="SERIE",
                          help="Carpetas de serie que incluir, por ejemplo 7-um 10-um.")
    opciones = interfaz.parse_args(argumentos)
    try:
        if opciones.preparar:
            catalogo = preparar(opciones.destino, opciones.variante, solo_revisar=opciones.solo_revisar,
                                series=tuple(opciones.series) if opciones.series else None)
            print(f"{sum(c['n'] for c in catalogo)} núcleos en {len(catalogo)} pilas · "
                  f"abrir {opciones.destino / 'index.html'}")
        else:
            aplicar(opciones.aplicar)
    except (ValueError, KeyError, OSError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(principal())
