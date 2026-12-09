"""Train experimental ODIN SEGMENT V1 on saved observed-state annotations."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3

from .segment_annotation_store import ROOT, DEFAULT_DB
from .segment_training_data import read_samples, unique_samples, coverage
from .segment_geometry import SIZE
from .segment_annotation import NAMES

THRESHOLD=.90


def summarize(scores,samples):
    """Abstentions count as failures; unknown annotations never count as OFF."""
    segments={n:{"on":0,"off":0,"unknown":0,"correct_on":0,"correct_off":0,
                 "wrong":0,"uncertain":0} for n in NAMES}
    images=[]
    for sample,values in zip(samples,scores):
        predicted=[]
        correct=known=0
        for name,truth,score in zip(NAMES,sample.observed,values):
            pred=1 if score>=THRESHOLD else 0 if score<=1-THRESHOLD+1e-8 else None
            predicted.append(pred)
            row=segments[name]
            if truth is None:
                row["unknown"]+=1
                continue
            known+=1
            row["on" if truth else "off"]+=1
            if pred==truth:
                row["correct_on" if truth else "correct_off"]+=1
                correct+=1
            elif pred is None:
                row["uncertain"]+=1
            else:
                row["wrong"]+=1
        images.append({**sample.metadata(),"scores_on":list(values),"predicted":predicted,
                       "known":known,"correct":correct})
    for row in segments.values():
        total=row["on"]+row["off"]
        row["accuracy"]=(row["correct_on"]+row["correct_off"])/total if total else None
        row["recall_on"]=row["correct_on"]/row["on"] if row["on"] else None
        row["recall_off"]=row["correct_off"]/row["off"] if row["off"] else None
        row["both_states_supported"]=bool(row["on"] and row["off"])
    total=sum(r["known"] for r in images)
    correct=sum(r["correct"] for r in images)
    return {"known":total,"correct":correct,"accuracy":correct/total if total else None,
            "unknown":len(samples)*len(NAMES)-total,
            "uncertain":sum(r["uncertain"] for r in segments.values()),
            "wrong":sum(r["wrong"] for r in segments.values()),
            "fully_correct_images":sum(r["known"]>0 and r["known"]==r["correct"] for r in images),
            "by_segment":segments,"images":images}


def train(dataset,database,output,epochs=150,seed=42,batch_size=4):
    import numpy as np
    import torch
    from .neural_model import tensor
    from .segment_model import SegmentNet,ARCHITECTURE,label_tensor,balanced_weights,masked_bce

    dataset,database,output=map(lambda p:Path(p).resolve(),(dataset,database,output))
    if epochs<1 or batch_size<1 or output.exists():
        raise ValueError("Use épocas/batch positivos e diretório de saída novo.")
    if output.is_relative_to(dataset) or output==database.parent or database.is_relative_to(output):
        raise ValueError("Saída deve ficar separada dos dados e do banco.")
    samples=read_samples(dataset,database)
    unique=unique_samples(samples)
    labels=label_tensor(unique)
    if not torch.isfinite(labels).any() or not (labels==1).any() or not (labels==0).any():
        raise ValueError("Treino exige exemplos observados acesos e apagados.")
    train_indices=torch.isfinite(labels).any(dim=1).nonzero().flatten().numpy()
    weights=balanced_weights(labels)
    torch.manual_seed(seed)
    torch.set_num_threads(min(4,torch.get_num_threads()))
    rng=np.random.default_rng(seed)
    model=SegmentNet()
    optimizer=torch.optim.AdamW(model.parameters(),lr=.002)
    scheduler=torch.optim.lr_scheduler.CosineAnnealingLR(optimizer,T_max=epochs,eta_min=.0002)
    inputs=torch.stack([tensor(s.pixels) for s in unique])
    best_key=None
    best_state=None
    best_epoch=0
    history=[]
    consecutive=0

    def predict():
        model.eval()
        with torch.inference_mode():
            result=torch.cat([model(x).sigmoid() for x in inputs.split(batch_size)])
        if not torch.isfinite(result).all():
            raise ValueError("Saída neural não finita.")
        return result

    for epoch in range(1,epochs+1):
        model.train()
        order=rng.permutation(train_indices)
        total_loss=0.
        for start in range(0,len(order),batch_size):
            idx=order[start:start+batch_size]
            x=torch.stack([tensor(unique[i].pixels,rng) if rng.random()<.5 else inputs[i] for i in idx])
            optimizer.zero_grad()
            loss=masked_bce(model(x),labels[idx],weights[idx])
            if not torch.isfinite(loss):
                raise ValueError("Perda não finita.")
            loss.backward()
            optimizer.step()
            total_loss+=float(loss.item())*len(idx)
        scheduler.step()
        probs=predict()
        known=torch.isfinite(labels)
        correct=((labels==1)&(probs>=THRESHOLD))|((labels==0)&(probs<=1-THRESHOLD+1e-8))
        per_state=[]
        for state in (0,1):
            support=(labels==state).sum(0)
            hits=(correct&(labels==state)).sum(0)
            per_state.extend((hits[support>0]/support[support>0]).tolist())
        true_scores=torch.where(labels==1,probs,1-probs)[known]
        accuracy=float(correct.sum()/known.sum())
        key=(min(per_state),sum(per_state)/len(per_state),accuracy,float(true_scores.mean()))
        if best_key is None or key>best_key:
            best_key,best_epoch=key,epoch
            best_state={k:v.detach().clone() for k,v in model.state_dict().items()}
        row={"epoch":epoch,"loss":round(total_loss/len(order),6),
             "observed_accuracy":round(accuracy,6),"worst_supported_state_recall":round(key[0],6)}
        history.append(row)
        print(json.dumps(row),flush=True)
        consecutive=consecutive+1 if bool(correct[known].all()) else 0
        if consecutive>=5:
            break

    model.load_state_dict(best_state)
    probabilities=predict().tolist()
    by_hash={s.pixel_sha256:p for s,p in zip(unique,probabilities)}
    evaluation=summarize([by_hash[s.pixel_sha256] for s in samples],samples)
    support=coverage(unique)
    unsupported=[n for n,r in support.items() if not (r["on"] and r["off"])]
    if [s.metadata() for s in read_samples(dataset,database)]!=[s.metadata() for s in samples]:
        raise ValueError("Fotos ou revisões mudaram durante o treinamento; resultado não salvo.")
    output.mkdir(parents=True,exist_ok=False)
    checkpoint=output/"segment_model.pt"
    with checkpoint.open("xb") as handle:
        torch.save({"architecture":ARCHITECTURE,"state_dict":best_state,"segments":list(NAMES),
                    "input_size":list(SIZE),"threshold":THRESHOLD,"training_support":support,
                    "experimental_only":True},handle)
    report={"schema":"odin-segment-training-v1","architecture":ARCHITECTURE,
            "experimental_only":True,"production_approved":False,"activated":False,
            "independent_test":False,"evaluation":"training_resubstitution",
            "dataset":str(dataset),"database":str(database),"checkpoint":str(checkpoint),
            "checkpoint_sha256":sha256(checkpoint.read_bytes()).hexdigest(),
            "seed":seed,"epochs_run":len(history),"best_epoch":best_epoch,
            "parameter_count":sum(p.numel() for p in model.parameters()),"threshold":THRESHOLD,
            "images_total":len(samples),"images_unique":len(unique),"images_used":len(train_indices),
            "human_reviewed":sum(s.human_reviewed for s in samples),
            "training_support":support,"segments_without_both_states":unsupported,
            "history":history,"training_evaluation":evaluation,
            "limitations":["Anotações automáticas são pseudo-rótulos, não verdade física independente.",
                           "Métricas de reaplicação ao treino, não generalização.",
                           "Estados esperados e coordenadas não são alvos desta versão.",
                           "Cobertura de ambos os estados por segmento pode faltar. Sem ativação."]}
    with (output/"report.json").open("x",encoding="utf-8") as handle:
        json.dump(report,handle,ensure_ascii=False,indent=2,allow_nan=False)
    return report


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--epochs",type=int,default=150)
    parser.add_argument("--seed",type=int,default=42)
    parser.add_argument("--batch-size",type=int,default=4)
    parser.add_argument("--output",type=Path,default=ROOT/"reports"/"segment_v1")
    args=parser.parse_args(argv)
    try:
        output=args.output.resolve()
        if output.parent!=(ROOT/"reports").resolve() or not re.fullmatch(r"segment_v[1-9][0-9]*",output.name):
            raise ValueError("Use diretório novo reports/segment_vN.")
        result=train(ROOT/"dataset",DEFAULT_DB,output,args.epochs,args.seed,args.batch_size)
        evaluation=result["training_evaluation"]
        print(f"ODIN SEGMENT | {evaluation['correct']}/{evaluation['known']} estados observados")
        print("Sem ambos os estados:",result["segments_without_both_states"])
        print("Relatório:",output/"report.json")
        return 0 if evaluation["correct"]==evaluation["known"] and not result["segments_without_both_states"] else 1
    except (OSError,ValueError,KeyError,TypeError,sqlite3.Error,ImportError,RuntimeError) as exc:
        print("ERRO:",exc)
        return 2


if __name__=="__main__":
    raise SystemExit(main())
