"""Experimental OFF-only evidence; no synthetic ON references and no majority vote.

A model is compiled once from actual stored photos. The spatial vector uses
the same mask geometry and sampling as the scalar photometric measurement.
"""
from .checks import ON, OFF, UNKNOWN, MIN_GAP, calibration_details, valid_sample

MIN_DONORS = 3
COVERAGE_MARGIN = .15
MAX_MAE = 12.0


def quantiles(pixels):
    if not pixels:
        return None
    vals = sorted(pixels)
    return [vals[int(.10*(len(vals)-1))], vals[int(.90*(len(vals)-1))]]


def fraction(pixels, threshold):
    return sum(v >= threshold for v in pixels) / len(pixels)


def distance(a, b):
    if not a or not b or len(a) != len(b):
        return float("inf")
    return sum(abs(x-y) for x,y in zip(a,b)) / len(a)


def compile_models(plan, reference_pixels):
    """reference_pixels: phase index (-1 OFF) -> mask ID -> ordered V pixels."""
    models = {}
    masks = plan["masks"]
    checks = plan["checks"]
    details = {m["id"]: calibration_details(plan,m) for m in masks}
    donors = []
    for mid, detail in details.items():
        if detail["status"] != "ready":
            continue
        for i,c in enumerate(checks):
            if c.get("states",{}).get(mid) != ON:
                continue
            pixels = reference_pixels.get(i,{}).get(mid)
            sample = c.get("reference",{}).get(mid)
            if pixels and valid_sample(sample) and quantiles(pixels) == list(sample):
                donors.append((mid,pixels))
    if len({mid for mid,_ in donors}) < MIN_DONORS:
        return models
    floor = min(quantiles(p)[0] for _,p in donors)
    if floor < MIN_GAP:
        return models
    # Floor is observed, not a guarantee of every possible segment's brightness.
    coverage = min(fraction(p,floor) for _,p in donors)
    for mid, detail in details.items():
        if detail["missing"] != [ON] or not checks:
            continue
        if any(c.get("states",{}).get(mid) != OFF for c in checks):
            continue
        templates = {}
        for i in [-1,*range(len(checks))]:
            samples = plan.get("board_off",{}) if i == -1 else checks[i].get("reference",{})
            pixels = reference_pixels.get(i,{}).get(mid)
            sample = samples.get(mid)
            if not pixels or not valid_sample(sample) or quantiles(pixels) != list(sample):
                break
            bright = fraction(pixels,floor)
            safe = bright <= coverage-COVERAGE_MARGIN and sample[0] <= floor-MIN_GAP
            templates[i] = {"pixels": tuple(pixels), "bright_fraction": bright, "safe": safe}
        if len(templates) != len(checks)+1:
            continue
        models[mid] = {"on_floor": floor, "on_coverage": coverage,
                       "donor_count": len({m for m,_ in donors}), "templates": templates}
    return models


def assess(model, pixels, phase):
    """Independent ON evidence, or local OFF likeness with an emission guard."""
    template = model["templates"].get(phase)
    if not template or not pixels or len(pixels) != len(template["pixels"]):
        return UNKNOWN, {"reason":"missing_spatial_evidence"}
    q10,q90 = quantiles(pixels)
    floor = model["on_floor"]
    bright = fraction(pixels,floor)
    mae = distance(pixels,template["pixels"])
    near = mae <= MAX_MAE
    info = {"q10":q10,"q90":q90,"bright_fraction":bright,"mae":mae,
            "reference_safe":template["safe"],"phase":phase}
    # If an OFF exemplar resembles emission, do not use that exemplar to
    # declare either state. Physical calibration/geometry review is required.
    if not template["safe"]:
        info["reason"] = "ambiguous_off_reference"
        return UNKNOWN, info
    if near and q10 <= floor-MIN_GAP and bright <= model["on_coverage"]-COVERAGE_MARGIN:
        info["reason"] = "off_spatial_match"
        return OFF, info
    if not near and q10 >= floor and bright >= model["on_coverage"]-.03:
        info["reason"] = "collective_on_evidence"
        return ON, info
    info["reason"] = "insufficient_separation"
    return UNKNOWN, info


def describe_models(models):
    return {mid: {"on_floor":m["on_floor"],"on_coverage":m["on_coverage"],
                  "donor_count":m["donor_count"],
                  "references":{i:{"safe":t["safe"],"bright_fraction":t["bright_fraction"]}
                                for i,t in m["templates"].items()}}
            for mid,m in models.items()}
