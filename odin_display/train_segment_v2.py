"""Train a fresh experimental ODIN SEGMENT V2; never activate a candidate."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3
from time import perf_counter

from .audit_resilience import load_batch
from .audit_segments import identity
from .audit_segment_resilience import evaluate_candidates,priority
from .neural_evaluation import latency_stats
from .segment_annotation_store import ROOT,DEFAULT_DB
from .segment_annotation import NAMES
from .segment_refinement_data import prepare,examples,SPLIT_SEED
from .segment_training_data import read_samples,coverage
from .segment_stress_metrics import summarize_cases,group_cases,segment_counts,dim_summary
from .train_segments import THRESHOLD,summarize


def training_weights(labels,changed,real):
    import torch
    from .segment_model import balanced_weights
    base=balanced_weights(labels)
    emphasis=torch.where(changed,torch.where(labels==0,6.,3.),1.)
    return base*emphasis*torch.where(real[:,None],3.,1.)


def training_quality(probs,labels,changed,real):
    import torch
    known=torch.isfinite(labels)
    correct=((labels==1)&(probs>=THRESHOLD))|((labels==0)&(probs<=1-THRESHOLD+1e-8))
    groups={"real":known&real[:,None],"extra":changed&(labels==1),
            "missing":changed&(labels==0),"preserved":known&~changed&~real[:,None]}
    rates={}
    for name,mask in groups.items():
        if not mask.any():
            raise ValueError("Grupo sem suporte de treino: "+name)
        rates[name]=float(correct[mask].float().mean())
    confidence=torch.where(labels==1,probs,1-probs)[known]
    key=(min(rates.values()),sum(rates.values())/len(rates),float(correct[known].float().mean()),
         float(confidence.mean()))
    return key,rates


def fit(examples_,epochs,seed,batch_size,*,parent_state=None):
    import numpy as np
    import torch
    from .neural_model import tensor
    from .segment_model import label_tensor,masked_bce
    from .segment_model_v2 import SegmentNetV2,focus_weights
    labels=label_tensor(examples_)
    changed=torch.tensor([s.changed for s in examples_],dtype=torch.bool)
    real=torch.tensor([s.real for s in examples_],dtype=torch.bool)
    weights=training_weights(labels,changed,real)
    refining=parent_state is not None
    if refining:
        from .segment_final_refinement import refine_weights,margin_loss,training_stress_views,selection_key
        weights=refine_weights(labels,changed,weights)
    indices=torch.isfinite(labels).any(1).nonzero().flatten().numpy()
    if not len(indices):
        raise ValueError("Sem exemplos rotulados.")
    torch.manual_seed(seed)
    torch.set_num_threads(min(4,torch.get_num_threads()))
    rng=np.random.default_rng(seed)
    model=SegmentNetV2()
    if refining:
        model.load_state_dict(parent_state,strict=True)
    opt=torch.optim.AdamW(model.parameters(),lr=.00025 if refining else .002)
    scheduler=torch.optim.lr_scheduler.CosineAnnealingLR(opt,T_max=epochs,
                                                        eta_min=.00002 if refining else .0002)
    inputs=torch.stack([tensor(s.pixels) for s in examples_])
    best=None
    best_state=None
    history=[]
    consecutive=0
    if refining:
        views=training_stress_views(examples_)
        def probabilities(values):
            model.eval()
            with torch.inference_mode():
                p=torch.cat([model(x).sigmoid() for x in values.split(batch_size)])
            if not torch.isfinite(p).all():
                raise ValueError("Scores não finitos.")
            return p
        best,rates=selection_key(probabilities(inputs),[probabilities(v) for v in views],
                                  labels,changed,real,training_quality)
        best_epoch=0
        best_state={k:v.detach().clone() for k,v in model.state_dict().items()}
        history.append({"epoch":0,"loss":None,"known_accuracy":best[2],
                        "worst_group":best[0],"stress_worst_group":best[3],
                        "stress_min_accuracy":best[4],"margin_p01":best[5],**rates})
    for epoch in range(1,epochs+1):
        model.train()
        order=rng.permutation(indices)
        loss_sum=0.
        for start in range(0,len(order),batch_size):
            idx=order[start:start+batch_size]
            x=torch.stack([tensor(examples_[i].pixels,rng) if rng.random()<.5 else inputs[i] for i in idx])
            opt.zero_grad()
            logits=model(x)
            focused=focus_weights(logits,labels[idx],weights[idx])
            loss=masked_bce(logits,labels[idx],focused)
            if refining:
                loss=loss+.25*margin_loss(logits,labels[idx],focused)
            if not torch.isfinite(loss):
                raise ValueError("Perda não finita.")
            loss.backward()
            opt.step()
            loss_sum+=float(loss.item())*len(idx)
        scheduler.step()
        model.eval()
        with torch.inference_mode():
            probs=torch.cat([model(x).sigmoid() for x in inputs.split(batch_size)])
        if not torch.isfinite(probs).all():
            raise ValueError("Scores não finitos.")
        if refining:
            key,rates=selection_key(probs,[probabilities(v) for v in views],
                                     labels,changed,real,training_quality)
        else:
            key,rates=training_quality(probs,labels,changed,real)
        if best is None or key>best:
            best=key
            best_epoch=epoch
            best_state={k:v.detach().clone() for k,v in model.state_dict().items()}
        row={"epoch":epoch,"loss":round(loss_sum/len(order),6),
             "known_accuracy":key[2],"worst_group":key[0],**rates}
        if refining:
            row.update(stress_worst_group=key[3],stress_min_accuracy=key[4],margin_p01=key[5])
        history.append(row)
        print(json.dumps(row),flush=True)
        perfect=key[2]==1. and (not refining or key[4]==1.)
        consecutive=consecutive+1 if perfect else 0
        if consecutive>=5 and (not refining or epoch>=30):
            break
    return best_state,best_epoch,history,sum(p.numel() for p in model.parameters())


def evaluate_split(rows,old,parent=None):
    summary=summarize_cases(rows)
    previous=summarize_cases([old[r["file"]] for r in rows])
    hi=[r for r in rows if priority(r)]
    result={"summary":summary,"v1_same_subset":previous,"by_kind":group_cases(rows,"kind"),
            "by_mode":group_cases(rows,"mode"),"by_segment":segment_counts(rows),
            "dim":dim_summary(rows),"priority_hi":summarize_cases(hi),
            "latency":latency_stats([r["elapsed_ms"] for r in rows]),"images":rows}
    if parent is not None:
        result["v2_same_subset"]=summarize_cases([parent[r["file"]] for r in rows])
    return result


def goals(real,subsets,latency):
    checks={"real_all_known_correct":real["known"]>0 and real["correct"]==real["known"],
            "mean_latency_le_5ms":latency["mean_ms"]<=5}
    for name,record in subsets.items():
        s=record["summary"]
        changed=s["changed"]
        checks[name+"_extra_100"]=changed["on"]>0 and changed["correct_on"]==changed["on"]
        checks[name+"_missing_100"]=changed["off"]>0 and changed["correct_off"]==changed["off"]
        checks[name+"_preserved_999"]=s["preserved"]["known"]>0 and s["preserved"]["accuracy"]>=.999
        hi=record["priority_hi"]
        checks[name+"_hi_100"]=hi["images"]>0 and hi["all_known_correct_images"]==hi["images"]
    return checks


def train(dataset,database,batch,model_dir,audit_path,output,epochs=300,seed=42,batch_size=8,*,parent_dir=None):
    import torch
    from .segment_model_v2 import ARCHITECTURE
    from .segment_inference import SegmentPredictor
    dataset,database,batch,model_dir,audit_path,output=map(lambda p:Path(p).resolve(),
                                      (dataset,database,batch,model_dir,audit_path,output))
    if (not 1<=epochs<=300 or batch_size<1 or output.exists()
            or any(output.is_relative_to(p) or p.is_relative_to(output)
                   for p in (dataset,database.parent,batch,model_dir,audit_path))):
        raise ValueError("Saída nova separada e limite de 1–300 épocas exigidos.")
    data=prepare(dataset,database,batch,model_dir,audit_path)
    train_examples=examples(data["real_train"],data["train"],data["by_path"])
    support=coverage(train_examples)
    parent=None
    if parent_dir is not None:
        from .segment_final_refinement import load_parent,verify_parent,POLICY
        parent_dir=Path(parent_dir).resolve()
        if output.is_relative_to(parent_dir) or parent_dir.is_relative_to(output):
            raise ValueError("Saída V3 deve preservar integralmente a V2.")
        parent=load_parent(parent_dir,data,support,dataset,database,batch)
    state,best_epoch,history,parameters=fit(train_examples,epochs,seed,batch_size,
                                          parent_state=None if parent is None else parent["state"])
    def verify():
        if parent is not None:
            verify_parent(parent)
        _,_,manifest=load_batch(batch,dataset)
        if (manifest!=data["manifest_sha256"] or identity(read_samples(dataset,database))!=identity(data["real"])
                or sha256((model_dir/"segment_model.pt").read_bytes()).hexdigest()!=data["v1_checkpoint_sha256"]
                or sha256((model_dir/"report.json").read_bytes()).hexdigest()!=data["training_report_sha256"]
                or sha256(audit_path.read_bytes()).hexdigest()!=data["audit_sha256"]):
            raise ValueError("Dados ou referência V1 mudaram durante o treinamento.")
    verify()
    output.mkdir(parents=True,exist_ok=False)
    checkpoint=output/"segment_model.pt"
    with checkpoint.open("xb") as handle:
        torch.save({"architecture":ARCHITECTURE,"state_dict":state,"segments":list(NAMES),
                    "input_size":[200,660],"threshold":THRESHOLD,"training_support":support,
                    "experimental_only":True},handle)
    digest=sha256(checkpoint.read_bytes()).hexdigest()
    predictor=SegmentPredictor(checkpoint,digest,architecture=ARCHITECTURE)
    if predictor.parameter_count!=parameters or predictor.training_support!=support:
        raise ValueError("Checkpoint V2 incompatível com o treinamento.")
    real=data["real"]
    for i in range(5):
        predictor.predict(real[i%len(real)].pixels)
    scores={}
    timings=[]
    for sample in real:
        start=perf_counter()
        scores[sample.file]=predictor.predict(sample.pixels)
        timings.append((perf_counter()-start)*1000)
    real_metrics=summarize([scores[s.file] for s in real],real)
    real_train=summarize([scores[s.file] for s in data["real_train"]],data["real_train"])
    real_reserved=summarize([scores[s.file] for s in data["real_reserved"]],data["real_reserved"])
    rows=evaluate_candidates(data["samples"],data["accepted"],predictor,scores)
    lookup={r["file"]:r for r in rows}
    parent_rows=None if parent is None else parent["old"]
    splits={name:evaluate_split([lookup[r["file"]] for r in data[name]],data["old"],parent_rows)
            for name in ("train","reserved","cross")}
    full=evaluate_split(rows,data["old"],parent_rows)
    latency=latency_stats(timings+[r["elapsed_ms"] for r in rows])
    checks=goals(real_metrics,{"train":splits["train"],"reserved":splits["reserved"],"all":full},latency)
    checks["real_reserved_all_known_correct"]=real_reserved["known"]>0 and real_reserved["correct"]==real_reserved["known"]
    checks["all_candidates_screened"]=not data["rejected"]
    if parent is not None:
        checks["all_known_synthetic_correct"]=full["summary"]["all"]["known"]>0 and full["summary"]["all"]["correct"]==full["summary"]["all"]["known"]
    unsupported=[n for n,r in support.items() if not (r["on"] and r["off"])]
    verify()
    if sha256(checkpoint.read_bytes()).hexdigest()!=digest:
        raise ValueError("Checkpoint V2 alterado.")
    report={"schema":"odin-segment-refinement-v2","architecture":ARCHITECTURE,
            "experimental_only":True,"production_approved":False,"activated":False,
            "independent_test":False,"human_reviewed_synthetic":False,"fresh_initialization":True,
            "checkpoint":str(checkpoint),"checkpoint_sha256":digest,
            "dataset":str(dataset),"database":str(database),"batch":str(batch),
            "v1_checkpoint_sha256":data["v1_checkpoint_sha256"],
            "v1_training_report_sha256":data["training_report_sha256"],
            "v1_audit_sha256":data["audit_sha256"],"manifest_sha256":data["manifest_sha256"],
            "split_seed":SPLIT_SEED,"seed":seed,"epochs_run":len(history),"best_epoch":best_epoch,
            "parameter_count":parameters,"threshold":THRESHOLD,"cpu_threads":predictor.threads,
            "holdout_source_hashes":data["hold"],"rejected_candidates":data["rejected"],
            "split":{n:[r["file"] for r in data[n]] for n in ("train","reserved","cross")},
            "training_support":support,"segments_without_both_training_states":unsupported,
            "history":history,"real_regression":real_metrics,"real_train":real_train,
            "real_reserved":real_reserved,"synthetic_train":splits["train"],
            "synthetic_reserved":splits["reserved"],"synthetic_cross_excluded":splits["cross"],
            "synthetic_all":full,"latency":latency,"goals":checks,"known_state_goal_met":all(checks.values()),
            "coverage_complete":not unsupported and not full["summary"]["changed"]["unknown_reference"]
                and all(r["changed"]["total"] for r in full["by_segment"].values()),
            "limitations":["Reserva por hash de origem/doador, não por placa física; já observada no diagnóstico V1.",
                           "V2 começa com pesos novos; reserva não seleciona épocas.",
                           "Cruzados excluídos do treino e da reserva; avaliação apenas diagnóstica.",
                           "Dim com referência desconhecida não pontua nem ensina apagado.",
                           "Regressão e sintéticos não homologam produção. Sem ativação."]}
    if parent is not None:
        report.update(schema="odin-segment-refinement-v3",fresh_initialization=False,
                      refinement_policy=POLICY,epochs_run=len(history)-1,
                      v2_checkpoint_sha256=parent["checkpoint_sha256"],
                      v2_report_sha256=parent["report_sha256"],
                      limitations=["Mesma partição V2; reserva e cruzados não entram no treino ou seleção.",
                                   "Refinamento escolhido após diagnóstico V2; reserva reutilizada não é teste cego.",
                                   "Estresse de treino usa translação/brilho moderados, não placas físicas.",
                                   "Desconhecidos não pontuam; sem cobertura física 1A/1B e dim.",
                                   "Arquitetura OdinSegmentV2 preservada; sem ativação."])
    with (output/"report.json").open("x",encoding="utf-8") as handle:
        json.dump(report,handle,ensure_ascii=False,indent=2,allow_nan=False)
    return report


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch",type=Path,required=True)
    parser.add_argument("--audit",type=Path,required=True)
    parser.add_argument("--epochs",type=int,default=300)
    parser.add_argument("--seed",type=int,default=42)
    parser.add_argument("--batch-size",type=int,default=8)
    parser.add_argument("--output",type=Path,default=ROOT/"reports"/"segment_v2")
    args=parser.parse_args(argv)
    try:
        output=args.output.resolve()
        if (output.parent!=(ROOT/"reports").resolve()
                or not re.fullmatch(r"segment_v(?:[2-9]|[1-9][0-9]+)",output.name)):
            raise ValueError("Use diretório novo reports/segment_vN (N>=2).")
        result=train(ROOT/"dataset",DEFAULT_DB,args.batch,ROOT/"reports"/"segment_v1",
                     args.audit,output,args.epochs,args.seed,args.batch_size)
        for name in ("real_regression","real_reserved"):
            r=result[name]
            print(name,f"{r['correct']}/{r['known']}")
        for name in ("synthetic_train","synthetic_reserved","synthetic_all"):
            r=result[name]["summary"]["changed"]
            print(name,f"EXTRA={r['correct_on']}/{r['on']} FALTA={r['correct_off']}/{r['off']}")
        print("Metas:",result["goals"])
        print("Cobertura completa:",result["coverage_complete"])
        print("Relatório:",output/"report.json")
        return 0 if result["known_state_goal_met"] and result["coverage_complete"] else 1
    except (OSError,ValueError,KeyError,TypeError,ImportError,RuntimeError,sqlite3.Error) as exc:
        print("ERRO:",exc)
        return 2


if __name__=="__main__":
    raise SystemExit(main())
