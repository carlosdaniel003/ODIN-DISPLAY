"""Offline same-mask luminous-core evidence. Never emits an inspection verdict."""
from dataclasses import dataclass
import cv2
import numpy as np


@dataclass(frozen=True)
class Model:
    threshold: float
    on_cores: tuple
    off_max_coverage: float
    min_coverage: float


def _core(values, threshold):
    bright = np.uint8(values >= threshold)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(bright, connectivity=8)
    if n == 1:
        return np.zeros_like(bright, dtype=bool), 0., 0.
    i = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    core = labels == i
    coverage = float(core.mean())
    total = float(bright.mean())
    return core, coverage, coverage / total


def _axis_support(core):
    axis = 0 if core.shape[1] >= core.shape[0] else 1
    return core.mean(axis=axis) >= .25


def compile_model(on, off, limits):
    """Only verified same-mask exemplars; no labels from the test frame."""
    if not on or not off or limits is None:
        return None, "missing_paired_reference"
    shape = on[0].shape
    if len(shape) != 2 or min(shape) < 8 or any(a.shape != shape for a in (*on, *off)):
        return None, "invalid_geometry"
    lo, hi = limits
    if not 0 <= lo < hi <= 255:
        return None, "invalid_limits"
    threshold = max(180., float(hi), float(lo)+15.)
    cores = []
    for image in on:
        core, coverage, connected = _core(image, threshold)
        if coverage < .70 or connected < .95 or _axis_support(core).mean() < .85:
            return None, "weak_on_reference"
        cores.append(core)
    off_max = max(float((a >= threshold).mean()) for a in off)
    if off_max > .20:
        return None, "ambiguous_off_reference"
    minimum = max(.70, min(float(c.mean()) for c in cores)-.12, off_max+.45)
    return Model(threshold, tuple(cores), off_max, minimum), "ready"


def assess(model, values):
    """Positive core candidate only; darkness or uncertainty is never approval."""
    if model is None or values is None or values.shape != model.on_cores[0].shape:
        return {"candidate_on": False, "reason": "no_spatial_model_or_geometry"}
    core, coverage, connected = _core(values, model.threshold)
    info = {"candidate_on": False, "threshold": model.threshold,
            "bright_coverage": float((values >= model.threshold).mean()),
            "core_coverage": coverage, "connected_fraction": connected,
            "minimum_coverage": model.min_coverage,
            "off_max_coverage": model.off_max_coverage}
    if coverage < model.min_coverage or connected < .95:
        return {**info, "reason": "weak_or_fragmented_core"}
    support = _axis_support(core)
    comparisons = []
    for ref in model.on_cores:
        intersection = int((core & ref).sum())
        recall = intersection / int(ref.sum())
        precision = intersection / int(core.sum())
        iou = intersection / int((core | ref).sum())
        ref_support = _axis_support(ref)
        axis_recall = float((support & ref_support).sum() / ref_support.sum())
        cy, cx = np.argwhere(core).mean(axis=0)
        ry, rx = np.argwhere(ref).mean(axis=0)
        centroid = float(np.hypot((cy-ry)/core.shape[0], (cx-rx)/core.shape[1]))
        # No shift, dilation or search: compare the same fixed ROI pixels.
        comparison = {"recall": recall, "precision": precision, "iou": iou,
                      "axis_recall": axis_recall, "centroid_distance": centroid}
        valid = recall >= .88 and precision >= .88 and iou >= .80 and axis_recall >= .95 and centroid <= .08
        comparisons.append((valid, iou, comparison))
    valid, _, best = max(comparisons, key=lambda x: (x[0], x[1]))
    return {**info, **best, "candidate_on": valid,
            "reason": "matching_luminous_core" if valid else "shape_conflict"}
