"""Read-only comparison of strict segment readings and offline core candidates."""
import argparse
import json
from pathlib import Path
import sys
import time

import numpy as np
from PyQt6.QtGui import QImage

from .alignment_probe import default_recipe
from .checks import ON, OFF, UNKNOWN, bounds, classify, valid_sample
from .hybrid import quantiles, assess as assess_hybrid
from .recipe_store import check_structure
from .reference_store import ReferenceStore, image_key
from .segment_reader import sample_pixels, prepare_hybrid
from .spatial_evidence import compile_model, assess
from .view_geometry import pixel_roi


def grid(image, mask):
    pixels = sample_pixels(image, mask)
    if not pixels:
        return None, None
    rect = pixel_roi(image.size(), mask["roi"])
    values = np.asarray(pixels, dtype=np.uint8).reshape(min(24,rect.height()), min(24,rect.width()))
    return values, quantiles(pixels)


def load_models(plan, images):
    masks = plan["masks"]
    sources = [("OFF", plan.get("board_off_image"), plan.get("board_off", {}),
                {m["id"]: OFF for m in masks})]
    sources += [(c["name"], c.get("reference_image"), c.get("reference", {}), c["states"])
                for c in plan["checks"]]
    bank = {m["id"]: {ON: [], OFF: []} for m in masks}
    issues = {m["id"]: [] for m in masks}
    size = None
    for name, meta, samples, states in sources:
        data = images.get((meta or {}).get("sha256"))
        if not data:
            raise ValueError("Foto de referência ausente: " + name)
        image = QImage.fromData(data, "PNG")
        if image.isNull():
            raise ValueError("Foto inválida: " + name)
        if size is None:
            size = image.size()
        elif image.size() != size:
            raise ValueError("Dimensões incompatíveis entre referências.")
        for m in masks:
            mid = m["id"]
            values, q = grid(image,m)
            recorded = samples.get(mid)
            state = states.get(mid)
            if (values is None or not valid_sample(recorded)
                    or q != list(recorded) or state not in (ON,OFF)):
                issues[mid].append(name)
                continue
            bank[mid][state].append(values)
    models, details = {}, {}
    for m in masks:
        mid = m["id"]
        if issues[mid]:
            models[mid], reason = None, "inconsistent_reference_samples"
        else:
            models[mid], reason = compile_model(bank[mid][ON], bank[mid][OFF], bounds(plan,m))
        model = models[mid]
        details[mid] = {"reason": reason, "on_reference_count": len(bank[mid][ON]),
                        "off_reference_count": len(bank[mid][OFF]),
                        "inconsistent_references": issues[mid]}
        if model:
            details[mid].update(threshold=model.threshold, minimum_coverage=model.min_coverage,
                                off_max_coverage=model.off_max_coverage)
    return size, models, details


def evaluate(plan, models, hybrid, current, phase, expected):
    rows = {}
    for m in plan["masks"]:
        mid = m["id"]
        values, q = grid(current,m)
        limits = bounds(plan,m)
        strict = classify(q,limits)
        if limits is None and mid in hybrid and values is not None:
            strict,_ = assess_hybrid(hybrid[mid],tuple(map(int,values.ravel())),phase)
        spatial = assess(models[mid], values)
        # Only investigate UNKNOWN -> ON. Definite ON/OFF stays unchanged.
        candidate = ON if strict == UNKNOWN and spatial["candidate_on"] else strict
        rows[mid] = {"expected": expected.get(mid,UNKNOWN), "strict": strict,
                     "experimental": candidate, "q10_q90": q, "limits": limits,
                     "spatial": spatial}
    return rows


def summarize(rows):
    return {"strict_matches": sum(r["strict"] == r["expected"] for r in rows.values()),
            "experimental_matches": sum(r["experimental"] == r["expected"] for r in rows.values()),
            "unknown_to_on": [mid for mid,r in rows.items() if r["strict"] == UNKNOWN and r["experimental"] == ON],
            "strict_differences": [mid for mid,r in rows.items() if r["strict"] != r["expected"]],
            "experimental_differences": [mid for mid,r in rows.items() if r["experimental"] != r["expected"]],
            "unexpected_on_candidates": [mid for mid,r in rows.items() if r["expected"] == OFF and r["experimental"] == ON and r["strict"] == UNKNOWN]}


def probe(recipe, paths, check):
    plan,images = ReferenceStore(recipe).load(True)
    if plan is None:
        raise ValueError("Receita não encontrada.")
    check_structure(plan)
    if not plan["masks"] or not plan["checks"]:
        raise ValueError("Receita vazia.")
    if check.casefold() == "off":
        phase = -1
        expected = {m["id"]:OFF for m in plan["masks"]}
    else:
        phase = next((i for i,c in enumerate(plan["checks"]) if c["name"].casefold()==check.casefold()), None)
        if phase is None:
            raise ValueError("CHECK inexistente: " + check)
        expected = plan["checks"][phase]["states"]
    if set(expected) != {m["id"] for m in plan["masks"]}:
        raise ValueError("Estados esperados incompletos.")
    start = time.perf_counter()
    size,models,details = load_models(plan,images)
    hybrid = prepare_hybrid(plan,images)
    compile_ms = (time.perf_counter()-start)*1000
    results = []
    for path in paths:
        data = Path(path).read_bytes()
        image = QImage.fromData(data, "PNG")
        if image.isNull() or image.size() != size:
            raise ValueError("Use PNG nativo do RECORTE, sem desenho, na geometria da receita: " + Path(path).name)
        start = time.perf_counter()
        rows = evaluate(plan,models,hybrid,image,phase,expected)
        elapsed = (time.perf_counter()-start)*1000
        results.append({"image":Path(path).name, "identical_to_saved_reference": image_key(data) in images,
                        "elapsed_ms":round(elapsed,2),"summary":summarize(rows),"masks":rows})
    return {"schema":"odin-spatial-probe-v1","diagnostic_only":True,"check":check,
            "mask_count":len(models),"compiled_models":sum(m is not None for m in models.values()),
            "compile_ms":round(compile_ms,2),"models":details,"images":results}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--recipe", type=Path)
    parser.add_argument("--check", required=True)
    parser.add_argument("--image", type=Path, nargs="+", required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.report.suffix.lower() != ".json" or args.report.exists():
            raise ValueError("Informe um caminho JSON novo para --report.")
        report = probe(args.recipe or default_recipe(),args.image,args.check)
        with args.report.open("x", encoding="utf-8") as handle:
            json.dump(report,handle,ensure_ascii=False,indent=2,allow_nan=False)
        compact = {k:v for k,v in report.items() if k not in ("models","images")}
        compact["images"] = [{k:v for k,v in row.items() if k != "masks"} for row in report["images"]]
        print(json.dumps(compact,ensure_ascii=False,indent=2,allow_nan=False))
        return 0
    except (OSError,ValueError,KeyError,TypeError) as exc:
        print(json.dumps({"error":str(exc),"diagnostic_only":True},ensure_ascii=False))
        return 2


if __name__ == "__main__":
    sys.exit(main())
