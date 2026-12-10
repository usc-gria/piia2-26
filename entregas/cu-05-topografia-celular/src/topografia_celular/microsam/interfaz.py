"""Ventana de revisión 3D en Napari y controles compartidos con el piloto 2D."""

from importlib import metadata
import json
import os
from pathlib import Path

import numpy as np
import tifffile

from ..configuracion import TEMPORALES
from ..datos.archivos import huella
from .caja import limite_primer_contorno
from .preparacion import revisar_cache
from .segmentacion_manual import pixeles_por_corte, segmentacion_manual
from .sesiones import ETIQUETAS_REVISION, ErrorAdmision, guardar, iniciar, recuperar, siguiente_nucleo


def alternar(capa) -> None:
    """Cambiar el próximo punto sin reclasificar los que siguen seleccionados."""
    propiedades = dict(capa.current_properties)
    etiqueta = propiedades["label"][0]
    capa.selected_data = set()
    propiedades["label"] = np.array(["negative" if etiqueta == "positive" else "positive"])
    capa.current_properties = propiedades
    capa.refresh()


def contornos_mascara(mascara):
    """Convertir la máscara a contornos XY ligeros, identificados por su corte Z."""
    from skimage.measure import find_contours

    contornos = []
    for z in np.flatnonzero(mascara.any(axis=(1, 2))):
        plano = mascara[z]
        y, x = np.nonzero(plano)
        y0, x0 = y.min(), x.min()
        recorte = plano[y0:y.max() + 1, x0:x.max() + 1] != 0
        # Un margen de fondo cierra incluso los contornos que tocan el borde de la imagen.
        for borde in find_contours(np.pad(recorte, 1), .5):
            contornos.append(np.column_stack((np.full(len(borde), z), borde + (y0 - 1, x0 - 1))))
    return contornos


def mostrar_guardados(capa, contornos, activo):
    """Mostrar las revisiones guardadas de los otros núcleos sin cargar sus puntos."""
    caminos = [borde for identificador, formas in contornos.items()
               if identificador != activo for borde in formas]
    capa.data = []
    if caminos:
        capa.add_paths(caminos, edge_width=1.35, edge_color="#ffbd59", face_color="transparent")
    capa.editable = False


def organizar_panel(anotador, guardado) -> None:
    """Reunir los controles en un dock ampliable con desplazamiento vertical."""
    from qtpy.QtCore import Qt
    from qtpy.QtWidgets import QDockWidget, QGroupBox, QLayout, QMainWindow, QSizePolicy, QVBoxLayout

    contenido = anotador.widget()
    grupo = QGroupBox("Versión 2 · guardar y comparar")
    distribucion = QVBoxLayout(grupo)
    distribucion.addWidget(guardado.native)
    contenido.layout().insertWidget(0, grupo)
    # Conservar la altura mínima de los controles y desplazar el contenido
    # cuando no cabe, en vez de comprimirlo entre dos docks apilados.
    contenido.layout().setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
    anotador.setWidgetResizable(True)
    anotador.setMinimumWidth(340)
    anotador.setMaximumHeight(16777215)
    anotador.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    dock = anotador.parentWidget()
    while dock is not None and not isinstance(dock, QDockWidget):
        dock = dock.parentWidget()
    if dock is not None:
        dock.setMinimumWidth(360)
        dock.setMaximumHeight(16777215)
        dock.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        principal = dock.parentWidget()
        if isinstance(principal, QMainWindow):
            principal.resizeDocks([dock], [440], Qt.Orientation.Horizontal)


def restaurar_anotaciones(visor, puntos, formas, mascara: np.ndarray, sesion: dict) -> None:
    """Cargar la máscara y las indicaciones de la misma revisión."""
    visor.layers["current_object"].data = mascara
    indicaciones = sesion.get("puntos", {"coordenadas": [], "etiquetas": []})
    puntos.data = np.asarray(indicaciones["coordenadas"], dtype=float).reshape(-1, 3)
    puntos.properties = {"label": np.asarray(indicaciones["etiquetas"], dtype=str)}
    for caja in sesion.get("cajas", []):
        formas.add(np.asarray(caja["vertices"]), shape_type=caja["tipo"])


def abrir(destino: Path, informe: dict, z: int, propuesta_2d: Path | None = None,
          cpu: bool = False, nueva: bool = False, nucleo: int | None = None) -> None:
    """Abrir el anotador volumétrico, recuperando el progreso independiente de V2."""
    os.environ["MICROSAM_CACHEDIR"] = str(TEMPORALES / "modelos" / "micro-sam")
    import napari
    from magicgui import magicgui
    from micro_sam.sam_annotator import annotator_3d
    from micro_sam.sam_annotator._state import AnnotatorState
    from napari.utils.notifications import show_info, show_warning

    mascara, sesion = iniciar(destino, informe, z, propuesta_2d, nueva, nucleo)

    senal = destino / informe.get("archivo_senal", "dapi.tif")
    # Cada encoder necesita sus propios embeddings, aunque la imagen sea idéntica.
    cache = TEMPORALES / "modelos" / "micro-sam" / "volumenes" / huella(senal) / informe["modelo"]
    anterior = revisar_cache(cache / "embeddings.zarr")
    if anterior is not None:
        print(f"Caché incompleta conservada en {anterior}. Recalculando embeddings.", flush=True)
    print(f"Preparando embeddings con {informe['modelo']}; la ventana se abrirá al terminar.", flush=True)
    visor = annotator_3d(tifffile.imread(senal),
                         embedding_path=str(cache / "embeddings.zarr"), model_type=informe["modelo"],
                         prefer_decoder=False, return_viewer=True, device="cpu" if cpu else None)
    visor.title = f"V2 · μSAM 3D · {informe['pila']} · {informe['modelo']}"
    if (destino / "cellpose-v1.tif").is_file():
        visor.add_labels(tifffile.imread(destino / "cellpose-v1.tif"),
                         name=("V1 Cellpose (referencia reescalada)" if informe.get("resolucion") == "nativa"
                               else "V1 Cellpose (comparación por corte)"), opacity=.35, visible=False)
    # El anotador usa índices Z en algunos controles nativos. Mantener la rejilla
    # en píxeles evita confundir un número de corte con su posición en micrómetros.
    # Las exportaciones 3D sí usan los tres espaciados físicos del manifiesto.
    visor.dims.axis_labels = ("Z · corte", "Y · píxeles", "X · píxeles")
    puntos = visor.layers["point_prompts"]
    formas = visor.layers["prompts"]
    if mascara is not None:
        restaurar_anotaciones(visor, puntos, formas, mascara, sesion)
    indice = sesion.get("indice_z", informe["z_originales"].index(z))
    visor.dims.set_current_step(0, indice)
    visor.layers.selection.active = puntos
    puntos.mode = "add"
    puntos.selected_data = set()
    # Los círculos son marcadores visuales, no regiones de inclusión/exclusión.
    # El tamaño nativo de μSAM (12 px) oculta mucho borde en estas imágenes estrechas.
    puntos.size = 3
    puntos.current_size = 3
    formas.edge_width = 1
    formas.current_edge_width = 1
    puntos.current_properties = {"label": np.array(["positive"])}

    @visor.bind_key("t", overwrite=True)
    @puntos.bind_key("t", overwrite=True)
    def cambiar_tipo(evento):
        alternar(puntos)

    estado = AnnotatorState()
    propagacion = estado.widgets["segment_nd"]
    ajustes = sesion.get("propagacion", {})
    propagacion.projection_dropdown.setCurrentText(ajustes.get("projection", "mask"))
    propagacion.iou_threshold_param.setValue(ajustes.get("iou_threshold", .5))
    propagacion.box_extension_param.setValue(ajustes.get("box_extension", .05))
    pesos = TEMPORALES / "modelos" / "micro-sam" / "models" / informe["modelo"]
    resumen_pesos = huella(pesos)
    estado_guardado = None
    contornos = {}
    pixeles_guardados = {}
    revision_inicial = "admitida" if nucleo is not None else "pendiente"

    @magicgui(call_button="Guardar V2 y vista 3D",
              suavizar={"label": "Comparar suavizado"},
              revision={"label": "Revisión", "choices": [(etiqueta, clave)
                                                        for clave, etiqueta in ETIQUETAS_REVISION.items()]},
              nota={"label": "Nota de revisión"},
              sigma_um={"label": "Sigma (µm)", "min": .01, "max": 2., "step": .01})
    def guardar_sesion(suavizar: bool = False, sigma_um: float = .15,
                       revision: str = "pendiente", nota: str = ""):
        from qtpy.QtCore import QEventLoop
        from qtpy.QtWidgets import QApplication

        panel.enabled = False
        try:
            if estado_guardado is not None:
                estado_guardado.value = f"Guardando núcleo {nucleo:03d}…"
            QApplication.processEvents(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)
            actual = {
                "estado_revision": revision, "nota": nota,
                "puntos": {"coordenadas": puntos.data.tolist(),
                           "etiquetas": np.asarray(puntos.properties["label"]).tolist()},
                "cajas": [{"tipo": tipo, "vertices": np.asarray(vertices).tolist()}
                          for tipo, vertices in zip(formas.shape_type, formas.data)],
                "indice_z": int(visor.dims.current_step[0]),
                "propuesta_2d": sesion.get("propuesta_2d"),
                "propagacion": {k: getattr(propagacion, k)
                                for k in ("projection", "iou_threshold", "box_extension")},
                "versiones": {p: metadata.version(p) for p in ("micro_sam", "napari", "torch", "scipy", "plotly")},
                "sha256_pesos": resumen_pesos,
                "dispositivo": str(estado.predictor.device),
            }
            carpeta = guardar(destino, visor.layers["current_object"].data, actual,
                              sigma_um=sigma_um if suavizar else None, nucleo=nucleo)
            registro = json.loads((carpeta / "sesion.json").read_text())
            if "tipo_limite_xy" in registro:
                capa = visor.layers["current_object"]
                limite = limite_primer_contorno(zip(formas.shape_type, formas.data), capa.data.shape[1:])
                limite.recortar(capa.data)
                capa.refresh()
            if estado_guardado is not None:
                volumen = visor.layers["current_object"].data
                contornos[nucleo] = contornos_mascara(volumen)
                if revision == "excluida":
                    pixeles_guardados.pop(nucleo, None)
                else:
                    pixeles_guardados[nucleo] = pixeles_por_corte(volumen)
                estado_guardado.value = f"Guardado: núcleo {nucleo:03d} · {carpeta.name}"
            if registro.get("estado_exportacion") == "error":
                show_warning("Máscara y puntos guardados; la vista necesita revisión: " + registro["error_exportacion"])
            show_info(f"V2 guardada: {carpeta}. Abre indice-3d.html para girarla.")
            return carpeta
        except ErrorAdmision as error:
            if estado_guardado is not None:
                estado_guardado.value = "Revisa el estado del núcleo."
            show_warning(f"{error} Puedes guardarlo como Revisada con incidencias.")
        except Exception as error:
            if estado_guardado is not None:
                estado_guardado.value = "No se pudo guardar: " + str(error)
            print(f"No se pudo guardar el núcleo {nucleo}: {type(error).__name__}: {error}", flush=True)
            show_warning(str(error))
        finally:
            panel.enabled = True

    guardar_sesion.revision.value = sesion.get("estado_revision", revision_inicial)
    guardar_sesion.nota.value = sesion.get("nota", "")
    panel = guardar_sesion
    if nucleo is not None:
        from magicgui.widgets import Container, Label, PushButton, SpinBox
        from micro_sam.sam_annotator.util import clear_annotations

        # Las capas que lee μSAM conservan sus nombres y sus datos de trabajo.
        referencia = visor.add_shapes(ndim=3, name="Núcleos guardados")
        visor.layers.move(visor.layers.index(referencia), visor.layers.index("current_object"))
        for carpeta in sorted((destino / "nucleos").glob("nucleo-*")):
            sufijo = carpeta.name.removeprefix("nucleo-")
            if not sufijo.isdecimal() or int(sufijo) < 1:
                continue
            identificador = int(sufijo)
            try:
                guardada, registro = recuperar(destino, identificador)
                if guardada is not None:
                    contornos[identificador] = contornos_mascara(guardada)
                    if registro["estado_revision"] != "excluida":
                        pixeles_guardados[identificador] = pixeles_por_corte(guardada)
                del guardada
            except (OSError, ValueError, KeyError) as error:
                show_warning(f"No se pudo mostrar el núcleo guardado {identificador:03d}: {error}")
        mostrar_guardados(referencia, contornos, nucleo)
        visor.layers.selection.active = puntos
        puntos.mode = "add"

        etiqueta = Label(value=f"Núcleo actual: {nucleo:03d}")
        siguiente = PushButton(text="Guardar y siguiente núcleo")
        numero = SpinBox(value=nucleo, min=1, max=100000, label="Núcleo para retomar")
        cargar = PushButton(text="Guardar y abrir ese núcleo")
        parada = PushButton(text="Marcar parada en este corte")
        parada.tooltip = "Úsalo solo en un corte donde el núcleo ya no aparece; vuelve a propagar después."
        estado_guardado = Label(value="Listo. Guarda antes de cerrar la ventana.")
        panel = Container(widgets=[etiqueta, guardar_sesion, siguiente, numero, cargar, parada, estado_guardado])
        estado.widgets["commit"].hide()

        def marcar_parada():
            corte = int(visor.dims.current_step[0])
            coordenadas = np.asarray(puntos.data).reshape(-1, 3)
            etiquetas = np.asarray(puntos.properties["label"], dtype=str).copy()
            if (np.any(np.isclose(coordenadas[:, 0], corte))
                    or any(np.any(np.isclose(np.asarray(v)[:, 0], corte)) for v in formas.data)):
                show_warning("Este corte ya tiene indicaciones. Elige un corte sin núcleo y sin puntos ni cajas.")
                return
            positivas = coordenadas[etiquetas == "positive"]
            if not len(positivas):
                show_warning("Coloca primero un positivo en el núcleo para fijar su posición XY.")
                return
            # μSAM interpreta un único negativo, sin cajas, como parada del objeto en ese Z.
            puntos.data = np.concatenate((coordenadas, [[corte, *positivas[0, 1:]]]))
            puntos.properties = {"label": np.concatenate((etiquetas, ["negative"]))}
            puntos.selected_data = set()
            puntos.current_properties = {"label": np.array(["positive"])}
            show_info(f"Parada marcada en Z={corte}. Vuelve a Segment All Slices para aplicarla.")

        parada.clicked.connect(marcar_parada)

        def cambiar_nucleo(identificador):
            nonlocal nucleo, sesion
            # Si hay trabajo, guardarlo antes de cambiar. Un fallo conserva todas las capas.
            if visor.layers["current_object"].data.any() or len(puntos.data) or len(formas.data):
                if guardar_sesion() is None:
                    return
            if identificador == nucleo:
                show_info(f"El núcleo {nucleo:03d} ya está abierto; su trabajo se ha guardado.")
                return
            mascara_nueva, nueva_sesion = recuperar(destino, identificador)
            with formas.events.data.blocker():
                clear_annotations(visor)
                estado.z_range = None
                nucleo, sesion = identificador, nueva_sesion
                if mascara_nueva is not None:
                    restaurar_anotaciones(visor, puntos, formas, mascara_nueva, sesion)
                    visor.dims.set_current_step(0, sesion.get("indice_z", indice))
            mostrar_guardados(referencia, contornos, nucleo)
            ajustes = sesion.get("propagacion", {})
            propagacion.projection_dropdown.setCurrentText(ajustes.get("projection", "mask"))
            propagacion.iou_threshold_param.setValue(ajustes.get("iou_threshold", .5))
            propagacion.box_extension_param.setValue(ajustes.get("box_extension", .05))
            guardar_sesion.revision.value = sesion.get("estado_revision", revision_inicial)
            guardar_sesion.nota.value = sesion.get("nota", "")
            guardar_sesion.suavizar.value = False
            puntos.current_properties = {"label": np.array(["positive"])}
            puntos.mode = "add"
            visor.layers.selection.active = puntos
            etiqueta.value = f"Núcleo actual: {nucleo:03d}"
            numero.value = nucleo
            visor.title = f"μSAM · {informe['pila']} · {informe['modelo']} · núcleo {nucleo:03d}"
            estado_guardado.value = f"Núcleo {nucleo:03d} preparado."
            show_info(f"Núcleo {nucleo:03d} abierto.")

        siguiente.clicked.connect(lambda: cambiar_nucleo(siguiente_nucleo(destino, nucleo)))
        cargar.clicked.connect(lambda: cambiar_nucleo(numero.value))

        @visor.bind_key("c", overwrite=True)
        def guardar_seleccion(evento):
            guardar_sesion()

        visor.title = f"μSAM · {informe['pila']} · {informe['modelo']} · núcleo {nucleo:03d}"
    organizar_panel(estado.annotator, panel)
    if nueva:
        print("Sesión nueva: coloca tus puntos antes de segmentar o propagar.", flush=True)
    print(f"V2: {destino}\nCada guardado crea una propuesta nueva, sin sobrescribir las anteriores.", flush=True)
    if nucleo is not None:
        with segmentacion_manual(estado.predictor, formas, puntos, informe["forma_zyx"][1:],
                                 pixeles_guardados, lambda: nucleo):
            napari.run()
    else:
        napari.run()
