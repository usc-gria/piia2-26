"""
CU-03 PIIA2 — Visualizador Clínico & Dataset Explorer en Streamlit.
Extracción y estructuración de información clínica en español (PharmaCoNER / DisTEMIST / SPACCC).
"""

import html
import json
import random
from collections import Counter, defaultdict
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from cu03.corpus import LABEL_TO_TYPE as PHARMA_LABEL_TO_TYPE, find_data_dir, load_split
from cu03.distemist import (
    LABEL_TO_TYPE as DISTEMIST_LABEL_TO_TYPE,
    find_distemist_data_dir,
    load_distemist_split,
)
from cu03.ner import Mention
from cu03.normalization import NOT_APPLICABLE, NormalizationResult
from cu03.pipeline import Pipeline

# -----------------------------------------------------------------------------
# Configuración inicial de Streamlit
# -----------------------------------------------------------------------------
st.set_page_config(
    page_title="CU-03 | Sistema de extracción clínica",
    page_icon="🩺",
    layout="wide",
    initial_sidebar_state="expanded",
)

# -----------------------------------------------------------------------------
# Estilos CSS personalizados
# -----------------------------------------------------------------------------
st.markdown(
    """
    <style>
    /* Estilos para etiquetas de entidades clínicas */
    mark.ent-mark {
        border-radius: 4px;
        padding: 0.18rem 0.45rem;
        margin: 0 0.12rem;
        display: inline-block;
        font-weight: 500;
        border-bottom: 2px solid;
        line-height: 1.4;
    }
    mark.ent-normalizables {
        background-color: rgba(16, 185, 129, 0.18);
        color: #10b981;
        border-color: rgba(16, 185, 129, 0.6);
    }
    mark.ent-proteinas {
        background-color: rgba(14, 165, 233, 0.18);
        color: #0ea5e9;
        border-color: rgba(14, 165, 233, 0.6);
    }
    mark.ent-enfermedad {
        background-color: rgba(244, 63, 94, 0.18);
        color: #f43f5e;
        border-color: rgba(244, 63, 94, 0.6);
    }
    mark.ent-unclear {
        background-color: rgba(168, 85, 247, 0.18);
        color: #a855f7;
        border-color: rgba(168, 85, 247, 0.6);
    }
    mark.ent-no-normalizables {
        background-color: rgba(245, 158, 11, 0.18);
        color: #f59e0b;
        border-color: rgba(245, 158, 11, 0.6);
    }
    .sn-tag {
        font-size: 0.72rem;
        font-family: monospace;
        margin-left: 0.35rem;
        padding: 0.05rem 0.25rem;
        border: 1px solid currentColor;
        border-radius: 3px;
        opacity: 0.85;
    }
    .clinical-narrative {
        font-size: 1.05rem;
        line-height: 1.85;
        padding: 1.5rem;
        background-color: rgba(255, 255, 255, 0.03);
        border: 1px solid rgba(255, 255, 255, 0.1);
        border-radius: 10px;
        font-family: system-ui, -apple-system, sans-serif;
    }
    .badge-pill {
        display: inline-block;
        padding: 0.2rem 0.6rem;
        border-radius: 9999px;
        font-size: 0.75rem;
        font-weight: 600;
        letter-spacing: 0.03em;
    }
    .feature-panel {
        background: rgba(148, 163, 184, 0.06);
        border: 1px solid rgba(148, 163, 184, 0.18);
        border-radius: 12px;
        padding: 1rem 1.1rem;
        margin-bottom: 1rem;
        box-shadow: 0 1px 0 rgba(15, 23, 42, 0.04);
    }
    .tag-cloud {
        display: flex;
        flex-wrap: wrap;
        gap: 0.42rem;
        margin-top: 0.8rem;
    }
    .section-card {
        border: 1px solid rgba(148, 163, 184, 0.18);
        border-radius: 10px;
        background: rgba(15, 23, 42, 0.02);
        padding: 0.75rem 0.9rem;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


# -----------------------------------------------------------------------------
# Funciones de carga y parseo de datos (con caché)
# -----------------------------------------------------------------------------
def _ann_to_dict(a, label_to_type: dict):
    if label_to_type.get(a.label) == "protein":
        return {"id": a.id, "label": a.label, "start": a.start, "end": a.end,
                "text": a.text, "code": None, "norm_status": NOT_APPLICABLE}
    return {"id": a.id, "label": a.label, "start": a.start, "end": a.end, "text": a.text,
            "code": a.code, "norm_status": "matched" if a.code else "not_found"}


@st.cache_data(show_spinner="Cargando y parseando corpus clínico...")
def load_dataset(corpus_key: str, data_dir_str: str):
    """Carga las particiones oficiales del corpus seleccionado."""
    data_dir = Path(data_dir_str)
    is_distemist = corpus_key == "distemist"
    label_to_type = DISTEMIST_LABEL_TO_TYPE if is_distemist else PHARMA_LABEL_TO_TYPE
    splits = ("train", "test") if is_distemist else ("train", "dev", "test")
    loader_fn = load_distemist_split if is_distemist else load_split

    docs = []
    stats = {
        "by_split": Counter(),
        "by_label": Counter(),
        "terms_by_label": defaultdict(Counter),
        "code_counter": Counter(),
        "code_to_names": defaultdict(Counter),
        "entities_per_doc": [],
        "repaired": [],
    }
    bg_dir = data_dir / "background-set" / "background"
    stats["background_docs"] = len(list(bg_dir.glob("*.txt"))) if (not is_distemist and bg_dir.exists()) else 0

    for split_name in splits:
        try:
            split_docs = loader_fn(split_name, data_dir)
        except FileNotFoundError:
            continue
        for d in split_docs:
            ents = [_ann_to_dict(a, label_to_type) for a in d.annotations if label_to_type.get(a.label) is not None]
            stats["by_split"][split_name] += 1
            stats["entities_per_doc"].append(len(ents))
            repaired_list = getattr(d, "repaired", []) or []
            stats["repaired"].extend(f"{d.id} {r}" for r in repaired_list)
            for ent in ents:
                stats["by_label"][ent["label"]] += 1
                stats["terms_by_label"][ent["label"]][ent["text"].lower()] += 1
                if ent["code"]:
                    stats["code_counter"][ent["code"]] += 1
                    stats["code_to_names"][ent["code"]][ent["text"].lower()] += 1
            docs.append({
                "id": d.id,
                "split": split_name,
                "char_length": len(d.text),
                "entities_count": len(ents),
                "entities": ents,
                "raw_text": d.text,
            })
    return docs, stats


@st.cache_resource(show_spinner="Entrenando el pipeline baseline sobre train...")
def get_pipeline(corpus_key: str, data_dir_str: str) -> Pipeline:
    data_dir = Path(data_dir_str)
    if corpus_key == "distemist":
        train_docs = load_distemist_split("train", data_dir)
        return Pipeline.train(train_docs, label_to_type=DISTEMIST_LABEL_TO_TYPE)
    return Pipeline.from_corpus(("train",), data_dir)


def predict_entities(pipe: Pipeline, text: str) -> list:
    mentions = pipe.extract(text)
    out = []
    for i, (m, r) in enumerate(zip(mentions, pipe.normalize(mentions)), 1):
        out.append({"id": f"P{i}", "label": m.label, "start": m.start, "end": m.end, "text": m.text,
                    "code": r.code, "norm_status": r.status, "confidence": m.score})
    return out


def canonical_json(pipe: Pipeline, text: str, entities: list, doc_id) -> dict:
    """Construye y valida el JSON canónico (specs/generacion-json.md) para gold o predicción."""
    mentions = [Mention(e["text"], e["label"], e["start"], e["end"], e.get("confidence")) for e in entities]
    results = [
        NormalizationResult(NOT_APPLICABLE)
        if pipe.label_to_type.get(e["label"]) == "protein"
        else NormalizationResult("matched", "SNOMED_CT", e["code"], pipe.normalizer.display.get(e["code"], e["text"]))
        if e["norm_status"] == "matched" and e["code"] else NormalizationResult(e["norm_status"])
        for e in entities
    ]
    return pipe.build_document(text, mentions, results, doc_id)


def doc_metrics(gold: list, pred: list) -> dict:
    g = {(e["start"], e["end"], e["label"]) for e in gold}
    p = {(e["start"], e["end"], e["label"]) for e in pred}
    tp = len(g & p)
    prec = tp / len(p) if p else 0.0
    rec = tp / len(g) if g else 0.0
    f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
    return {"tp": tp, "fp": len(p - g), "fn": len(g - p), "p": prec, "r": rec, "f1": f1,
            "fp_set": p - g, "fn_set": g - p}


def summarize_case(entities: list[dict]) -> dict:
    """Genera un resumen ejecutivo del caso para la UI del visor clínico."""
    labels = Counter()
    matched = 0
    ambiguous = 0
    missing = 0
    terms = []

    for ent in entities:
        label = ent.get("label")
        if label:
            labels[label] += 1
        status = ent.get("norm_status") or ent.get("normalization_status")
        if status == "matched":
            matched += 1
        elif status == "ambiguous":
            ambiguous += 1
        elif status in {"not_found", None}:
            missing += 1
        text = ent.get("text")
        if text:
            terms.append(text)

    top_terms = [term for term, _ in Counter(t.lower() for t in terms).most_common(5)]
    if labels:
        dominant_label, dominant_count = labels.most_common(1)[0]
        headline = (
            f"Este caso destaca por {dominant_count} menciones de {dominant_label.lower()} "
            f"y un total de {len(entities)} entidades detectadas."
        )
    else:
        headline = "Este caso no ofrece menciones relevantes para el conjunto actual de filtros."

    return {
        "headline": headline,
        "labels": labels,
        "matched": matched,
        "ambiguous": ambiguous,
        "missing": missing,
        "top_terms": top_terms,
    }


def render_term_chips(terms: list[str], color: str = "#6366f1") -> str:
    """Devuelve una nube de tags HTML para mostrar términos destacados del caso."""
    if not terms:
        return ""
    chips = "".join(
        f"<span class='badge-pill' style='background: {color}; color: white; margin: 0.1rem; box-shadow: inset 0 0 0 1px rgba(255,255,255,0.2);'>"
        f"{html.escape(term)}</span>"
        for term in terms
    )
    return f"<div class='tag-cloud'>{chips}</div>"


def render_highlighted_text(raw_text: str, entities: list, active_labels: set) -> str:
    """Inserta marcas HTML para resaltar menciones según los offsets y categorías activas."""
    filtered_entities = [e for e in entities if e["label"] in active_labels]
    if not filtered_entities:
        return f"<div class='clinical-narrative'><p>{html.escape(raw_text).replace(chr(10), '<br>')}</p></div>"

    # Filtrar solapamientos (quedarse con la más larga)
    valid_ents = []
    last_end = -1
    for ent in sorted(filtered_entities, key=lambda x: (x["start"], -(x["end"] - x["start"]))):
        if ent["start"] >= last_end:
            valid_ents.append(ent)
            last_end = ent["end"]

    # Invertir orden para reemplazar de final a principio
    chars = list(raw_text)
    for ent in sorted(valid_ents, key=lambda x: x["start"], reverse=True):
        s, e = ent["start"], ent["end"]
        if s < 0 or e > len(raw_text):
            continue

        label_class = ent["label"].lower().replace("_", "-")
        code_tag = f"<span class='sn-tag'>{html.escape(ent['code'])}</span>" if ent.get("code") else ""
        code_str = ent.get('code') or 'no mapeado'
        title = html.escape(f"{ent['label']} | SNOMED: {code_str} | {ent.get('norm_status', '')}", quote=True)
        open_tag = f"<mark class='ent-mark ent-{label_class}' title='{title}'>"
        close_tag = f"{code_tag}</mark>"

        orig_slice = "".join(chars[s:e])
        escaped_slice = html.escape(orig_slice)
        chars[s:e] = [open_tag + escaped_slice + close_tag]

    rendered = "".join(chars)
    rendered = rendered.replace("\n\n", "</p><p>").replace("\n", "<br>")
    return f"<div class='clinical-narrative'><p>{rendered}</p></div>"


# -----------------------------------------------------------------------------
# Selección de Corpus y Carga principal de datos
# -----------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parent

with st.sidebar:
    st.title("CU-03 | PLN clínico")
    st.caption("Extracción de entidades y normalización a SNOMED CT")
    st.markdown("---")
    selected_corpus_label = st.radio(
        "Corpus clínico",
        ["PharmaCoNER (Fármacos / Proteínas)", "DisTEMIST (Enfermedades)"],
        index=0,
    )
    corpus_key = "distemist" if selected_corpus_label.startswith("DisTEMIST") else "pharmaconer"
    is_distemist = corpus_key == "distemist"

DATA_DIR = str(find_distemist_data_dir(PROJECT_ROOT) if is_distemist else find_data_dir(PROJECT_ROOT))
docs, stats = load_dataset(corpus_key, DATA_DIR)

if not docs:
    download_flag = " --dataset distemist" if is_distemist else ""
    st.error(
        f"No se encontraron datos del corpus en `{DATA_DIR}`.\n\n"
        "Por favor, descarga el dataset ejecutando en tu terminal:\n\n"
        f"```bash\npython scripts/download_datasets.py{download_flag}\n```\n\n"
        "o si usas `uv`:\n\n"
        f"```bash\nuv run python scripts/download_datasets.py{download_flag}\n```"
    )
    st.stop()

pipe = get_pipeline(corpus_key, DATA_DIR)


# -----------------------------------------------------------------------------
# Resto de la Barra Lateral (Sidebar)
# -----------------------------------------------------------------------------
with st.sidebar:
    st.markdown("---")

    # Filtro por Split
    split_options = ["Todos", "train", "test"] if is_distemist else ["Todos", "train", "dev", "test"]
    default_split_idx = 2  # 'test' en DisTEMIST, 'dev' en PharmaCoNER
    selected_split = st.selectbox("Partición oficial", split_options, index=default_split_idx)

    # Filtro de texto / búsqueda
    search_query = st.text_input("Buscar término o ID", value="")

    # Filtrar lista de documentos
    filtered_docs = docs
    if selected_split != "Todos":
        filtered_docs = [d for d in filtered_docs if d["split"] == selected_split]
    if search_query.strip():
        q = search_query.strip().lower()
        filtered_docs = [d for d in filtered_docs if q in d["id"].lower() or q in d["raw_text"].lower()]

    st.write(f"**Casos encontrados:** {len(filtered_docs)} de {len(docs)}")

    # Botones de acceso rápido
    state_key_doc = f"target_doc_id_{corpus_key}"
    base_doc_id = docs[0]["id"] if is_distemist else "S0004-06142006000700013-1"

    col_q1, col_q2 = st.columns(2)
    with col_q1:
        if st.button("Caso base", width="stretch"):
            st.session_state[state_key_doc] = base_doc_id
    with col_q2:
        if st.button("Aleatorio", width="stretch"):
            st.session_state[state_key_doc] = random.choice(filtered_docs or docs)["id"]

    # Selector de documento
    doc_ids = [d["id"] for d in filtered_docs]
    default_id = st.session_state.get(state_key_doc, base_doc_id)
    default_idx = doc_ids.index(default_id) if default_id in doc_ids else 0

    selected_doc_id = st.selectbox(
        "Seleccionar caso clínico",
        doc_ids,
        index=default_idx if doc_ids else 0,
    )
    st.session_state[state_key_doc] = selected_doc_id

    st.markdown("---")
    source = st.radio(
        "Anotaciones mostradas",
        ["Gold (corpus)", "Predicción del pipeline"],
        help="La predicción usa el baseline entrenado solo con la partición train.",
    )

    st.markdown("---")
    st.markdown("##### Categorías a resaltar")
    active_labels = set()
    if is_distemist:
        highlight_enfermedad = st.checkbox("Enfermedades (ENFERMEDAD)", value=True)
        if highlight_enfermedad:
            active_labels.add("ENFERMEDAD")
    else:
        highlight_normalizables = st.checkbox("Fármacos (NORMALIZABLES)", value=True)
        highlight_proteinas = st.checkbox("Proteínas y Genes (PROTEINAS)", value=True)
        if highlight_normalizables:
            active_labels.add("NORMALIZABLES")
        if highlight_proteinas:
            active_labels.add("PROTEINAS")


# -----------------------------------------------------------------------------
# Documento activo
# -----------------------------------------------------------------------------
current_doc = next((d for d in docs if d["id"] == selected_doc_id), docs[0])
gold_entities = current_doc["entities"]
pred_entities = predict_entities(pipe, current_doc["raw_text"])
shown_entities = pred_entities if source.startswith("Predicción") else gold_entities


# -----------------------------------------------------------------------------
# Pestañas Principales (Tabs)
# -----------------------------------------------------------------------------
tab_viewer, tab_live, tab_analytics, tab_about = st.tabs([
    "Visor de casos",
    "Pipeline en vivo",
    "Estadísticas",
    "Arquitectura y caso de uso",
])


# -----------------------------------------------------------------------------
# TAB 1: VISOR CLÍNICO
# -----------------------------------------------------------------------------
with tab_viewer:
    # Cabecera de metadatos del caso
    c1, c2, c3, c4 = st.columns([3, 1, 1, 1])
    with c1:
        st.subheader(f"Informe Clínico: `{current_doc['id']}`")
    with c2:
        st.metric("Partición", current_doc["split"].upper())
    with c3:
        st.metric("Menciones", len(shown_entities))
    with c4:
        st.metric("Longitud", f"{current_doc['char_length']} car.")

    summary = summarize_case(shown_entities)
    st.markdown(
        f"""
        <div class='feature-panel'>
            <strong>Resumen ejecutivo:</strong> {html.escape(summary['headline'])}
            <div class='tag-cloud'>
                <span class='badge-pill' style='background: rgba(16,185,129,0.18); color: #10b981;'>Matched: {summary['matched']}</span>
                <span class='badge-pill' style='background: rgba(168,85,247,0.18); color: #a855f7;'>Ambiguos: {summary['ambiguous']}</span>
                <span class='badge-pill' style='background: rgba(245,158,11,0.18); color: #f59e0b;'>Sin código: {summary['missing']}</span>
            </div>
            {render_term_chips(summary['top_terms'])}
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Leyenda visual
    if is_distemist:
        st.markdown(
            """
            <div style="display:flex; gap: 1rem; flex-wrap: wrap; margin-bottom: 0.8rem; font-size: 0.82rem;">
                <span>🔴 <strong style="color:#f43f5e">ENFERMEDAD</strong> (Enfermedades y diagnósticos mapeables)</span>
            </div>
            """,
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            """
            <div style="display:flex; gap: 1rem; flex-wrap: wrap; margin-bottom: 0.8rem; font-size: 0.82rem;">
                <span>🟢 <strong style="color:#10b981">NORMALIZABLES</strong> (Fármacos mapeables)</span>
                <span>🔵 <strong style="color:#0ea5e9">PROTEINAS</strong> (sin normalización)</span>
            </div>
            """,
            unsafe_allow_html=True,
        )

    if source.startswith("Predicción"):
        if current_doc["split"] == "train":
            st.warning("Este documento pertenece a train: el baseline lo ha visto al entrenar, "
                       "las métricas están infladas. Usa dev o test para analizar errores.")
        dm = doc_metrics(gold_entities, pred_entities)
        k1, k2, k3, k4 = st.columns(4)
        k1.metric("Precisión (doc)", f"{dm['p']:.2f}")
        k2.metric("Recall (doc)", f"{dm['r']:.2f}")
        k3.metric("F1 estricto (doc)", f"{dm['f1']:.2f}")
        k4.metric("FP / FN", f"{dm['fp']} / {dm['fn']}")
        if dm["fp_set"] or dm["fn_set"]:
            with st.expander("Ver errores frente al gold"):
                txt = current_doc["raw_text"]
                st.write("**Falsos positivos:** " + (", ".join(f"`{txt[s:e]}` ({l})" for s, e, l in sorted(dm["fp_set"])) or "—"))
                st.write("**Falsos negativos:** " + (", ".join(f"`{txt[s:e]}` ({l})" for s, e, l in sorted(dm["fn_set"])) or "—"))

    if shown_entities:
        label_summary = Counter(e.get("label") for e in shown_entities if e.get("label"))
        if label_summary:
            st.markdown("##### 🧭 Distribución por tipo de entidad")
            col_labels = st.columns(min(len(label_summary), 4))
            for idx, (label, count) in enumerate(label_summary.most_common(min(len(label_summary), 4))):
                with col_labels[idx]:
                    st.metric(label, count)

    # Contenedor a dos columnas: Texto vs Menciones
    col_text, col_info = st.columns([3, 2])

    with col_text:
        st.markdown("##### Texto clínico anotado")
        highlighted_html = render_highlighted_text(
            current_doc["raw_text"],
            shown_entities,
            active_labels,
        )
        st.markdown(highlighted_html, unsafe_allow_html=True)

    with col_info:
        st.markdown("##### Menciones extraídas y normalización")
        if shown_entities:
            # Tabla de entidades
            df_entities = pd.DataFrame([
                {
                    "Mención": e["text"],
                    "Categoría": e["label"],
                    "Offsets": f"[{e['start']}:{e['end']}]",
                    "SNOMED CT": e["code"] or "—",
                    "Estado": e["norm_status"],
                }
                for e in shown_entities
            ])
            st.dataframe(df_entities, width="stretch", hide_index=True)

            # Inspector interactivo de mención seleccionada
            st.markdown("---")
            st.markdown("##### Inspector de entidad")
            entity_names = [f"#{i+1}: {e['text']} ({e['label']})" for i, e in enumerate(shown_entities)]
            selected_ent_idx = st.selectbox(
                "Seleccionar entidad para inspeccionar:",
                range(len(entity_names)),
                format_func=lambda i: entity_names[i],
            )
            ent_obj = shown_entities[selected_ent_idx]

            st.write(f"**Término exacto:** `{ent_obj['text']}`")
            st.write(f"**Categoría:** `{ent_obj['label']}`")
            st.write(f"**Offsets:** `start={ent_obj['start']}`, `end={ent_obj['end']}` (longitud: {ent_obj['end'] - ent_obj['start']} car.)")
            st.write(f"**Estado de Normalización:** `{ent_obj['norm_status']}`")

            if ent_obj["code"]:
                st.success(f"**Código SNOMED CT:** `{ent_obj['code']}`")
                snomed_url = f"https://browser.ihtsdotools.org/?perspective=full&conceptId1={ent_obj['code']}"
                st.markdown(f"[🌐 Abrir concepto `{ent_obj['code']}` en el SNOMED CT Browser oficial ↗]({snomed_url})")
            else:
                st.info(f"Sin código terminológico unívoco asignado (estado `{ent_obj['norm_status']}`).")
        else:
            st.info("Este caso clínico no contiene menciones anotadas en el subtrack.")

    # Expander con el JSON Canónico según la especificación técnica
    st.markdown("---")
    with st.expander("⚙️ Ver Contrato JSON Canónico (specs/generacion-json.md)", expanded=False):
        canonical = canonical_json(pipe, current_doc["raw_text"], shown_entities, current_doc["id"])
        st.caption("Validado contra el esquema 1.1. Las proteínas se emiten como `protein` con estado "
                   "`not_applicable`; `UNCLEAR` se excluye (ver mapeo en cu03/corpus.py). `display` es la forma más frecuente "
                   "en el corpus, no la descripción SNOMED CT.")
        json_str = json.dumps(canonical, indent=2, ensure_ascii=False)
        st.code(json_str, language="json")
        st.download_button(
            label="💾 Descargar JSON canónico del caso",
            data=json_str,
            file_name=f"{current_doc['id']}_cu03.json",
            mime="application/json",
        )


# -----------------------------------------------------------------------------
# TAB 2: PIPELINE EN VIVO
# -----------------------------------------------------------------------------
with tab_live:
    st.subheader("Procesar un texto clínico")
    st.caption("Usa solo textos sintéticos o de corpus públicos: nunca datos reales de pacientes.")
    if is_distemist:
        sample = ("Varón de 58 años con antecedentes de diabetes mellitus tipo 2 e hipertensión arterial "
                  "que acude por dolor torácico y disnea progresiva.")
    else:
        sample = ("Mujer de 63 años en tratamiento con omeprazol y enoxaparina. Se añadió ácido "
                  "acetilsalicílico y se suspendió la heparina. PSA dentro de la normalidad.")
    live_text = st.text_area("Texto de entrada", value=sample, height=160, key=f"live_text_{corpus_key}")
    if st.button("▶️ Ejecutar pipeline", type="primary"):
        ents = predict_entities(pipe, live_text)
        st.markdown(render_highlighted_text(live_text, ents, active_labels), unsafe_allow_html=True)
        doc_json = canonical_json(pipe, live_text, ents, "texto-libre")
        counts = Counter(e["normalization_status"] for e in doc_json["entities"])
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Menciones detectadas", len(ents))
        c2.metric("matched", counts.get("matched", 0))
        c3.metric("ambiguous", counts.get("ambiguous", 0))
        c4.metric("not_found", counts.get("not_found", 0))
        if ents:
            top_texts = render_term_chips([e["text"] for e in ents[:6]], color="#10b981")
            st.markdown(f"**Términos detectados:** {top_texts}", unsafe_allow_html=True)
        live_json = json.dumps(doc_json, indent=2, ensure_ascii=False)
        st.code(live_json, language="json")
        st.download_button("💾 Descargar JSON", live_json, "texto-libre_cu03.json", "application/json")


# -----------------------------------------------------------------------------
# TAB 3: ANALYTICS & ESTADÍSTICAS DEL CORPUS
# -----------------------------------------------------------------------------
with tab_analytics:
    corpus_title = "DisTEMIST 5.1" if is_distemist else "PharmaCoNER"
    st.subheader(f"Métricas globales del corpus {corpus_title}")

    total_entities = sum(stats["by_label"].values())
    m1, m2, m3, m4 = st.columns(4)
    with m1:
        st.metric("Casos Oro Anotados", len(docs))
    with m2:
        st.metric("Total Menciones", f"{total_entities:,}")
    with m3:
        st.metric("Casos Background", f"{stats['background_docs']:,}" if not is_distemist else "N/A")
    with m4:
        st.metric("Densidad Media", f"{round(total_entities / len(docs), 2)} menciones/caso")

    if stats["repaired"]:
        with st.expander(f"⚠️ {len(stats['repaired'])} anotaciones gold con offsets reparados al cargar"):
            st.code("\n".join(stats["repaired"]))

    st.markdown("---")
    col_chart1, col_chart2 = st.columns(2)

    with col_chart1:
        st.markdown("##### Distribución de menciones por categoría")
        df_cat = pd.DataFrame([
            {"Categoría": cat, "Menciones": count, "Porcentaje": round((count / total_entities) * 100, 1)}
            for cat, count in stats["by_label"].items()
        ]).sort_values("Menciones", ascending=False)

        chart_cat = (
            alt.Chart(df_cat)
            .mark_bar(cornerRadius=6)
            .encode(
                x=alt.X("Menciones:Q", title="Total menciones"),
                y=alt.Y("Categoría:N", sort="-x", title="Categoría"),
                color=alt.Color("Categoría:N", legend=None),
                tooltip=["Categoría", "Menciones", "Porcentaje"],
            )
            .properties(height=260)
        )
        st.altair_chart(chart_cat, width="stretch")

    with col_chart2:
        st.markdown("##### Casos por partición oficial")
        df_splits = pd.DataFrame([
            {"Partición": sp.upper(), "Documentos": count}
            for sp, count in stats["by_split"].items()
        ])
        chart_split = (
            alt.Chart(df_splits)
            .mark_bar(cornerRadius=6, color="#6366f1")
            .encode(
                x=alt.X("Documentos:Q", title="Número de casos"),
                y=alt.Y("Partición:N", sort="-x"),
                tooltip=["Partición", "Documentos"],
            )
            .properties(height=260)
        )
        st.altair_chart(chart_split, width="stretch")

    st.markdown("---")
    col_terms, col_codes = st.columns(2)

    with col_terms:
        main_label = "ENFERMEDAD" if is_distemist else "NORMALIZABLES"
        terms_title = (
            "##### Top enfermedades más frecuentes (ENFERMEDAD)"
            if is_distemist
            else "##### Top fármacos más frecuentes (NORMALIZABLES)"
        )
        col_term_name = "Enfermedad / Diagnóstico" if is_distemist else "Fármaco / Sustancia"

        st.markdown(terms_title)
        top_norm_terms = stats["terms_by_label"][main_label].most_common(12)
        df_top_terms = pd.DataFrame(top_norm_terms, columns=[col_term_name, "Frecuencia"])
        chart_terms = (
            alt.Chart(df_top_terms)
            .mark_bar(cornerRadius=5, color="#f43f5e" if is_distemist else "#10b981")
            .encode(
                x=alt.X("Frecuencia:Q", title="Apariciones en el corpus"),
                y=alt.Y(f"{col_term_name}:N", sort="-x"),
                tooltip=[col_term_name, "Frecuencia"],
            )
            .properties(height=350)
        )
        st.altair_chart(chart_terms, width="stretch")

    with col_codes:
        st.markdown("##### Top códigos SNOMED CT asignados")
        top_codes_data = []
        for code, count in stats["code_counter"].most_common(12):
            rep_term = stats["code_to_names"][code].most_common(1)[0][0] if stats["code_to_names"][code] else "—"
            top_codes_data.append({
                "Código SNOMED": str(code),
                "Concepto Representativo": rep_term.title(),
                "Asignaciones": count,
            })
        df_top_codes = pd.DataFrame(top_codes_data)
        chart_codes = (
            alt.Chart(df_top_codes)
            .mark_bar(cornerRadius=5, color="#818cf8")
            .encode(
                x=alt.X("Asignaciones:Q", title="Total asignaciones"),
                y=alt.Y("Código SNOMED:N", sort="-x"),
                tooltip=["Código SNOMED", "Concepto Representativo", "Asignaciones"],
            )
            .properties(height=350)
        )
        st.altair_chart(chart_codes, width="stretch")


# -----------------------------------------------------------------------------
# TAB 4: ACERCA DEL PROYECTO & ARQUITECTURA
# -----------------------------------------------------------------------------
with tab_about:
    st.subheader("Caso de Uso CU-03 PIIA2")
    st.markdown(
        """
        ### Extracción y estructuración de información clínica en español mediante PLN
        - **Entidad colaboradora:** [DIH DATAlife](https://dihdatalife.com/) (Digital Innovation Hub).
        - **Tutora:** Gema Novo Rego (`gema@dihdatalife.com`).
        - **Problema de negocio:** El **80% de la información clínica** en los hospitales está en texto libre no estructurado (informes de alta, consultas). Esto impide su explotación estadística, análisis masivo y uso secundario en investigación.
        - **Referente asistencial:** El **SERGAS** avanza hacia la estructuración mediante el sistema **IANUS**, agrupando por problemas de salud y utilizando servidores terminológicos basados en **SNOMED CT**.

        ---
        ### Pipeline Arquitectónico por Etapas
        1. **Entrada de Texto Clínico:** Casos clínicos de revistas biomédicas en español (corpus SPACCC, sin datos personales sensibles).
        2. **Extracción de Entidades (NER):** Detección de fármacos, enfermedades, síntomas y procedimientos con offsets de caracteres exactos.
        3. **Normalización Terminológica:** Mapeo a identificadores de **SNOMED CT** y **CIE-10-ES**.
        4. **Salida Estructurada Canónica:** Generación y validación de esquemas **JSON** e interoperabilidad con recursos **HL7 FHIR**.

        **Implementado (camino crítico):** cargador BRAT / DisTEMIST TSV → NER baseline de diccionario → normalización conservadora
        a SNOMED CT (`matched` / `ambiguous` / `not_found`) → JSON canónico validado → evaluación
        (`python scripts/evaluate.py` / `python scripts/evaluate_distemist.py`). FHIR queda como ampliación.
        """
    )