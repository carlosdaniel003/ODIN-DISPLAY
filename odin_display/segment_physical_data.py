"""Isolated, native physical crop collection and frozen candidate identities."""
from hashlib import sha256
import json
from pathlib import Path

from .segment_annotation import list_crops
from .segment_annotation_store import load_crop
from .segment_training_data import unique_samples
from .train_segments import THRESHOLD

MODES=("HI","BT","USB","FM","AUX")
FOLDERS={f"{prefix}_{mode}" for prefix in ("01_OK","02_NG") for mode in MODES}|{"01_OK_OFF"}


def fingerprint(path):
    return sha256(Path(path).read_bytes()).hexdigest()


def candidate(directory,version):
    directory=Path(directory).resolve()
    path=directory/"report.json"
    raw=path.read_bytes()
    report=json.loads(raw)
    checkpoint=directory/"segment_model.pt"
    if (report["schema"]!=f"odin-segment-refinement-v{version}"
            or report["architecture"]!="OdinSegmentV2"
            or report["experimental_only"] is not True
            or report["production_approved"] is not False or report["activated"] is not False
            or report["threshold"]!=THRESHOLD
            or Path(report["checkpoint"]).resolve()!=checkpoint
            or fingerprint(checkpoint)!=report["checkpoint_sha256"]):
        raise ValueError(f"Checkpoint/relatório V{version} incompatível.")
    real={r["pixel_sha256"] for r in report["real_regression"]["images"]}
    synthetic={r["pixel_sha256"] for r in report["synthetic_all"]["images"]}
    if not real or not synthetic or real&synthetic:
        raise ValueError("Identidades históricas incompatíveis.")
    return {"version":version,"report":report,"report_path":path,
            "report_sha256":sha256(raw).hexdigest(),"checkpoint":checkpoint,
            "checkpoint_sha256":report["checkpoint_sha256"],"known":real|synthetic}


def load_candidates(v2,v3):
    a,b=candidate(v2,2),candidate(v3,3)
    if (a["known"]!=b["known"]
            or b["report"]["v2_checkpoint_sha256"]!=a["checkpoint_sha256"]
            or b["report"]["v2_report_sha256"]!=a["report_sha256"]
            or any(a["report"][key]!=b["report"][key] for key in
                   ("manifest_sha256","split","holdout_source_hashes","training_support"))):
        raise ValueError("Linhagem ou partição V2/V3 incompatível.")
    return a,b


def catalogue(root):
    root=Path(root).resolve()
    paths=list_crops(root)
    if not paths:
        raise ValueError("Nenhum recorte novo. Use as pastas de modo dentro de photos.")
    # Do not silently ignore unlabeled PNGs, except the original full photographs.
    all_png={p for p in root.rglob("*") if p.is_file() and p.suffix.lower()==".png"
             and not p.stem.upper().endswith("_ORIGINAL")}
    if set(paths)!=all_png:
        raise ValueError("PNG fora das pastas rotuladas ou do diretório de coleta.")
    for p in paths:
        parts=p.relative_to(root).parts
        if len(parts)!=3 or parts[0] not in FOLDERS or not parts[1].strip():
            raise ValueError("Use MODO/placa_sessao/foto.png: "+p.relative_to(root).as_posix())
    return paths


def snapshot(root):
    root=Path(root).resolve()
    result=[]
    for p in catalogue(root):
        _,_,digest,pixel=load_crop(p)
        result.append((p.relative_to(root).as_posix(),digest,pixel))
    return result


def select(samples,known):
    # Conflicting observed labels on identical pixels are rejected, not voted.
    unique=unique_samples(samples)
    selected=[s for s in unique if s.pixel_sha256 not in known]
    used={s.file for s in selected}
    excluded=[{"file":s.file,"pixel_sha256":s.pixel_sha256,
               "reason":"historical_pixels" if s.pixel_sha256 in known else "duplicate_pixels"}
              for s in samples if s.file not in used]
    if not selected:
        raise ValueError("Nenhuma captura de pixels inéditos após exclusões.")
    return selected,excluded
