"""Native-pixel optical measurements for offline diagnosis, never decisions."""
import cv2
import numpy as np


def _number(value):
    return round(float(value), 4)


def _quantiles(values):
    return [_number(v) for v in np.percentile(values, [10, 50, 90])]


def registered_values(values, alignment):
    """Sample current image on the common grid; reject extrapolated pixels."""
    if not alignment.accepted:
        return None, None
    h, w = values.shape
    matrix = np.asarray(alignment.matrix, dtype=np.float64)
    flags = cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP
    result = cv2.warpAffine(values, matrix, (w, h), flags=flags)
    valid = cv2.warpAffine(np.ones((h, w), np.float32), matrix, (w, h), flags=flags)
    return result, valid >= 1.0 - 1e-6


def measurements(values, rect, occupied, valid=None, threshold=180):
    """Rect is (left, top, right-exclusive, bottom-exclusive).
    Context ring excludes *all* registered mask interiors.
    """
    l, t, r, b = rect
    h, w = values.shape
    if not (0 <= l < r <= w and 0 <= t < b <= h):
        raise ValueError("Mask outside native crop.")
    if valid is not None and not valid[t:b, l:r].all():
        return None
    patch = values[t:b, l:r]
    bright = np.uint8(patch >= threshold)
    n, labels, stats, centroids = cv2.connectedComponentsWithStats(bright, connectivity=8)
    core = np.zeros_like(bright, dtype=bool)
    center = None
    if n > 1:
        i = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
        core = labels == i
        center = [_number(v) for v in centroids[i]]
    margin = max(2, min(r-l, b-t)//2)
    x0, y0, x1, y1 = max(0,l-margin), max(0,t-margin), min(w,r+margin), min(h,b+margin)
    ring = ~occupied[y0:y1, x0:x1].copy()
    if valid is not None:
        ring &= valid[y0:y1, x0:x1]
    context = values[y0:y1, x0:x1][ring]
    # Focus proxy is meaningful only on comparable texture/exposure.
    edge = cv2.Laplacian(patch.astype(np.float32), cv2.CV_32F)
    coverage = float(core.mean())
    axis = 0 if patch.shape[1] >= patch.shape[0] else 1
    return {
        "q10_q50_q90": _quantiles(patch),
        "coverage_by_threshold": {str(v): _number((patch >= v).mean()) for v in (120,180,220,250)},
        "core_threshold": _number(threshold),
        "core_coverage": _number(coverage),
        "core_connected_fraction": _number(coverage / bright.mean()) if bright.any() else None,
        "core_center_relative_px": center,
        "core_long_axis_support": _number((core.mean(axis=axis) >= .25).mean()),
        "laplacian_variance": _number(edge.var()),
        "context_pixels": int(context.size),
        "context_q10_q50_q90": _quantiles(context) if context.size else None,
        "context_bright_fraction": _number((context >= threshold).mean()) if context.size else None,
        "core_to_context_contrast": _number(np.percentile(patch,90)-np.median(context)) if context.size else None,
    }


def compare(reference, current):
    """Signed differences; no thresholds for declaring a cause or class."""
    if reference is None or current is None:
        return None
    result = {}
    for key in ("core_coverage", "core_long_axis_support", "context_bright_fraction",
                "laplacian_variance", "core_to_context_contrast"):
        a,b = reference[key], current[key]
        result[key+"_delta"] = _number(b-a) if a is not None and b is not None else None
    result["q10_q50_q90_delta"] = [_number(b-a) for a,b in zip(reference["q10_q50_q90"],current["q10_q50_q90"])]
    a,b = reference["core_center_relative_px"], current["core_center_relative_px"]
    result["core_center_delta_px"] = [_number(y-x) for x,y in zip(a,b)] if a is not None and b is not None else None
    return result


def analyze_masks(masks, reference, current, reference_alignment, current_alignment, thresholds):
    """Compare native ROIs and globally registered ROIs without moving any mask independently."""
    if reference.shape != current.shape or reference.ndim != 2:
        raise ValueError("Incompatible native image geometry.")
    occupied = np.zeros(reference.shape, dtype=bool)
    for l,t,r,b in masks.values():
        occupied[t:b,l:r] = True
    ref_aligned, ref_valid = registered_values(reference, reference_alignment)
    cur_aligned, cur_valid = registered_values(current, current_alignment)
    rows = {}
    for mid,rect in masks.items():
        threshold = thresholds.get(mid,180)
        ref = measurements(reference,rect,occupied,threshold=threshold)
        cur = measurements(current,rect,occupied,threshold=threshold)
        a = measurements(ref_aligned,rect,occupied,ref_valid,threshold) if ref_aligned is not None else None
        b = measurements(cur_aligned,rect,occupied,cur_valid,threshold) if cur_aligned is not None else None
        rows[mid] = {"reference_native":ref,"current_native":cur,"native_delta":compare(ref,cur),
                     "reference_registered":a,"current_registered":b,"registered_delta":compare(a,b),
                     "current_registration_delta":compare(cur,b),
                     "threshold_source":"same_mask_spatial" if mid in thresholds else "fixed_diagnostic_only"}
    return rows
