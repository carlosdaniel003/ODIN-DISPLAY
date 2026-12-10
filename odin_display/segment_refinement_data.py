"""Stage 5.1: frozen source/donor split and V1 audit preflight."""
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path

from .audit_resilience import load_batch
from .audit_segments import check_baseline,SCORE_TOLERANCE
from .audit_segment_resilience import MODES
from .neural_dataset import scan
from .resilience_training_data import screen_candidates,partition
from .segment_annotation import NAMES
from .segment_training_data import read_samples,unique_samples
from .segment_stress_metrics import score_case,summarize_cases
from .train_segments import THRESHOLD

SPLIT_SEED=42


@dataclass
class Example:
    file: str
    pixel_sha256: str
    observed: tuple
    pixels: object
    changed: tuple
    real: bool


def examples(real,entries,by_path):
    output=[Example(s.file,s.pixel_sha256,s.observed,s.pixels,(False,)*len(NAMES),True)
            for s in unique_samples(real)]
    output.extend(Example(r["file"],r["pixel_sha256"],tuple(r["observed_states"]),
                          by_path[r["file"]].pixels,tuple(n in r["segments"] for n in NAMES),False)
                  for r in entries)
    if len({s.pixel_sha256 for s in output})!=len(output):
        raise ValueError("Duplicatas no conjunto de treinamento.")
    return output


def split_data(real,entries,accepted):
    hold,train,reserved,cross=partition(entries,accepted,MODES,SPLIT_SEED)
    real_train=[s for s in real if s.pixel_sha256 not in hold]
    real_reserved=[s for s in real if s.pixel_sha256 in hold]
    train_hash={s.pixel_sha256 for s in real_train}
    reserve_hash={s.pixel_sha256 for s in real_reserved}
    if train_hash & reserve_hash or reserve_hash!=hold:
        raise ValueError("Separação de referências inválida.")
    for rows,allowed in ((train,train_hash),(reserved,reserve_hash)):
        if any(not ({r["source_pixel_sha256"],r["donor_pixel_sha256"]}-{None})<=allowed for r in rows):
            raise ValueError("Vazamento de origem/doador.")
    return hold,real_train,real_reserved,train,reserved,cross


def prepare(dataset,database,batch,model_dir,audit_path):
    dataset,database,batch,model_dir,audit_path=map(lambda p:Path(p).resolve(),
                                                  (dataset,database,batch,model_dir,audit_path))
    training_path=model_dir/"report.json"
    checkpoint=model_dir/"segment_model.pt"
    train_bytes=training_path.read_bytes()
    audit_bytes=audit_path.read_bytes()
    train_report=json.loads(train_bytes)
    audit=json.loads(audit_bytes)
    real=read_samples(dataset,database)
    baseline,_,_=check_baseline(train_report,real,dataset,database,checkpoint)
    if sha256(checkpoint.read_bytes()).hexdigest()!=train_report["checkpoint_sha256"]:
        raise ValueError("Checkpoint V1 alterado.")
    samples,entries,manifest=load_batch(batch,dataset)
    originals,_,_=scan(dataset,skip_originals=True)
    accepted,rejected=screen_candidates(samples,entries,originals,MODES)
    if (audit["schema"]!="odin-segment-resilience-v1"
            or audit["experimental_only"] is not True or audit["synthetic_only"] is not True
            or audit["human_reviewed"] is not False or audit["independent_test"] is not False
            or audit["activated"] is not False or audit["production_approved"] is not False
            or audit["threshold"]!=THRESHOLD
            or audit["checkpoint_sha256"]!=train_report["checkpoint_sha256"]
            or audit["training_report_sha256"]!=sha256(train_bytes).hexdigest()
            or audit["manifest_sha256"]!=manifest
            or Path(audit["dataset"]).resolve()!=dataset
            or Path(audit["batch"]).resolve()!=batch
            or Path(audit["checkpoint"]).resolve()!=checkpoint
            or audit["planned_images"]!=len(entries) or audit["evaluated_images"]!=len(accepted)
            or audit["rejected_candidates"]!=rejected
            or audit["regression"]["correct"]!=baseline["correct"]
            or audit["regression"]["known"]!=baseline["known"]
            or baseline["correct"]!=baseline["known"]
            or audit["regression"]["max_score_delta"]>SCORE_TOLERANCE):
        raise ValueError("Auditoria V1 incompatível com os dados atuais.")
    by_file={s.file:s for s in real}
    baseline_scores={r["file"]:r["scores_on"] for r in baseline["images"]}
    old={r["file"]:r for r in audit["images"]}
    if len(old)!=len(audit["images"]) or set(old)!={r["file"] for r in accepted}:
        raise ValueError("Candidatos da auditoria V1 inconsistentes.")
    for row in accepted:
        for key,hash_key in (("source","source_pixel_sha256"),("donor","donor_pixel_sha256")):
            name=row[key]
            if name is not None and (name not in by_file or by_file[name].pixel_sha256!=row[hash_key]):
                raise ValueError("Origem/doador fora do snapshot V1.")
        if tuple(row["source_states"])!=by_file[row["source"]].observed:
            raise ValueError("Origem diverge das anotações V1.")
        previous=old[row["file"]]
        if any(previous.get(k)!=v for k,v in row.items()):
            raise ValueError("Metadados sintéticos V1 inconsistentes.")
        rebuilt=score_case(row,[s["score_on"] for s in previous["states"]],
                           [s["source_score_on"] for s in previous["states"]])
        if (any(previous.get(k)!=v for k,v in rebuilt.items())
                or any(abs(a["source_score_on"]-b)>SCORE_TOLERANCE
                       for a,b in zip(previous["states"],baseline_scores[row["source"]]))):
            raise ValueError("Predições V1 inconsistentes.")
    if summarize_cases(list(old.values()))!=audit["summary"]:
        raise ValueError("Resumo V1 inconsistente.")
    hold,rt,rv,st,sv,cross=split_data(real,entries,accepted)
    return {"real":real,"real_train":rt,"real_reserved":rv,"train":st,"reserved":sv,
            "cross":cross,"accepted":accepted,"rejected":rejected,"hold":sorted(hold),
            "samples":samples,"by_path":{s.path:s for s in samples},"old":old,
            "manifest_sha256":manifest,"training_report_sha256":sha256(train_bytes).hexdigest(),
            "audit_sha256":sha256(audit_bytes).hexdigest(),
            "v1_checkpoint_sha256":train_report["checkpoint_sha256"]}
