"""Cobertura del cargador TSV y del flujo de enfermedades DisTEMIST."""

import csv
from pathlib import Path

from cu03.corpus import Annotation, Document
from cu03.distemist import LABEL_TO_TYPE, load_distemist_split
from cu03.pipeline import Pipeline
from cu03.schema import SCHEMA_VERSION


def _write_tsv(path: Path, fieldnames: list[str], rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames, delimiter="\t")
        writer.writeheader()
        writer.writerows(rows)


def test_cargador_distemist_offsets_y_codigos_unicos(tmp_path):
    root = tmp_path / "distemist_zenodo"
    (root / "training" / "text_files").mkdir(parents=True)
    (root / "training" / "text_files" / "caso-1.txt").write_text(
        "Diabetes mellitus y EPOC.", encoding="utf-8", newline="",
    )
    mention_fields = ["filename", "mark", "label", "off0", "off1", "span"]
    _write_tsv(root / "training" / "subtrack1_entities" / "distemist_subtrack1_training_mentions.tsv",
               mention_fields, [
                   {"filename": "caso-1", "mark": "T1", "label": "ENFERMEDAD",
                    "off0": "0", "off1": "17", "span": "Diabetes mellitus"},
                   {"filename": "caso-1", "mark": "T2", "label": "ENFERMEDAD",
                    "off0": "20", "off1": "24", "span": "EPOC"},
               ])
    code_fields = mention_fields + ["code", "semantic_rel"]
    _write_tsv(root / "training" / "subtrack2_linking" / "distemist_subtrack2_training1_linking.tsv",
               code_fields, [
                   {"filename": "caso-1", "mark": "T1", "label": "ENFERMEDAD",
                    "off0": "0", "off1": "17", "span": "Diabetes mellitus",
                    "code": "73211009", "semantic_rel": "EXACT"},
                   {"filename": "caso-1", "mark": "T2", "label": "ENFERMEDAD",
                    "off0": "20", "off1": "24", "span": "EPOC",
                    "code": "1+2", "semantic_rel": "EXACT"},
               ])
    _write_tsv(root / "training" / "subtrack2_linking" / "distemist_subtrack2_training2_linking.tsv",
               code_fields, [])

    [doc] = load_distemist_split("train", root)
    assert doc.id == "caso-1" and doc.repaired == [] and doc.dropped == []
    assert [doc.text[a.start:a.end] for a in doc.annotations] == ["Diabetes mellitus", "EPOC"]
    assert [a.code for a in doc.annotations] == ["73211009", None]


def test_pipeline_disease_emite_json_y_modelo_conserva_mapeo(tmp_path):
    text = "Antecedentes de diabetes mellitus."
    start = text.index("diabetes mellitus")
    doc = Document("train-1", "train", text, [
        Annotation("T1", "ENFERMEDAD", start, start + len("diabetes mellitus"),
                   "diabetes mellitus", "73211009"),
    ])
    pipe = Pipeline.train([doc], label_to_type=LABEL_TO_TYPE)

    result = pipe.process(text)
    [entity] = result["entities"]
    assert result["schema_version"] == SCHEMA_VERSION == "1.1"
    assert (entity["text"], entity["type"]) == ("diabetes mellitus", "disease")
    assert entity["coding"]["code"] == "73211009"

    pipe.save(tmp_path / "model")
    restored = Pipeline.load(tmp_path / "model")
    assert restored.process(text)["entities"] == result["entities"]
