"""Read-only combined optical/geometry diagnostic. Never modifies inspection."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys
import time

import cv2
from PyQt6.QtGui import QImage

from .alignment_probe import default_recipe, decode
from .checks import ON, OFF
from .display_geometry_model import compile_atlas, align_atlas
from .mask_alignment import Alignment, estimate_alignment
from .optical_diagnostics import analyze_masks
from .recipe_store import check_structure
from .reference_store import ReferenceStore, image_key
from .segment_reader import prepare_hybrid
from .spatial_probe import load_models, evaluate, summarize
from .view_geometry import pixel_roi


def _alignment_report(result, details):
    return {**asdict(result), "accepted": result.accepted, "details":details}


def probe(recipe, paths, check):
    started = time.perf_counter()
    plan, images = ReferenceStore(recipe).load(True)
    if plan is None:
        raise ValueError("Receita não encontrada.")
    check_structure(plan)
    masks = plan["masks"]
    if not masks or not plan["checks"]:
        raise ValueError("Receita vazia.")
    off = check.casefold() == "off"
    phase = -1 if off else next((i for i,c in enumerate(plan["checks"]) if c["name"].casefold()==check.casefold()),None)
    if phase is None:
        raise ValueError("CHECK inexistente: " + check)
    selected = plan["checks"][phase] if not off else None
    expected = {m["id"]:OFF for m in masks} if off else selected["states"]
    if set(expected) != {m["id"] for m in masks} or any(s not in (ON,OFF) for s in expected.values()):
        raise ValueError("Estados esperados incompletos.")
    size, models, model_details = load_models(plan, images)
    hybrid = prepare_hybrid(plan, images)
    invalid_names = {name for d in model_details.values() for name in d["inconsistent_references"]}
    ref_name = "OFF" if off else selected["name"]
    if ref_name in invalid_names:
        raise ValueError("Amostras inconsistentes na referência selecionada: " + ref_name)
    meta = plan.get("board_off_image") if off else selected.get("reference_image")
    ref_data = images[(meta or {})["sha256"]]
    reference = decode(ref_data)
    if reference.shape[:2] != (size.height(),size.width()):
        raise ValueError("Dimensões de referência incompatíveis.")
    rects = {}
    for m in masks:
        rect = pixel_roi(size,m["roi"])
        rects[m["id"]] = (rect.x(),rect.y(),rect.x()+rect.width(),rect.y()+rect.height())
    thresholds = {mid:model.threshold for mid,model in models.items() if model is not None}
    atlas = None
    if not off:
        refs = [(c["name"], decode(images[c["reference_image"]["sha256"]]), c["states"])
                for c in plan["checks"] if c["name"] not in invalid_names]
        if refs:
            atlas = compile_atlas(masks,refs,version=5)
    if off:
        # Physical OFF matching maps reference coordinates to current.
        reference_pose, ref_details = Alignment(((1.,0.,0.),(0.,1.,0.)),"reference_grid"), {}
    elif atlas is not None:
        reference_pose, ref_details = align_atlas(atlas,reference,masks)
    else:
        reference_pose, ref_details = Alignment(None,"no_verified_atlas"), {}
    compile_ms = round((time.perf_counter()-started)*1000,2)
    results = []
    for path in paths:
        data = Path(path).read_bytes()
        qimage = QImage.fromData(data,"PNG")
        if qimage.isNull() or qimage.size()!=size:
            raise ValueError("Use PNG nativo do RECORTE: "+Path(path).name)
        current = decode(data)
        if current.shape != reference.shape:
            raise ValueError("Dimensões de imagem incompatíveis: "+Path(path).name)
        started = time.perf_counter()
        spatial = evaluate(plan,models,hybrid,qimage,phase,expected)
        if off:
            pose, details = estimate_alignment(reference,current,masks,off=True), {}
        elif atlas is not None:
            pose, details = align_atlas(atlas,current,masks)
        else:
            pose, details = Alignment(None,"no_verified_atlas"), {}
        optical = analyze_masks(rects,reference.max(axis=2),current.max(axis=2),
                                reference_pose,pose,thresholds)
        for mid, row in optical.items():
            row["reader_comparison"] = spatial[mid]
        results.append({"image":Path(path).name,"identical_to_saved_reference":image_key(data) in images,
                        "geometry":_alignment_report(pose,details),"reader_summary":summarize(spatial),
                        "elapsed_ms":round((time.perf_counter()-started)*1000,2),"masks":optical})
    return {"schema":"odin-optical-probe-v1","diagnostic_only":True,"check":check,"mask_count":len(masks),
            "compile_ms":compile_ms,"reference_geometry":_alignment_report(reference_pose,ref_details),
            "coordinate_system":"reference_grid" if off else "nominal_mask_grid",
            "excluded_inconsistent_reference_names":sorted(invalid_names),
            "models":model_details,"images":results,
            "limitations":["Alignment is not phase or defect proof.",
                           "Focus proxy depends on contrast, texture and interpolation.",
                           "Bright context may be a neighbor, reflection or halo.",
                           "Registered measurements are diagnostic, not classifier inputs.",
                           "Missing geometry remains unresolved; no local shifts."]}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--recipe",type=Path)
    parser.add_argument("--check",required=True)
    parser.add_argument("--image",type=Path,nargs="+",required=True)
    parser.add_argument("--report",type=Path,required=True)
    args = parser.parse_args(argv)
    try:
        if args.report.suffix.lower()!=".json" or args.report.exists():
            raise ValueError("Informe caminho JSON novo para --report.")
        report=probe(args.recipe or default_recipe(),args.image,args.check)
        with args.report.open("x",encoding="utf-8") as handle:
            json.dump(report,handle,ensure_ascii=False,indent=2,allow_nan=False)
        compact={k:v for k,v in report.items() if k not in ("models","images")}
        compact["images"]=[{k:v for k,v in r.items() if k!="masks"} for r in report["images"]]
        print(json.dumps(compact,ensure_ascii=False,indent=2,allow_nan=False))
        return 0
    except (OSError,ValueError,KeyError,TypeError,cv2.error) as exc:
        print(json.dumps({"error":str(exc),"diagnostic_only":True},ensure_ascii=False))
        return 2


if __name__ == "__main__":
    sys.exit(main())
