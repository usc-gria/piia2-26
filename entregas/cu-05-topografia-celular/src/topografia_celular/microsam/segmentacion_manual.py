"""Usar contornos manuales y separar el núcleo activo de los ya guardados."""

from contextlib import contextmanager
from types import SimpleNamespace

import numpy as np
from scipy.ndimage import label

from .caja import contornos_por_corte, limite_primer_contorno, rasterizar_contorno


def pixeles_por_corte(volumen):
    """Guardar índices dispersos para excluir los núcleos sin duplicar volúmenes."""
    return {z: np.flatnonzero(volumen[z]) for z in np.flatnonzero(volumen.any(axis=(1, 2)))}


@contextmanager
def segmentacion_manual(predictor, formas, puntos, forma_yx, guardados, nucleo_actual):
    """Aplicar las restricciones durante la segmentación de cortes y su propagación."""
    from micro_sam import multi_dimensional_segmentation as mult
    from micro_sam.sam_annotator import _widgets, util

    segmentar = util.prompt_segmentation
    obtener_puntos = util.point_layer_to_prompts
    obtener_formas = util.shape_layer_to_prompts
    propagar = mult.segment_from_mask
    preparar_semillas = util.segment_slices_with_prompts
    propagar_volumen = mult.segment_mask_in_volume
    propagar_widget = _widgets.segment_mask_in_volume
    preparando_semillas = False

    def acotar(mascara, z):
        limite = limite_primer_contorno(zip(formas.shape_type, formas.data), forma_yx)
        if limite is not None:
            limite.recortar(mascara)
        contorno = contornos_por_corte(zip(formas.shape_type, formas.data)).get(z)
        if contorno is not None:
            rasterizar_contorno(*contorno, tuple(forma_yx)).recortar(mascara)

    def excluir_guardados(mascara, z):
        for identificador, planos in guardados.items():
            if identificador != nucleo_actual() and z in planos:
                for plano in mascara.reshape(-1, *forma_yx):
                    plano.flat[planos[z]] = 0

    def formas_del_corte(capa, forma, i=None, track_id=None):
        if capa is not formas or i is None or track_id is not None:
            return obtener_formas(capa, forma, i, track_id)
        contorno = contornos_por_corte(zip(formas.shape_type, formas.data)).get(i)
        if contorno is None:
            return [], []
        limite = rasterizar_contorno(*contorno, tuple(forma))
        if not limite.interior.any():
            return [], []
        y, x = limite.region
        # Si no hay puntos positivos, esta caja permite iniciar con una forma sola.
        return [np.array([y.start, x.start, y.stop - 1, x.stop - 1])], [None]

    def puntos_del_corte(capa, i=None, track_id=None, with_stop_annotation=True):
        if capa is puntos and i in contornos_por_corte(zip(formas.shape_type, formas.data)):
            with_stop_annotation = False
        return obtener_puntos(capa, i, track_id, with_stop_annotation=with_stop_annotation)

    def segmentar_corte(modelo, coordenadas, etiquetas, cajas, mascaras, forma, *args, i=None, **opciones):
        if modelo is not predictor or i is None:
            return segmentar(modelo, coordenadas, etiquetas, cajas, mascaras, forma, *args, i=i, **opciones)
        if (etiquetas == 1).any():
            cajas, mascaras = [], []
        resultado = segmentar(modelo, coordenadas, etiquetas, cajas, mascaras, forma,
                              *args, i=i, **opciones)
        if resultado is None:
            return np.zeros(forma, dtype=np.uint8) if len(coordenadas) or cajas else None
        excluir_guardados(resultado, i)
        positivos = np.rint(coordenadas[etiquetas == 1]).astype(int)
        if len(positivos):
            positivos = positivos[((positivos >= 0) & (positivos < forma)).all(axis=1)]
            componentes, _ = label(resultado, structure=np.ones((3, 3), dtype=bool))
            elegidos = np.unique(componentes[tuple(positivos.T)])
            resultado[~np.isin(componentes, elegidos[elegidos != 0])] = 0
        if not preparando_semillas:
            acotar(resultado, i)
        return resultado

    def propagar_corte(modelo, mascara, *args, i=None, **opciones):
        resultado = propagar(modelo, mascara, *args, i=i, **opciones)
        if modelo is predictor and i is not None:
            prediccion = resultado[0] if opciones.get("return_all") else resultado
            excluir_guardados(prediccion, i)
        return resultado

    def segmentar_semillas(modelo, indicaciones, cajas, *args, **opciones):
        nonlocal preparando_semillas
        if modelo is not predictor:
            return preparar_semillas(modelo, indicaciones, cajas, *args, **opciones)
        if cajas is formas and np.any(indicaciones.properties["label"] == "positive"):
            # Una forma dibujada para limitar otro corte no añade una semilla al volumen.
            cajas = SimpleNamespace(data=[], shape_type=[])
        preparando_semillas = True
        try:
            return preparar_semillas(modelo, indicaciones, cajas, *args, **opciones)
        finally:
            preparando_semillas = False

    def segmentar_volumen(mascara, modelo, *args, **opciones):
        volumen, rango = propagar_volumen(mascara, modelo, *args, **opciones)
        if modelo is predictor:
            # La propagación usa las máscaras sin recorte; las formas limitan solo la salida.
            contornos = contornos_por_corte(zip(formas.shape_type, formas.data))
            if contornos:
                rasterizar_contorno(*next(iter(contornos.values())), tuple(forma_yx)).recortar(volumen)
                for z, contorno in contornos.items():
                    if z is not None and 0 <= z < len(volumen):
                        rasterizar_contorno(*contorno, tuple(forma_yx)).recortar(volumen[z])
        return volumen, rango

    util.prompt_segmentation = segmentar_corte
    util.shape_layer_to_prompts = formas_del_corte
    util.point_layer_to_prompts = puntos_del_corte
    util.segment_slices_with_prompts = segmentar_semillas
    mult.segment_from_mask = propagar_corte
    mult.segment_mask_in_volume = segmentar_volumen
    _widgets.segment_mask_in_volume = segmentar_volumen
    try:
        yield
    finally:
        util.prompt_segmentation = segmentar
        util.shape_layer_to_prompts = obtener_formas
        util.point_layer_to_prompts = obtener_puntos
        util.segment_slices_with_prompts = preparar_semillas
        mult.segment_from_mask = propagar
        mult.segment_mask_in_volume = propagar_volumen
        _widgets.segment_mask_in_volume = propagar_widget
