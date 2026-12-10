"""Cargador del corpus DisTEMIST 5.1 en su formato TSV.

DisTEMIST publica las menciones y offsets en TSV y los textos en ficheros
separados. Este módulo los convierte al modelo `Document`/`Annotation` que
consume el pipeline. No modifica los ficheros originales del corpus.
"""

from __future__ import annotations

import csv
from collections import defaultdict
from pathlib import Path

from .corpus import Annotation, Document

CORPUS_NAME = "DisTEMIST"
CORPUS_VERSION = "5.1"
LABEL_TO_TYPE = {"ENFERMEDAD": "disease"}
NULL_CODES = {"", "none", "null", "<null>"}


def find_distemist_data_dir(project_root: Path | None = None) -> Path:
    """Localiza el directorio `distemist_zenodo` descargado por el proyecto."""
    root = project_root or Path(__file__).resolve().parent.parent
    candidates = [
        root / "data" / "distemist" / "distemist_zenodo",
        root / "data" / "distemist",
        Path("data/distemist/distemist_zenodo").resolve(),
    ]
    for candidate in candidates:
        if (candidate / "training").is_dir() and (candidate / "test_annotated").is_dir():
            return candidate
    return candidates[0]


def _read_annotations(path: Path) -> dict[str, list[dict[str, str]]]:
    grouped: dict[str, list[dict[str, str]]] = defaultdict(list)
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream, delimiter="\t"):
            grouped[row["filename"]].append(row)
    return grouped


def _read_codes(paths: list[Path]) -> dict[tuple[str, str], str | None]:
    codes: dict[tuple[str, str], str | None] = {}
    for path in paths:
        with path.open(encoding="utf-8-sig", newline="") as stream:
            for row in csv.DictReader(stream, delimiter="\t"):
                raw = row.get("code", "").strip()
                # El contrato JSON representa un único código. La lista de
                # códigos concatenada con '+' se conserva como no normalizable.
                code = raw if raw.lower() not in NULL_CODES and "+" not in raw else None
                codes[(row["filename"], row["mark"])] = code
    return codes


def _text_path(root: Path, split: str, filename: str) -> Path:
    if not Path(filename).suffix:
        filename = f"{filename}.txt"
    if split == "train":
        return root / "training" / "text_files" / filename
    return root / "test_annotated" / "text_files" / filename


def load_distemist_split(split: str, data_dir: Path | None = None) -> list[Document]:
    """Carga `train` o `test`, con offsets validados contra el texto original."""
    if split not in {"train", "test"}:
        raise ValueError("DisTEMIST solo publica las particiones 'train' y 'test'.")
    root = data_dir or find_distemist_data_dir()
    if split == "train":
        annotation_file = root / "training" / "subtrack1_entities" / "distemist_subtrack1_training_mentions.tsv"
        code_files = [
            root / "training" / "subtrack2_linking" / "distemist_subtrack2_training1_linking.tsv",
            root / "training" / "subtrack2_linking" / "distemist_subtrack2_training2_linking.tsv",
        ]
    else:
        annotation_file = root / "test_annotated" / "subtrack1_entities" / "distemist_subtrack1_test_mentions.tsv"
        code_files = [root / "test_annotated" / "subtrack2_linking" / "distemist_subtrack2_test_linking.tsv"]

    if not annotation_file.is_file():
        raise FileNotFoundError(
            f"No existe {annotation_file}. Descarga DisTEMIST con: "
            "python scripts/download_datasets.py --dataset distemist"
        )
    rows_by_file = _read_annotations(annotation_file)
    codes = _read_codes(code_files)
    documents: list[Document] = []
    for filename, rows in sorted(rows_by_file.items()):
        text_path = _text_path(root, split, filename)
        if not text_path.is_file():
            raise FileNotFoundError(f"Falta el texto DisTEMIST correspondiente: {text_path}")
        with text_path.open(encoding="utf-8-sig", newline="") as stream:
            text = stream.read()
        doc = Document(id=Path(filename).stem, split=split, text=text)
        for row in rows:
            start, end = int(row["off0"]), int(row["off1"])
            mention = row["span"]
            if not (0 <= start < end <= len(text)) or text[start:end] != mention:
                lo, hi = max(0, start - 10), min(len(text), end + 10)
                nearby = text.find(mention, lo, hi)
                if nearby < 0:
                    doc.dropped.append(f"{row['mark']}: offsets no coinciden con el texto")
                    continue
                doc.repaired.append(f"{row['mark']}: {start}-{end} -> {nearby}-{nearby + len(mention)}")
                start, end = nearby, nearby + len(mention)
            doc.annotations.append(Annotation(
                id=row["mark"], label=row["label"], start=start, end=end,
                text=mention, code=codes.get((filename, row["mark"])),
            ))
        documents.append(doc)
    return documents
