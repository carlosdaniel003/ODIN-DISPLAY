"""Stage 5.3: paired offline V2/V3 comparison, no active inspection changes."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import sqlite3
from time import perf_counter

from .audit_segments import identity,evaluate_expected
from .neural_evaluation import latency_stats
from .segment_annotation import NAMES
from .segment_annotation_store import ROOT,AnnotationStore,generate_all,write_summary
from .segment_inference import SegmentPredictor
from .segment_physical_data import load_candidates,snapshot,select,fingerprint
from .segment_training_data import read_samples,coverage
from .segment_stress_metrics import state
from .train_segments import THRESHOLD,summarize


def compare(scores,samples):
    """Separate visual proxy references from explicitly reviewed observations."""
    a,b=scores
    disagreements=[]
    paired={"both_correct":0,"v2_only_correct":0,"v3_only_correct":0,
            "neither_correct":0,"unknown_reference":0}
    for s,aa,bb in zip(samples,a,b):
        for name,truth,x,y in zip(NAMES,s.observed,aa,bb):
            p,q=state(x),state(y)
            if truth is None:
                key="unknown_reference"
            elif p==truth and q==truth:
                key="both_correct"
            elif p==truth:
                key="v2_only_correct"
            elif q==truth:
                key="v3_only_correct"
            else:
                key="neither_correct"
            paired[key]+=1
            if p!=q or (truth is not None and (p!=truth or q!=truth)):
                disagreements.append({"file":s.file,"segment":name,"observed":truth,
                                      "human_reviewed":s.human_reviewed,"v2":p,"v3":q,
                                      "v2_score_on":x,"v3_score_on":y})
    return {"paired":paired,"disagreements":disagreements}


def group_summary(samples,scores):
    groups=defaultdict(list)
    for i,s in enumerate(samples):
        parts=s.file.split("/")
        groups[parts[0]].append(i)
    def evaluate(indices):
        ss=[samples[i] for i in indices]
        return {"images":len(ss),"v2":compact(summarize([scores[0][i] for i in indices],ss)),
                "v3":compact(summarize([scores[1][i] for i in indices],ss))}
    by_folder={k:evaluate(v) for k,v in sorted(groups.items())}
    groups.clear()
    for i,s in enumerate(samples):
        groups[s.file.split("/")[1]].append(i)
    return by_folder,{k:evaluate(v) for k,v in sorted(groups.items())}


def compact(record):
    return {k:v for k,v in record.items() if k not in ("images","by_segment")}


def evaluate_pair(samples,predictors,repeats=3):
    scores=[[],[]]
    times=[[],[]]
    changes=[0,0]
    for predictor in predictors:
        for i in range(5):
            predictor.predict(samples[i%len(samples)].pixels)
    # Alternate order to reduce systematic warm-cache bias.
    for repeat in range(repeats):
        for i,s in enumerate(samples):
            for j in ((0,1) if (repeat+i)%2==0 else (1,0)):
                start=perf_counter()
                values=predictors[j].predict(s.pixels)
                times[j].append((perf_counter()-start)*1000)
                if repeat==0:
                    scores[j].append(values)
                else:
                    changes[j]+=sum(state(x)!=state(y) for x,y in zip(values,scores[j][i]))
    return scores,times,changes


def audit(photos,database,v2,v3,repeats=3):
    if type(repeats) is not int or not 1<=repeats<=20:
        raise ValueError("Repetições devem estar entre 1 e 20.")
    photos,database=Path(photos).resolve(),Path(database).resolve()
    candidates=load_candidates(v2,v3)
    before=snapshot(photos)
    samples=read_samples(photos,database)
    if [(s.file,s.file_sha256,s.pixel_sha256) for s in samples]!=before:
        raise ValueError("Capturas alteradas durante leitura.")
    chosen,excluded=select(samples,candidates[0]["known"])
    predictors=[SegmentPredictor(c["checkpoint"],c["checkpoint_sha256"],architecture="OdinSegmentV2")
                for c in candidates]
    for c,p in zip(candidates,predictors):
        if p.training_support!=c["report"]["training_support"] or p.parameter_count!=c["report"]["parameter_count"]:
            raise ValueError("Metadados de checkpoint incompatíveis.")
    scores,times,changes=evaluate_pair(chosen,predictors,repeats)
    reviewed=[i for i,s in enumerate(chosen) if s.human_reviewed]
    automatic=[i for i,s in enumerate(chosen) if not s.human_reviewed]
    def subset(indices):
        ss=[chosen[i] for i in indices]
        pp=[[row[i] for i in indices] for row in scores]
        return {"images":len(ss),"coverage":coverage(ss),
                "v2":summarize(pp[0],ss),"v3":summarize(pp[1],ss),
                "comparison":compare(pp,ss)}
    all_refs=subset(range(len(chosen)))
    verified=subset(reviewed)
    proxy=subset(automatic)
    by_folder,by_group=group_summary(chosen,scores)
    support=all_refs["coverage"]
    reviewed_support=verified["coverage"]
    coverage_missing=[n for n,r in reviewed_support.items() if not (r["on"] and r["off"])]
    models={}
    for j,c in enumerate(candidates):
        key=f"v{c['version']}"
        models[key]={"checkpoint_sha256":c["checkpoint_sha256"],"report_sha256":c["report_sha256"],
                     "cpu_threads":predictors[j].threads,"latency":latency_stats(times[j]),
                     "repeat_state_changes":changes[j],
                     "expected_comparison_reviewed":evaluate_expected(verified[key]),
                     "expected_comparison_automatic":evaluate_expected(proxy[key])}
    if snapshot(photos)!=before or identity(read_samples(photos,database))!=identity(samples):
        raise ValueError("Fotos ou anotações mudaram durante a comparação.")
    for c in candidates:
        if (fingerprint(c["checkpoint"])!=c["checkpoint_sha256"]
                or fingerprint(c["report_path"])!=c["report_sha256"]):
            raise ValueError("Modelo ou relatório histórico alterado.")
    return {"schema":"odin-segment-physical-comparison-v1","experimental_only":True,
            "production_approved":False,"activated":False,"independent_test":False,
            "physical_origin_operator_declared":True,"photos":str(photos),"database":str(database),
            "threshold":THRESHOLD,"input_images":len(samples),"evaluated_images":len(chosen),
            "excluded":excluded,"groups":sorted(by_group),"repeats":repeats,
            "latency_scope":"V em memória + tensor + CNN + sigmoid + scores, sem câmera/UI",
            "models":models,"all_references":all_refs,"reviewed_references":verified,
            "automatic_references":proxy,"by_folder":by_folder,"by_plate_session":by_group,
            "segments_without_both_states":[n for n,r in support.items() if not (r["on"] and r["off"])],
            "reviewed_segments_without_both_states":coverage_missing,
            "selection_authorized":False,
            "limitations":["Hashes inéditos não comprovam novas placas/sessões; origem declarada pelo operador.",
                           "Referências automáticas são estimativas ópticas, não verdade física independente.",
                           "Revisão explícita deve ocorrer sem acesso aos scores das redes.",
                           "Pares esperado/observado conhecidos são análise auxiliar, não decisão de CHECK.",
                           "Sem avaliação temporal, detector de brilho, seleção/ativação ou treino."]}


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lot",type=Path,required=True)
    parser.add_argument("--prepare",action="store_true")
    parser.add_argument("--review",action="store_true")
    parser.add_argument("--repeats",type=int,default=3)
    args=parser.parse_args(argv)
    try:
        lot=args.lot.resolve()
        base=(ROOT/"reports"/"segment_physical").resolve()
        if lot.parent!=base or (args.prepare and args.review):
            raise ValueError("Use lote direto em reports/segment_physical e uma ação por vez.")
        photos=lot/"photos"
        database=lot/"annotations.sqlite3"
        if photos.resolve()!=photos or database.resolve()!=database:
            raise ValueError("Fotos/banco devem permanecer no lote, sem redirecionamento.")
        v2,v3=ROOT/"reports"/"segment_v2",ROOT/"reports"/"segment_v3"
        if args.prepare:
            before=snapshot(photos)
            result=generate_all(AnnotationStore(photos,database))
            if snapshot(photos)!=before:
                raise ValueError("Capturas mudaram durante geração.")
            path=write_summary(AnnotationStore(photos,database),result)
            print("Anotações:",result)
            print("Relatório:",path)
            return 1 if result["errors"] else 0
        if args.review:
            snapshot(photos)
            if not database.is_file():
                raise ValueError("Execute --prepare primeiro.")
            from PyQt6.QtWidgets import QApplication
            from .segment_annotation_dialog import SegmentAnnotationDialog
            app=QApplication([])
            dialog=SegmentAnnotationDialog(photos,db=database)
            dialog.setWindowTitle("ODIN — Referências físicas V2/V3 (sem previsões)")
            dialog.showMaximized()
            return app.exec()
        result=audit(photos,database,v2,v3,args.repeats)
        from datetime import datetime,timezone
        path=lot/f"comparison_{datetime.now(timezone.utc):%Y%m%d_%H%M%S_%f}.json"
        with path.open("x",encoding="utf-8") as handle:
            json.dump(result,handle,ensure_ascii=False,indent=2,allow_nan=False)
        print("Capturas inéditas:",result["evaluated_images"],"/",result["input_images"])
        for subset in ("all_references","reviewed_references","automatic_references"):
            print(subset)
            for model in ("v2","v3"):
                ev=result[subset][model]
                print(model,f"{ev['correct']}/{ev['known']} | INCERTOS={ev['uncertain']} | ERROS={ev['wrong']}")
        print("Relatório:",path)
        return 0
    except (OSError,ValueError,KeyError,TypeError,ImportError,RuntimeError,sqlite3.Error) as exc:
        print("ERRO:",exc)
        return 2


if __name__=="__main__":
    raise SystemExit(main())
