"""Preparar el volumen y abrir la revisión interactiva de núcleos con μSAM."""

import argparse
import json
from pathlib import Path

from ..configuracion import DATOS, SALIDAS, segmentacion_conservada
from .entrada import nombre_pila, preparar as preparar_directa
from .interfaz import abrir
from .preparacion import MODELOS, preparar
from .sesiones import carpeta_nucleo


def ejecutar(argumentos: list[str] | None = None) -> int:
    interfaz = argparse.ArgumentParser(description=__doc__)
    fuente = interfaz.add_mutually_exclusive_group()
    fuente.add_argument("--entrada", type=Path, help="Carpeta de máscaras V1 para el flujo anterior.")
    fuente.add_argument("--pila", help="Carpeta original en data/; abre TIFF directamente sin Cellpose.")
    interfaz.add_argument("--datos", type=Path, default=DATOS)
    interfaz.add_argument("--salida", type=Path)
    interfaz.add_argument("--senal", choices=("ch00", "azul-overlay"), default="ch00",
                          help="Señal TIFF directa. Azul-overlay extrae B y excluye la anotación inferior.")
    interfaz.add_argument("--nucleo", type=int, default=1, help="Núcleo para iniciar o retomar con --pila.")
    interfaz.add_argument("--modelo", choices=MODELOS,
                          help="Encoder μSAM. Conserva el modelo guardado; usa vit_b_lm en una salida nueva.")
    interfaz.add_argument("--resolucion", choices=("nativa", "lote"), default="nativa",
                          help="Usar el DAPI original o la resolución del lote anterior.")
    interfaz.add_argument("--z", type=int, help="Corte inicial; en TIFF directo se propone uno con señal.")
    inicio = interfaz.add_mutually_exclusive_group()
    inicio.add_argument("--propuesta-2d", type=Path)
    inicio.add_argument("--nueva", action="store_true",
                        help="Empezar sin máscaras, puntos ni cajas; conservar los guardados anteriores.")
    interfaz.add_argument("--solo-preparar", action="store_true")
    interfaz.add_argument("--cpu", action="store_true", help="Usar CPU si la GPU no está disponible.")
    opciones = interfaz.parse_args(argumentos)
    datos = opciones.datos.resolve()
    if opciones.pila:
        if opciones.resolucion != "nativa" or opciones.propuesta_2d is not None:
            interfaz.error("La entrada TIFF directa usa resolución nativa y no importa propuestas V1.")
        entrada = (datos / opciones.pila).resolve()
        if not entrada.is_dir() or not entrada.is_relative_to(datos) or entrada == datos:
            interfaz.error("--pila debe identificar una subcarpeta existente de --datos.")
        nombre = nombre_pila(entrada).lower().replace(" ", "-")
        if opciones.salida:
            destino = opciones.salida.resolve()
        else:
            base = SALIDAS / "datos"
            guardadas = [p.parent for p in base.glob("*/*/*/version-2.json") if p.parent.name == nombre]
            if len(guardadas) > 1:
                interfaz.error("Hay varias preparaciones con ese nombre; indica --salida.")
            anterior = segmentacion_conservada(
                SALIDAS, SALIDAS / "segmentacion" / "microsam" / "seleccion" / nombre)
            destino = next(iter(guardadas), base / "seleccion" / nombre)
            if not guardadas and not destino.exists() and anterior.exists():
                destino = anterior
        if destino.is_relative_to(datos) or datos.is_relative_to(destino):
            interfaz.error("La salida debe quedar separada de los originales.")
        carpeta_nucleo(destino, opciones.nucleo)
        informe = preparar_directa(entrada, destino, opciones.senal, opciones.z, modelo=opciones.modelo)
        z = opciones.z if opciones.z is not None else informe["z_referencia"]
        print(f"μSAM preparado: {destino} · núcleo {opciones.nucleo:03d} · Z={z}", flush=True)
        if not opciones.solo_preparar:
            abrir(destino, informe, z, cpu=opciones.cpu, nueva=opciones.nueva, nucleo=opciones.nucleo)
        return 0
    entrada = opciones.entrada or SALIDAS / "segmentacion" / "cellpose" / "umbral-1-1" / "canales-g10"
    entrada = segmentacion_conservada(SALIDAS, entrada).resolve()
    ruta = Path("segmentacion/microsam/v2")
    z = opciones.z if opciones.z is not None else 18
    nativa = opciones.resolucion == "nativa"
    if nativa:
        ruta /= "resolucion-nativa"
    ruta /= entrada.name
    anterior = segmentacion_conservada(SALIDAS, SALIDAS / ruta)
    destino = opciones.salida or (anterior if anterior.exists() else SALIDAS / "datos" / ruta)
    destino = destino.resolve()
    if (destino.is_relative_to(datos) or destino.is_relative_to(entrada)
            or entrada.is_relative_to(destino) or datos.is_relative_to(destino)):
        raise ValueError("V2 debe tener una carpeta separada de las entradas de V1.")
    # Evitar crear una salida para un corte de inicio que no pertenece al lote.
    origen = json.loads((entrada / "procedencia.json").read_text())
    if z not in [r["z_original"] for r in origen["planos"]]:
        raise ValueError(f"El corte Z={z} no pertenece a esta pila; indica --z.")
    informe = preparar(entrada, datos, destino, nativa=nativa, modelo=opciones.modelo)
    print(f"Versión 2 preparada: {destino}", flush=True)
    if not opciones.solo_preparar:
        abrir(destino, informe, z, opciones.propuesta_2d, cpu=opciones.cpu, nueva=opciones.nueva)
    return 0


def principal() -> None:
    try:
        raise SystemExit(ejecutar())
    except (ValueError, RuntimeError, ImportError) as error:
        raise SystemExit(str(error)) from error


if __name__ == "__main__":
    principal()
