"""Ejecución de una segmentación 3D en un equipo con más memoria."""

from dataclasses import asdict
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
import warnings

import tifffile

from ..datos.archivos import guardar_json, verificar
from .progreso import VARIABLE_PROGRESO, salida_progreso
from .volumen import Parametros3D, VolumenPreparado

ARCHIVOS_RESULTADO = ("entrada.tif", "exclusion.tif", "etiquetas-propuesta.tif", "flujos.npz", "procedencia.json")
PESOS = "/pesos"
EJECUCIONES = "/ejecuciones"


def _segmentar_en_equipo(entrada: Path, destino: Path, opciones: dict, procedencia: dict,
                        mostrar_progreso: bool) -> dict:
    """La entrada conserva la precisión de la preparación local."""
    import platform
    import resource
    import time

    import torch

    from .volumen import segmentar_preparado

    inicio = time.monotonic()
    preparado = VolumenPreparado(tifffile.imread(entrada / "senal.tif"),
                                 tifffile.imread(entrada / "exclusion.tif").astype(bool),
                                 tuple(procedencia["espaciado_trabajo_um_zyx"]), {})
    torch.cuda.reset_peak_memory_stats()
    resultado = segmentar_preparado(preparado, destino, Parametros3D(**opciones), procedencia,
                                    mostrar_progreso=mostrar_progreso)
    gpu = torch.cuda.get_device_properties(0)
    resultado["ejecucion_remota"] = {
        "gpu": gpu.name, "gpu_memoria_gib": round(gpu.total_memory / 2**30, 2),
        "pico_gpu_asignado_gib": round(torch.cuda.max_memory_allocated() / 2**30, 2),
        "pico_rss_gib": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 2**20, 2),
        "python": platform.python_version(), "plataforma": platform.platform(),
        "cuda": torch.version.cuda, "segundos": round(time.monotonic() - inicio, 1),
    }
    guardar_json(destino / "procedencia.json", resultado)
    return resultado


def ejecutar_remoto(preparado: VolumenPreparado, destino: Path, parametros: Parametros3D,
                    procedencia: dict, *, mostrar_progreso: bool = False) -> dict:
    """Recuperar los resultados verificados en una carpeta nueva."""
    if destino.exists() and (not destino.is_dir() or any(destino.iterdir())):
        raise ValueError(f"La salida {destino} está ocupada; usa una carpeta nueva.")
    try:
        import modal
    except ImportError as error:
        raise RuntimeError("Instala el cliente de ejecución remota en un entorno con Python 3.11 o posterior.") from error
    from tqdm import tqdm

    gpu = os.environ.get("TOPOGRAFIA_GPU", "L40S")
    memoria = int(os.environ.get("TOPOGRAFIA_MEMORIA_GIB", "32"))
    if memoria < 32:
        raise ValueError("La ejecución remota requiere al menos 32 GiB de RAM.")
    imagen = (
        modal.Image.debian_slim(python_version="3.12")
        .pip_install("torch==2.5.1", "torchvision==0.20.1", index_url="https://download.pytorch.org/whl/cu124")
        .pip_install("cellpose==4.2.1.1", "tifffile==2024.12.12", "numpy==2.2.5", "scipy==1.15.3")
        .env({"CELLPOSE_LOCAL_MODELS_PATH": PESOS})
        .add_local_python_source("topografia_celular")
    )
    app = modal.App("topografia-segmentacion-3d")
    pesos = modal.Volume.from_name("topografia-cellpose-pesos", create_if_missing=True)
    archivos = modal.Volume.from_name("topografia-cellpose-resultados", create_if_missing=True)
    ejecucion = uuid4().hex

    entorno = {VARIABLE_PROGRESO: "1"} if os.environ.get(VARIABLE_PROGRESO) == "1" else {}

    @app.function(image=imagen, gpu=gpu, memory=memoria * 1024, cpu=2, timeout=1800, env=entorno,
                  volumes={PESOS: pesos, EJECUCIONES: archivos}, serialized=True, include_source=False)
    def segmentar_pila(identificador: str, opciones: dict, metadatos: dict, barra: bool) -> dict:
        from topografia_celular.cellpose.remoto import _segmentar_en_equipo

        archivos.reload()
        carpeta = Path(EJECUCIONES) / identificador
        resultado = _segmentar_en_equipo(carpeta, carpeta / "salida", opciones, metadatos, barra)
        pesos.commit()
        archivos.commit()
        return resultado

    destino.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".segmentacion-", dir=destino.parent) as temporal:
        carpeta = Path(temporal)
        tifffile.imwrite(carpeta / "senal.tif", preparado.senal, photometric="minisblack",
                         compression="zlib", compressionargs={"level": 1})
        tifffile.imwrite(carpeta / "exclusion.tif", preparado.exclusion.astype("uint8"))
        try:
            print(f"{procedencia['pila']}: preparando ejecución remota en {gpu}, {memoria} GiB de RAM.",
                  flush=True)
            with archivos.batch_upload() as carga:
                for nombre in ("senal.tif", "exclusion.tif"):
                    carga.put_file(carpeta / nombre, f"/{ejecucion}/{nombre}")
            with modal.enable_output(), app.run():
                resultado = segmentar_pila.remote(ejecucion, asdict(parametros), procedencia, mostrar_progreso)
            local = carpeta / "salida"
            local.mkdir()
            with tqdm(ARCHIVOS_RESULTADO, desc="Recuperando resultados", unit="archivo",
                      disable=not mostrar_progreso, file=salida_progreso()) as pendientes:
                for nombre in pendientes:
                    pendientes.set_postfix_str(nombre)
                    with (local / nombre).open("wb") as archivo:
                        archivos.read_file_into_fileobj(f"/{ejecucion}/salida/{nombre}", archivo)
            verificar(local, resultado["archivos"])
            local.rename(destino)
        except modal.exception.Error as error:
            raise RuntimeError(f"Falló la ejecución remota de {procedencia['pila']}: {error}") from error
        finally:
            try:
                archivos.remove_file(f"/{ejecucion}", recursive=True)
            except FileNotFoundError:
                pass
            except modal.exception.Error as error:
                warnings.warn(f"No se pudo limpiar la ejecución {ejecucion}: {error}", stacklevel=2)
    return resultado
