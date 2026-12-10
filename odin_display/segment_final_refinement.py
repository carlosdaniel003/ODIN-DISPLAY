"""V3 training-only policy and frozen V2 lineage verification."""
from hashlib import sha256
import json
from pathlib import Path

from .audit_segments import identity
from .segment_annotation import NAMES
from .segment_geometry import SEGMENTS
from .segment_stress_metrics import score_case,summarize_cases
from .train_segments import THRESHOLD,summarize

POLICY="v3_margin_neighbor_v1"


def load_parent(parent_dir,data,support,dataset,database,batch):
    from .segment_inference import SegmentPredictor
    parent_dir=Path(parent_dir).resolve()
    path=parent_dir/"report.json"
    checkpoint=parent_dir/"segment_model.pt"
    raw=path.read_bytes()
    report=json.loads(raw)
    expected={
        "schema":"odin-segment-refinement-v2","architecture":"OdinSegmentV2",
        "experimental_only":True,"production_approved":False,"activated":False,
        "independent_test":False,"human_reviewed_synthetic":False,"fresh_initialization":True,
        "threshold":THRESHOLD,"split_seed":42,"holdout_source_hashes":data["hold"],
        "split":{n:[r["file"] for r in data[n]] for n in ("train","reserved","cross")},
        "rejected_candidates":data["rejected"],"training_support":support,
        "manifest_sha256":data["manifest_sha256"],
        "v1_checkpoint_sha256":data["v1_checkpoint_sha256"],
        "v1_training_report_sha256":data["training_report_sha256"],
        "v1_audit_sha256":data["audit_sha256"],
    }
    if any(report.get(k)!=v for k,v in expected.items()):
        raise ValueError("Relatório V2 incompatível com a partição congelada.")
    for key,value in (("dataset",dataset),("database",database),("batch",batch),("checkpoint",checkpoint)):
        if Path(report[key]).resolve()!=Path(value).resolve():
            raise ValueError("Caminhos V2 incompatíveis.")
    real=data["real"]
    ev=report["real_regression"]
    rows=ev["images"]
    current=identity(real)
    if len(rows)!=len(current) or any({k:r.get(k) for k in m}!=m for r,m in zip(rows,current)):
        raise ValueError("Snapshot V2 incompatível.")
    if json.loads(json.dumps(summarize([r["scores_on"] for r in rows],real)))!=ev:
        raise ValueError("Métricas reais V2 inconsistentes.")
    source={r["file"]:r["scores_on"] for r in rows}
    old={r["file"]:r for r in report["synthetic_all"]["images"]}
    if len(old)!=len(report["synthetic_all"]["images"]) or set(old)!={r["file"] for r in data["accepted"]}:
        raise ValueError("Candidatos V2 inconsistentes.")
    for entry in data["accepted"]:
        row=old[entry["file"]]
        rebuilt=score_case(entry,[r["score_on"] for r in row["states"]],source[entry["source"]])
        if any(row.get(k)!=v for k,v in rebuilt.items()):
            raise ValueError("Estados V2 inconsistentes: "+entry["file"])
    if summarize_cases(list(old.values()))!=report["synthetic_all"]["summary"]:
        raise ValueError("Resumo sintético V2 inconsistente.")
    predictor=SegmentPredictor(checkpoint,report["checkpoint_sha256"],architecture="OdinSegmentV2")
    if predictor.training_support!=support or predictor.parameter_count!=report["parameter_count"]:
        raise ValueError("Contrato V2 incompatível.")
    # Reproduce the parent on training examples only before fitting. Reserved
    # scores are used for integrity/reporting, never for optimization or selection.
    from .audit_segments import SCORE_TOLERANCE
    for s in data["real_train"]:
        if max(abs(a-b) for a,b in zip(predictor.predict(s.pixels),source[s.file]))>SCORE_TOLERANCE:
            raise ValueError("Checkpoint não reproduz treino real V2.")
    for r in data["train"]:
        scores=predictor.predict(data["by_path"][r["file"]].pixels)
        if max(abs(a-b["score_on"]) for a,b in zip(scores,old[r["file"]]["states"]))>SCORE_TOLERANCE:
            raise ValueError("Checkpoint não reproduz treino sintético V2.")
    return {"state":predictor.copy_state_dict(),"old":old,"checkpoint":checkpoint,
            "checkpoint_sha256":predictor.sha256,"report":path,
            "report_sha256":sha256(raw).hexdigest()}


def verify_parent(parent):
    if (sha256(parent["checkpoint"].read_bytes()).hexdigest()!=parent["checkpoint_sha256"]
            or sha256(parent["report"].read_bytes()).hexdigest()!=parent["report_sha256"]):
        raise ValueError("Referência V2 alterada durante o refinamento.")


def refine_weights(labels,changed,base):
    import torch
    # Dark neighbors of an added lit segment, irrespective of segment ID.
    positions=torch.tensor([(s.x,s.y) for s in SEGMENTS],dtype=torch.float32,device=labels.device)
    distance=torch.cdist(positions,positions)
    adjacent=(distance>0)&(distance<=60)
    near_extra=((changed&(labels==1)).float()@adjacent.float())>0
    weight=base*torch.where(near_extra&(labels==0),3.,1.)
    weight[:,NAMES.index("PONTO")]*=3.
    return weight


def margin_loss(logits,labels,weights):
    import torch
    from torch.nn import functional as F
    known=torch.isfinite(labels)
    signed=logits*torch.where(labels==1,1.,-1.)
    w=torch.where(known,weights,0.)
    # Encourage margin beyond the operational 90/10 boundary (logit 2.197).
    return (F.softplus(4.6-signed)*w).sum()/w.sum()


def stress_tensor(values,dx,dy,gain):
    import cv2
    import numpy as np
    from .neural_model import tensor
    h,w=values.shape
    shifted=cv2.warpAffine(values,np.float32([[1,0,dx],[0,1,dy]]),(w,h),
                           borderMode=cv2.BORDER_REPLICATE)
    return tensor(np.clip(shifted.astype(np.float32)*gain,0,255))


def training_stress_views(examples):
    import torch
    # Fixed, moderate perturbations of training photos only, not physical tests.
    return (torch.stack([stress_tensor(s.pixels,-3,2,.90) for s in examples]),
            torch.stack([stress_tensor(s.pixels,3,-2,1.08) for s in examples]))


def selection_key(canonical,stress,labels,changed,real,quality):
    import torch
    key,rates=quality(canonical,labels,changed,real)
    stressed=[quality(p,labels,changed,real)[0] for p in stress]
    known=torch.isfinite(labels)
    true=torch.cat([torch.where(labels==1,p,1-p)[known] for p in (canonical,*stress)])
    # First preserve exact canonical training quality, then stress robustness
    # and the low-confidence tail; do not inspect reserved/crossed examples.
    return (key[0],key[1],key[2],min(k[0] for k in stressed),
            min(k[2] for k in stressed),float(torch.quantile(true,.01)),float(true.mean())),rates
