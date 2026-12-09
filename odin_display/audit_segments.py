"""Stage 4: reload, reproduce and time the saved ODIN SEGMENT checkpoint."""
import argparse
from collections import defaultdict
from hashlib import sha256
import json
import math
from pathlib import Path
import sqlite3
from time import perf_counter

from .neural_evaluation import latency_stats
from .segment_annotation_store import ROOT,DEFAULT_DB
from .segment_annotation import NAMES
from .segment_training_data import read_samples,unique_samples,coverage
from .segment_inference import SegmentPredictor
from .train_segments import THRESHOLD,summarize

SCORE_TOLERANCE=1e-4


def identity(samples):
    # Round-trip tuples exactly as the training report serialized them.
    return json.loads(json.dumps([s.metadata() for s in samples]))


def check_baseline(report,samples,dataset,database,checkpoint):
    if (report["schema"]!="odin-segment-training-v1"
            or report["architecture"]!="OdinSegmentV1"
            or report["experimental_only"] is not True
            or report["production_approved"] is not False
            or report["activated"] is not False
            or report["independent_test"] is not False
            or report["evaluation"]!="training_resubstitution"
            or report["threshold"]!=THRESHOLD
            or Path(report["dataset"]).resolve()!=dataset
            or Path(report["database"]).resolve()!=database
            or Path(report["checkpoint"]).resolve()!=checkpoint):
        raise ValueError("Relatório de treinamento incompatível.")
    baseline=report["training_evaluation"]
    rows=baseline["images"]
    current=identity(samples)
    if len(rows)!=len(current) or any(
            {k:r.get(k) for k in meta}!=meta for r,meta in zip(rows,current)):
        raise ValueError("Fotografias ou revisões diferem do treinamento.")
    unique=unique_samples(samples)
    support=coverage(unique)
    unsupported=[n for n,v in support.items() if not (v["on"] and v["off"])]
    if (report["images_total"]!=len(samples) or report["images_unique"]!=len(unique)
            or report["images_used"]!=sum(any(v is not None for v in s.observed) for s in unique)
            or report["training_support"]!=support
            or report["segments_without_both_states"]!=unsupported
            or report["human_reviewed"]!=sum(s.human_reviewed for s in samples)):
        raise ValueError("Cobertura do relatório não corresponde às anotações.")
    scores=[r["scores_on"] for r in rows]
    if any(len(row)!=len(NAMES) or any(type(v) not in (int,float) or not math.isfinite(v)
                                       or not 0<=v<=1 for v in row) for row in scores):
        raise ValueError("Scores de referência inválidos.")
    reproduced=json.loads(json.dumps(summarize(scores,samples)))
    if reproduced!=baseline:
        raise ValueError("Métricas do relatório de treino inconsistentes.")
    return baseline,support,unsupported


def evaluate_expected(evaluation):
    """Only labels with known observed AND expected states support comparison."""
    counts={"known_pairs":0,"normal":0,"missing":0,"extra":0,
            "normal_correct":0,"missing_observed_correct":0,"extra_observed_correct":0,
            "unknown_pairs":0}
    findings=[]
    for row in evaluation["images"]:
        for i,name in enumerate(NAMES):
            actual,expected,pred=row["observed"][i],row["expected"][i],row["predicted"][i]
            if actual is None or expected is None:
                counts["unknown_pairs"]+=1
                continue
            counts["known_pairs"]+=1
            kind="normal" if actual==expected else "missing" if actual==0 else "extra"
            counts[kind]+=1
            counts["normal_correct" if kind=="normal" else kind+"_observed_correct"]+=int(pred==actual)
            if kind!="normal":
                findings.append({"file":row["file"],"segment":name,"kind":kind,
                                 "observed":actual,"expected":expected,"predicted":pred,
                                 "score_on":row["scores_on"][i]})
    return {**counts,"findings":findings}


def audit(dataset,database,checkpoint,training_report,*,repeats=3):
    dataset,database,checkpoint,training_report=(
        Path(p).resolve() for p in (dataset,database,checkpoint,training_report))
    if type(repeats) is not int or not 1<=repeats<=20:
        raise ValueError("Repetições devem estar entre 1 e 20.")
    source=training_report.read_bytes()
    report=json.loads(source)
    samples=read_samples(dataset,database)
    baseline,support,unsupported=check_baseline(report,samples,dataset,database,checkpoint)
    load_start=perf_counter()
    predictor=SegmentPredictor(checkpoint,report["checkpoint_sha256"])
    load_ms=(perf_counter()-load_start)*1000
    if (predictor.training_support!=support
            or predictor.parameter_count!=report["parameter_count"]):
        raise ValueError("Metadados do checkpoint incompatíveis com o treinamento.")
    for i in range(5):
        predictor.predict(samples[i%len(samples)].pixels)
    first_scores=[]
    timings=[]
    repeat_max_delta=0.
    repeat_state_changes=0
    per_image=[[] for _ in samples]
    def states(scores):
        return tuple(1 if v>=THRESHOLD else 0 if v<=1-THRESHOLD+1e-8 else None for v in scores)
    for repeat in range(repeats):
        for i,sample in enumerate(samples):
            start=perf_counter()
            scores=predictor.predict(sample.pixels)
            elapsed=(perf_counter()-start)*1000
            timings.append(elapsed)
            per_image[i].append(elapsed)
            if repeat==0:
                first_scores.append(scores)
            else:
                repeat_max_delta=max(repeat_max_delta,max(abs(a-b) for a,b in zip(scores,first_scores[i])))
                repeat_state_changes+=sum(a!=b for a,b in zip(states(scores),states(first_scores[i])))
    evaluation=summarize(first_scores,samples)
    changes=[]
    max_delta=0.
    near_threshold=[]
    groups=defaultdict(lambda:{"images":0,"known":0,"correct":0,"fully_correct_images":0})
    for i,(old,new) in enumerate(zip(baseline["images"],evaluation["images"])):
        new["latency"]=latency_stats(per_image[i])
        group=groups[new["file"].split("/")[0]]
        group["images"]+=1
        group["known"]+=new["known"]
        group["correct"]+=new["correct"]
        group["fully_correct_images"]+=int(new["known"]>0 and new["known"]==new["correct"])
        for j,name in enumerate(NAMES):
            a,b=old["scores_on"][j],new["scores_on"][j]
            max_delta=max(max_delta,abs(a-b))
            truth=new["observed"][j]
            if old["predicted"][j]!=new["predicted"][j]:
                changes.append({"file":new["file"],"segment":name,"observed":truth,
                                "before":old["predicted"][j],"after":new["predicted"][j],
                                "score_before":a,"score_after":b})
            if truth is not None:
                confidence=b if truth==1 else 1-b
                if confidence<THRESHOLD+.01:
                    near_threshold.append({"file":new["file"],"segment":name,
                                           "observed":truth,"score_correct_state":confidence})
    for group in groups.values():
        group["accuracy"]=group["correct"]/group["known"] if group["known"] else None
    if (identity(read_samples(dataset,database))!=identity(samples)
            or sha256(checkpoint.read_bytes()).hexdigest()!=predictor.sha256
            or training_report.read_bytes()!=source):
        raise ValueError("Dados, relatório ou checkpoint mudaram durante a auditoria.")
    known_changes=sum(r["observed"] is not None for r in changes)
    reproduced=(known_changes==0 and evaluation["correct"]==baseline["correct"]
                and evaluation["known"]==baseline["known"])
    goal=(reproduced and evaluation["known"]>0 and evaluation["correct"]==evaluation["known"]
          and repeat_state_changes==0 and not unsupported and max_delta<=SCORE_TOLERANCE)
    return {"schema":"odin-segment-audit-v1","experimental_only":True,
            "production_approved":False,"activated":False,"independent_test":False,
            "evaluation_type":"training_regression","dataset":str(dataset),"database":str(database),
            "checkpoint":str(checkpoint),"checkpoint_sha256":predictor.sha256,
            "training_report_sha256":sha256(source).hexdigest(),"threshold":THRESHOLD,
            "parameter_count":predictor.parameter_count,"cpu_threads":predictor.threads,
            "reproduced_known_states":reproduced,"all_known_correct":evaluation["known"]>0
                and evaluation["correct"]==evaluation["known"],
            "goal_met":goal,"segments_without_both_states":unsupported,
            "reference_correct":baseline["correct"],"reference_known":baseline["known"],
            "score_tolerance":SCORE_TOLERANCE,"max_score_delta":max_delta,
            "scores_within_tolerance":max_delta<=SCORE_TOLERANCE,
            "prediction_changes":changes,"known_prediction_changes":known_changes,
            "repeat_max_score_delta":repeat_max_delta,"repeat_state_changes":repeat_state_changes,
            "near_threshold":near_threshold,"checkpoint_load_ms":load_ms,
            "latency_scope":"V plane in memory, tensor conversion + CPU inference + sigmoid + scores",
            "warmup_predictions":5,"repeats":repeats,"latency":latency_stats(timings),
            "by_folder":dict(sorted(groups.items())),"observed_evaluation":evaluation,
            "expected_state_comparison":evaluate_expected(evaluation),
            "limitations":["Reaplicação às mesmas fotos e pseudo-rótulos do treino.",
                           "Pontuações sigmoid não são probabilidades calibradas.",
                           "Latência exclui captura, decodificação PNG, Qt e interface.",
                           "Estados esperados servem somente para análise posterior, não julgamento.",
                           "Sem validação sintética, física independente ou ativação nesta etapa."]}


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir",type=Path,default=ROOT/"reports"/"segment_v1")
    parser.add_argument("--report",type=Path,required=True)
    parser.add_argument("--repeats",type=int,default=3)
    args=parser.parse_args(argv)
    try:
        output=args.report.resolve()
        model=args.model_dir.resolve()
        if (args.report.exists() or args.report.is_symlink() or output.suffix.lower()!=".json"
                or not output.is_relative_to((ROOT/"reports"/"segment_audit").resolve())
                or output.is_relative_to((ROOT/"dataset").resolve())
                or output.is_relative_to(model) or output.is_relative_to(DEFAULT_DB.parent.resolve())):
            raise ValueError("Informe relatório JSON novo em reports/segment_audit.")
        result=audit(ROOT/"dataset",DEFAULT_DB,model/"segment_model.pt",
                     model/"report.json",repeats=args.repeats)
        output.parent.mkdir(parents=True,exist_ok=True)
        with output.open("x",encoding="utf-8") as handle:
            json.dump(result,handle,ensure_ascii=False,indent=2,allow_nan=False)
        ev=result["observed_evaluation"]
        print(f"ODIN SEGMENT | {ev['correct']}/{ev['known']} estados | "
              f"ERROS={ev['wrong']} | INCERTOS={ev['uncertain']} | DESCONHECIDOS={ev['unknown']}")
        print("Reproduziu treino:",result["reproduced_known_states"])
        print("Sem ambos estados:",result["segments_without_both_states"])
        print("Latência CPU:",result["latency"])
        print("Mudanças em repetições:",result["repeat_state_changes"])
        print("Relatório:",output)
        return 0 if result["goal_met"] else 1
    except (OSError,ValueError,KeyError,TypeError,ImportError,RuntimeError,sqlite3.Error) as exc:
        print("ERRO:",exc)
        return 2


if __name__=="__main__":
    raise SystemExit(main())
