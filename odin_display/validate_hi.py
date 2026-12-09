"""Read-only HI V2 regression and fresh-capture validation; no production verdict."""
import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import statistics
import time

from .neural_contract import ARCHITECTURE, CLASSES, DISPLAY_THRESHOLD
from .neural_dataset import scan

OUTPUT_CLASSES = (*CLASSES, "INCERTO", "ERRO")


def training_index(report):
    if (report.get("schema") != "odin-hi-expert-v2"
            or tuple(report.get("classes", ())) != CLASSES
            or report.get("display_threshold") != DISPLAY_THRESHOLD
            or report.get("evaluation") != "training_resubstitution"):
        raise ValueError("Relatório de treinamento incompatível com HI V2.")
    index = {}
    for row in report.get("images", []):
        digest, label = row["pixel_sha256"], row["expected"]
        if (not isinstance(digest, str) or len(digest) != 64
                or any(c not in "0123456789abcdef" for c in digest)
                or label not in CLASSES):
            raise ValueError("Hash ou rótulo inválido no relatório de treino.")
        if digest in index and index[digest]["expected"] != label:
            raise ValueError("Rótulos conflitantes no relatório de treino.")
        index[digest] = row
    if not index or {r["expected"] for r in index.values()} != set(CLASSES):
        raise ValueError("Relatório de treino sem cobertura das quatro classes.")
    return index


def regression_members(samples, index):
    """Use actual training-report hashes, not an assumption about current dataset."""
    by_digest = {s.digest: s for s in samples}
    missing = [index[d]["file"] for d in index if d not in by_digest]
    conflicts = [s.path for s in samples
                 if s.digest in index and CLASSES[s.label] != index[s.digest]["expected"]]
    extra = [s.path for s in samples if s.digest not in index]
    members = [s for s in samples if s.digest in index
               and CLASSES[s.label] == index[s.digest]["expected"]]
    return members, {"missing_training_images": missing,
                     "label_conflicts": conflicts, "extra_dataset_images": extra}


def fresh_members(samples, known_hashes):
    """Exact V-plane deduplication is not proof of physical independence."""
    return ([s for s in samples if s.digest not in known_hashes],
            [s.path for s in samples if s.digest in known_hashes])


def latency_stats(values):
    if not values:
        return None
    values = sorted(values)
    rank = .95 * (len(values) - 1)
    lo = int(rank)
    hi = min(lo + 1, len(values) - 1)
    p95 = values[lo] + (values[hi] - values[lo]) * (rank - lo)
    return {"n": len(values), "min_ms": min(values),
            "median_ms": statistics.median(values),
            "mean_ms": statistics.fmean(values), "p95_ms": p95,
            "max_ms": max(values)}


def summarize(rows):
    folders = defaultdict(lambda: {"total": 0, "correct": 0})
    matrix = [[0] * len(OUTPUT_CLASSES) for _ in CLASSES]
    latencies = []
    for row in rows:
        expected, actual = row["expected"], row["displayed"]
        matrix[CLASSES.index(expected)][OUTPUT_CLASSES.index(actual)] += 1
        record = folders[row["folder"]]
        record["total"] += 1
        record["correct"] += int(expected == actual)
        if row.get("elapsed_ms") is not None:
            latencies.append(row["elapsed_ms"])
    for record in folders.values():
        record["accuracy"] = record["correct"] / record["total"]
    per_class = {}
    for i, name in enumerate(CLASSES):
        total = sum(matrix[i])
        per_class[name] = {"total": total, "correct": matrix[i][i],
                           "accuracy": matrix[i][i] / total if total else None}
    correct = sum(matrix[i][i] for i in range(len(CLASSES)))
    covered = all(r["total"] > 0 for r in per_class.values())
    return {"total": len(rows), "correct": correct,
            "accuracy": correct / len(rows) if rows else None,
            "four_classes_covered": covered,
            "all_correct": bool(rows) and correct == len(rows),
            "all_four_classes_correct": covered and correct == len(rows),
            "folders": dict(folders), "classes": per_class,
            "confusion_rows": list(CLASSES), "confusion_columns": list(OUTPUT_CLASSES),
            "confusion_matrix": matrix, "latency": latency_stats(latencies),
            "errors": [r for r in rows if r["expected"] != r["displayed"]],
            "images": rows}


def evaluate(root, samples, predictor):
    import numpy as np
    from PyQt6.QtGui import QImage
    from .neural_inference import value_plane

    rows = []
    for sample in samples:
        row = {"file": sample.path, "folder": sample.folder,
               "pixel_sha256": sample.digest, "expected": CLASSES[sample.label]}
        try:
            image = QImage.fromData((root / sample.path).read_bytes(), "PNG")
            # Check the actual Qt decoding path against the training V-plane.
            if image.isNull() or not np.array_equal(value_plane(image), sample.pixels):
                raise ValueError("Decodificação Qt não corresponde aos pixels do dataset.")
            result = predictor.predict(image)
            row.update({"displayed": result.label, "scores": dict(zip(CLASSES, result.scores)),
                        "elapsed_ms": result.elapsed_ms})
        except Exception as exc:
            row.update({"displayed": "ERRO", "elapsed_ms": None, "error": str(exc)})
        rows.append(row)
    return summarize(rows)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=Path("dataset"))
    parser.add_argument("--fresh", type=Path)
    parser.add_argument("--model", type=Path, default=Path("reports/hi_v2/hi_expert.pt"))
    parser.add_argument("--training-report", type=Path, default=Path("reports/hi_v2/report.json"))
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.report.suffix.lower() != ".json" or args.report.exists():
            raise ValueError("Informe um relatório JSON novo, sem sobrescrever arquivos.")
        original = json.loads(args.training_report.read_text(encoding="utf-8"))
        index = training_index(original)
        _, unique, audit = scan(args.dataset, skip_originals=True)
        members, comparison = regression_members(unique, index)
        from .neural_inference import HiPredictor
        model_hash = sha256(args.model.read_bytes()).hexdigest()
        started = time.perf_counter()
        predictor = HiPredictor(args.model)
        load_ms = (time.perf_counter() - started) * 1000
        # Regression evaluates the actual saved checkpoint on distinct training pixels.
        regression = evaluate(args.dataset, members, predictor)
        regression["training_set_complete"] = not (
            comparison["missing_training_images"] or comparison["label_conflicts"])
        regression["goal_reached"] = (regression["training_set_complete"]
                                      and regression["all_four_classes_correct"])
        report = {"schema": "odin-hi-validation-v1", "experimental_only": True,
                  "production_approved": False, "architecture": ARCHITECTURE,
                  "model_sha256": model_hash, "model_load_ms": load_ms,
                  "input_size_hw": list(predictor.input_size),
                  "display_threshold": DISPLAY_THRESHOLD,
                  "training_report_sha256": sha256(args.training_report.read_bytes()).hexdigest(),
                  "dataset_audit": audit, "training_comparison": comparison,
                  "regression": regression, "fresh": None,
                  "limitations": ["Training report has no cryptographic model binding.",
                                  "Exact-pixel deduplication cannot prove plate/session independence.",
                                  "Latency is preprocessing and inference only, not camera-to-UI.",
                                  "OFF is a visual hypothesis, not electrical confirmation.",
                                  "No production approval."]}
        if args.fresh is not None:
            if args.fresh.resolve() == args.dataset.resolve():
                raise ValueError("Validação inédita precisa de pasta separada do dataset.")
            _, fresh_unique, fresh_audit = scan(args.fresh, skip_originals=True)
            fresh, excluded = fresh_members(fresh_unique, set(index) | {s.digest for s in unique})
            report["fresh"] = evaluate(args.fresh, fresh, predictor)
            report["fresh"]["audit"] = fresh_audit
            report["fresh"]["excluded_known_pixels"] = excluded
            report["fresh"]["physical_independence_verified"] = False
        args.report.parent.mkdir(parents=True, exist_ok=True)
        with args.report.open("x", encoding="utf-8") as handle:
            json.dump(report, handle, indent=2, ensure_ascii=False, allow_nan=False)
        print(json.dumps({"report": str(args.report), "model_sha256": model_hash,
                          "regression": {k:v for k,v in regression.items() if k not in ("images","errors")},
                          "fresh": None if report["fresh"] is None else
                          {k:v for k,v in report["fresh"].items() if k not in ("images","errors")}},
                         ensure_ascii=False, indent=2))
        return 0 if regression["goal_reached"] and (report["fresh"] is None or
                   report["fresh"]["all_four_classes_correct"]) else 1
    except (OSError, ValueError, ImportError, RuntimeError, KeyError, TypeError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
