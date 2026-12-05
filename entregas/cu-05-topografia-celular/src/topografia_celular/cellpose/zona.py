"""Zona grabada de cada pila: solo cuentan los núcleos que están sobre los surcos.

En las fibras grabadas, los surcos ocupan una franja de la fibra (unos 240 µm
en G10 según el artículo de referencia). Un campo de microscopio puede incluir
superficie sin grabar a los lados de esa franja, y esos núcleos no responden a
los surcos. Se cuentan como «surco» solo los núcleos cuyo centroide en XY cae
dentro de la zona marcada a mano.

`--preparar` genera una página local con la proyección de máximos de cada pila
y los centroides de sus núcleos admitidos o por revisar. Sobre ella se dibujan
uno o varios polígonos, se marca «todo el campo» o se excluye la pila, y se
descarga `zonas.json`. `--aplicar` valida ese archivo, lo guarda como registro
común y escribe en cada pila qué núcleos quedan dentro.

Los polígonos se guardan en µm sobre la rejilla de trabajo (origen en la
esquina superior izquierda, puntos `[y, x]`). Así no dependen de la reducción
en XY ni de la variante de máscaras. En los controles lisos, la referencia es
el campo completo salvo que se marque otra zona, que es el criterio de «área
equivalente» del artículo de referencia.
"""

from base64 import b64encode
from io import BytesIO
from pathlib import Path
import argparse
import json
import shutil
import sys

import numpy as np
from scipy import ndimage as ndi
import tifffile

from ..configuracion import SALIDAS
from ..datos.archivos import guardar_json, verificar
from .recorte import VARIANTE, VARIANTES_POR_SERIE, carpetas_cellpose, variante_de

WEB = Path(__file__).resolve().parent / "zona_web"
DESTINO = SALIDAS / "datos" / "revision-3d" / "zona-surcos"
REGISTRO = SALIDAS / "datos" / "zonas-surcos.json"
LADO_MAX_PX = 900
MODOS = ("todo", "poligonos", "excluir")


def condicion(cellpose3d: Path) -> str:
    """`surcos` o `controles`, según la carpeta `output/datos/<serie>/<condición>/<pila>/`."""
    return cellpose3d.parent.parent.name


def dentro(punto_yx: tuple[float, float], poligono: list[list[float]]) -> bool:
    """Prueba del rayo par-impar; vale para polígonos cóncavos."""
    y, x = punto_yx
    resultado = False
    for (y0, x0), (y1, x1) in zip(poligono, poligono[1:] + poligono[:1]):
        if (y0 > y) != (y1 > y) and x < x0 + (y - y0) * (x1 - x0) / (y1 - y0):
            resultado = not resultado
    return resultado


def en_zona(punto_yx: tuple[float, float], zona: dict) -> bool:
    """Un núcleo cuenta si la pila no está excluida y su centroide cae en la zona."""
    if zona["modo"] == "excluir":
        return False
    if zona["modo"] == "todo":
        return True
    return any(dentro(punto_yx, poligono) for poligono in zona["poligonos"])


def validar_zona(zona: dict, campo_um_yx: tuple[float, float]) -> dict:
    """Comprobar el modo y que cada polígono tenga al menos tres vértices dentro del campo."""
    modo = zona.get("modo")
    if modo not in MODOS:
        raise ValueError(f"Modo de zona desconocido: {modo!r}.")
    poligonos = zona.get("poligonos") or []
    if modo == "poligonos" and not poligonos:
        raise ValueError("El modo «poligonos» necesita al menos un polígono.")
    if modo != "poligonos" and poligonos:
        raise ValueError(f"El modo «{modo}» no admite polígonos.")
    alto, ancho = campo_um_yx
    limpios = []
    for poligono in poligonos:
        puntos = np.asarray(poligono, dtype=float)
        if puntos.ndim != 2 or puntos.shape[1] != 2 or len(puntos) < 3:
            raise ValueError("Cada polígono necesita al menos tres vértices [y, x].")
        tolerancia = 1e-6 * max(alto, ancho)
        if (not np.all(np.isfinite(puntos)) or puntos.min() < -tolerancia
                or puntos[:, 0].max() > alto + tolerancia or puntos[:, 1].max() > ancho + tolerancia):
            raise ValueError("Hay vértices fuera del campo de la pila.")
        limpios.append([[round(float(y), 3), round(float(x), 3)] for y, x in puntos])
    return {"modo": modo, "poligonos": limpios, "nota": str(zona.get("nota") or "")}


def _campo_um(etiquetas: np.ndarray, procedencia: dict) -> tuple[float, float]:
    """Tamaño del campo en µm a partir de la rejilla de trabajo de las máscaras."""
    _, dy, dx = procedencia["espaciado_trabajo_um_zyx"]
    return etiquetas.shape[1] * dy, etiquetas.shape[2] * dx


def centroides_um(etiquetas: np.ndarray, ids: list[int], espaciado_yx: tuple[float, float]) -> dict:
    """Centroide en XY (µm, centro del píxel) de cada objeto, a partir de todos sus vóxeles."""
    if not ids:
        return {}
    centros = ndi.center_of_mass(etiquetas > 0, etiquetas, index=ids)
    dy, dx = espaciado_yx
    return {i: ((c[1] + 0.5) * dy, (c[2] + 0.5) * dx) for i, c in zip(ids, centros)}


def _objetos(cellpose3d: Path, variante: str) -> tuple[dict, np.ndarray, list[dict]]:
    carpeta = cellpose3d / variante
    informe = json.loads((carpeta / "refinado.json").read_text(encoding="utf-8"))
    verificar(carpeta, informe["archivos"])
    etiquetas = tifffile.imread(carpeta / "etiquetas-refinadas.tif")
    objetos = [o for o in informe["objetos"] if o.get("analisis") in ("admitido", "revisar")]
    return informe, etiquetas, objetos


def _png(gris: np.ndarray) -> str:
    from PIL import Image

    imagen = Image.fromarray(gris)
    if max(imagen.size) > LADO_MAX_PX:
        imagen.thumbnail((LADO_MAX_PX, LADO_MAX_PX), Image.Resampling.LANCZOS)
    buffer = BytesIO()
    imagen.save(buffer, format="PNG", optimize=True)
    return "data:image/png;base64," + b64encode(buffer.getvalue()).decode()


def proyeccion(senal: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Proyección de máximos en dos contrastes: lineal y realzado para ver el scaffold tenue."""
    maximo = np.asarray(senal, dtype=np.float32).max(axis=0)
    bajo, alto = np.percentile(maximo, (1, 99.5))
    normal = np.clip((maximo - bajo) / max(alto - bajo, 1e-6), 0, 1)
    return (normal * 255).astype(np.uint8), (np.sqrt(normal) * 255).astype(np.uint8)


def preparar_pila(cellpose3d: Path, variante: str | None = None) -> dict | None:
    """Imagen y centroides de una pila; None si el refinado la marca como no apta."""
    variante = variante_de(cellpose3d, variante)
    informe, etiquetas, objetos = _objetos(cellpose3d, variante)
    if informe.get("pila_no_apta"):
        return None
    procedencia = json.loads((cellpose3d / "procedencia.json").read_text(encoding="utf-8"))
    _, dy, dx = procedencia["espaciado_trabajo_um_zyx"]
    normal, realzada = proyeccion(tifffile.memmap(cellpose3d / "entrada.tif", mode="r"))
    centros = centroides_um(etiquetas, [o["id"] for o in objetos], (dy, dx))
    return {
        "pila": informe["pila"], "serie": informe.get("serie"), "condicion": condicion(cellpose3d),
        "variante": variante, "campo_um_yx": list(_campo_um(etiquetas, procedencia)),
        "imagen": _png(normal), "imagen_realzada": _png(realzada),
        "nucleos": [{"id": o["id"], "analisis": o["analisis"],
                     "yx_um": [round(centros[o["id"]][0], 2), round(centros[o["id"]][1], 2)]}
                    for o in objetos],
    }


def preparar(destino: Path = DESTINO, variante: str | None = None, salidas: Path = SALIDAS) -> list[dict]:
    """Escribir la página y un archivo de datos por pila; sustituye solo los archivos generados."""
    (destino / "pilas").mkdir(parents=True, exist_ok=True)
    catalogo = []
    for cellpose3d in carpetas_cellpose(salidas):
        if not (cellpose3d / variante_de(cellpose3d, variante) / "refinado.json").is_file():
            continue
        datos = preparar_pila(cellpose3d, variante)
        if datos is None:
            continue
        nombre = cellpose3d.parent.name
        (destino / "pilas" / f"{nombre}.js").write_text(
            "window.datosPila=" + json.dumps(datos, ensure_ascii=False, separators=(",", ":")) + ";\n",
            encoding="utf-8")
        catalogo.append({"pila": datos["pila"], "serie": datos["serie"], "condicion": datos["condicion"],
                         "archivo": f"pilas/{nombre}.js", "n": len(datos["nucleos"])})
        print(f"{datos['pila']} ({datos['condicion']}): {len(datos['nucleos'])} núcleos", flush=True)
    # Primero las pilas con surcos, que son las que necesitan zona.
    catalogo.sort(key=lambda c: (c["condicion"] != "surcos", c["serie"] or "", c["pila"]))
    (destino / "catalogo.js").write_text(
        "window.catalogo=" + json.dumps(catalogo, ensure_ascii=False) + ";\n", encoding="utf-8")
    for archivo in ("index.html", "zona.js"):
        shutil.copyfile(WEB / archivo, destino / archivo)
    return catalogo


def aplicar(zonas: Path, variante: str | None = None, salidas: Path = SALIDAS,
            registro: Path | None = None) -> list[dict]:
    """Guardar el registro común y `zona-surcos.json` en cada pila con los núcleos dentro y fuera.

    Las pilas con surcos que no aparezcan en el archivo quedan sin zona: el
    análisis las debe tratar como pendientes, no como «todo el campo».
    """
    registro = registro or salidas / "datos" / "zonas-surcos.json"
    entrada = json.loads(zonas.read_text(encoding="utf-8"))
    pendientes = dict(entrada["pilas"])
    validadas, resumen = {}, []
    for cellpose3d in carpetas_cellpose(salidas):
        variante_pila = variante_de(cellpose3d, variante)
        if not (cellpose3d / variante_pila / "refinado.json").is_file():
            continue
        informe, etiquetas, objetos = _objetos(cellpose3d, variante_pila)
        pila = informe["pila"]
        if pila not in pendientes:
            continue
        procedencia = json.loads((cellpose3d / "procedencia.json").read_text(encoding="utf-8"))
        zona = validar_zona(pendientes.pop(pila), _campo_um(etiquetas, procedencia))
        _, dy, dx = procedencia["espaciado_trabajo_um_zyx"]
        centros = centroides_um(etiquetas, [o["id"] for o in objetos], (dy, dx))
        dentro_ids = sorted(i for i, c in centros.items() if en_zona(c, zona))
        fuera_ids = sorted(set(centros) - set(dentro_ids))
        validadas[pila] = {**zona, "condicion": condicion(cellpose3d), "serie": informe.get("serie")}
        fila = {"pila": pila, "condicion": condicion(cellpose3d), "modo": zona["modo"],
                "variante": variante_pila, "dentro": dentro_ids, "fuera": fuera_ids}
        guardar_json(cellpose3d / "zona-surcos.json", {**fila, **zona})
        resumen.append(fila)
        print(f"{pila}: {zona['modo']}, {len(dentro_ids)} dentro y {len(fuera_ids)} fuera")
    if pendientes:
        raise ValueError(f"Pilas sin resultados de Cellpose: {', '.join(sorted(pendientes))}.")
    guardar_json(registro, {"version": 1, "unidades": "µm sobre la rejilla de trabajo, puntos [y, x]",
                            "fecha": entrada.get("fecha"), "pilas": validadas})
    return resumen


def principal(argumentos: list[str] | None = None) -> int:
    interfaz = argparse.ArgumentParser(description="Zona grabada de cada pila para filtrar los núcleos.")
    modo = interfaz.add_mutually_exclusive_group(required=True)
    modo.add_argument("--preparar", action="store_true", help="Generar la página para marcar zonas.")
    modo.add_argument("--aplicar", type=Path, metavar="ZONAS.JSON", help="Aplicar las zonas descargadas.")
    interfaz.add_argument("--variante", help=f"Por defecto `{VARIANTE}`; en HDF `{VARIANTES_POR_SERIE['30-um']}`.")
    interfaz.add_argument("--destino", type=Path, default=DESTINO)
    opciones = interfaz.parse_args(argumentos)
    try:
        if opciones.preparar:
            catalogo = preparar(opciones.destino, opciones.variante)
            print(f"{len(catalogo)} pilas · abrir {opciones.destino / 'index.html'}")
        else:
            aplicar(opciones.aplicar, opciones.variante)
            print(f"Registro común: {REGISTRO}")
    except (ValueError, KeyError, OSError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(principal())
