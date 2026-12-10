#!/usr/bin/env python3
"""Entrena y evalúa el pipeline de enfermedades con DisTEMIST.

La configuración se fija antes de evaluar el test público. No se ofrece
selección de umbrales sobre test. Salidas predeterminadas: reports/distemist/.
"""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cu03.distemist import (  # noqa: E402
    CORPUS_NAME,
    CORPUS_VERSION,
    LABEL_TO_TYPE,
    find_distemist_data_dir,
    load_distemist_split,
)
from cu03.evaluation import evaluate, write_report  # noqa: E402
from cu03.pipeline import Pipeline  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=None,
                        help="Ruta a distemist_zenodo (por defecto: app/data/distemist/distemist_zenodo).")
    parser.add_argument("--out", type=Path, default=ROOT / "reports" / "distemist")
    parser.add_argument("--save-model", type=Path, default=None,
                        help="Guarda el pipeline entrenado para ejecutarlo con run_pipeline.py.")
    args = parser.parse_args()

    data_dir = args.data_dir or find_distemist_data_dir(ROOT)
    train_docs = load_distemist_split("train", data_dir)
    test_docs = load_distemist_split("test", data_dir)
    pipeline = Pipeline.train(train_docs, label_to_type=LABEL_TO_TYPE)
    if args.save_model:
        pipeline.save(args.save_model)

    report = evaluate(
        pipeline, test_docs, "test", ["train"], label_to_type=LABEL_TO_TYPE,
        corpus_name=CORPUS_NAME, corpus_version=CORPUS_VERSION,
    )
    json_path, markdown_path = write_report(report, args.out)
    disease = report["extraction_project_types"]["per_label"].get("disease", {})
    gold_norm = report["normalization"]["on_gold_mentions"]
    print(f"[DisTEMIST test] disease P={disease.get('precision', 0):.3f} "
          f"R={disease.get('recall', 0):.3f} F1={disease.get('f1', 0):.3f}")
    print(f"[DisTEMIST test] normalización aislada: "
          f"exactitud={gold_norm['accuracy_top1']:.3f} cobertura={gold_norm['coverage']:.3f}")
    print(f"Informe: {markdown_path}\n         {json_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
