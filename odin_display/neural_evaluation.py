"""Shared read-only evaluation using the live predictor and native PNG pixels."""
from collections import defaultdict
import statistics

from .neural_contract import HI_SPEC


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


def summarize(rows, *, spec=HI_SPEC):
    classes = spec.classes
    output_classes = (*classes, "INCERTO", "ERRO")
    folders = defaultdict(lambda: {"total": 0, "correct": 0})
    matrix = [[0] * len(output_classes) for _ in classes]
    latencies = []
    for row in rows:
        expected, actual = row["expected"], row["displayed"]
        matrix[classes.index(expected)][output_classes.index(actual)] += 1
        record = folders[row["folder"]]
        record["total"] += 1
        record["correct"] += int(expected == actual)
        if row.get("elapsed_ms") is not None:
            latencies.append(row["elapsed_ms"])
    for record in folders.values():
        record["accuracy"] = record["correct"] / record["total"]
    per_class = {}
    for i, name in enumerate(classes):
        total = sum(matrix[i])
        per_class[name] = {"total": total, "correct": matrix[i][i],
                           "accuracy": matrix[i][i] / total if total else None}
    correct = sum(matrix[i][i] for i in range(len(classes)))
    covered = all(r["total"] > 0 for r in per_class.values())
    return {"total": len(rows), "correct": correct,
            "accuracy": correct / len(rows) if rows else None,
            "four_classes_covered": covered,
            "all_correct": bool(rows) and correct == len(rows),
            "all_four_classes_correct": covered and correct == len(rows),
            "folders": dict(folders), "classes": per_class,
            "confusion_rows": list(classes), "confusion_columns": list(output_classes),
            "confusion_matrix": matrix, "latency": latency_stats(latencies),
            "errors": [r for r in rows if r["expected"] != r["displayed"]],
            "images": rows}


def evaluate(root, samples, predictor, *, spec=HI_SPEC):
    classes = spec.classes
    import numpy as np
    from PyQt6.QtGui import QImage
    from .neural_inference import value_plane

    rows = []
    for sample in samples:
        row = {"file": sample.path, "folder": sample.folder,
               "pixel_sha256": sample.digest, "expected": classes[sample.label]}
        try:
            image = QImage.fromData((root / sample.path).read_bytes(), "PNG")
            # Check the actual Qt decoding path against the training V-plane.
            if image.isNull() or not np.array_equal(value_plane(image), sample.pixels):
                raise ValueError("Decodificação Qt não corresponde aos pixels do dataset.")
            result = predictor.predict(image)
            row.update({"displayed": result.label, "scores": dict(zip(classes, result.scores)),
                        "elapsed_ms": result.elapsed_ms})
        except Exception as exc:
            row.update({"displayed": "ERRO", "elapsed_ms": None, "error": str(exc)})
        rows.append(row)
    return summarize(rows, spec=spec)
