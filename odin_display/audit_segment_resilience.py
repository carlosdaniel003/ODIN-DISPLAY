"""Stage 5: test the frozen ODIN SEGMENT V1 against screened synthetic candidates."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from time import perf_counter

from .audit_resilience import load_batch
from .audit_segments import check_baseline, identity, SCORE_TOLERANCE
from .neural_dataset import scan
from .neural_evaluation import latency_stats
from .resilience_training_data import screen_candidates
from .segment_annotation_store import ROOT, DEFAULT_DB
from .segment_inference import SegmentPredictor
from .segment_training_data import read_samples
from .segment_stress_metrics import score_case, summarize_cases, group_cases, segment_counts, dim_summary
from .train_segments import THRESHOLD, summarize

MODES=("HI","BT","USB","FM","AUX")


def priority(row):
    return (row["mode"]=="HI" and row["kind"]=="character_missing"
            and set(row["segments"])=={"3B","3C"})


def verify_previous(audit,training_bytes,training,baseline,unsupported):
    if (audit["schema"]!="odin-segment-audit-v1"
            or audit["evaluation_type"]!="training_regression"
            or audit["experimental_only"] is not True
            or audit["activated"] is not False or audit["production_approved"] is not False
            or audit["independent_test"] is not False
            or audit["checkpoint_sha256"]!=training["checkpoint_sha256"]
            or audit["training_report_sha256"]!=sha256(training_bytes).hexdigest()
            or audit["threshold"]!=THRESHOLD
            or audit["segments_without_both_states"]!=unsupported
            or audit["reproduced_known_states"] is not True
            or audit["all_known_correct"] is not True
            or audit["scores_within_tolerance"] is not True
            or audit["repeat_state_changes"]!=0
            or audit["known_prediction_changes"]!=0
            or audit["reference_known"]!=baseline["known"]
            or audit["reference_correct"]!=baseline["correct"]
            or baseline["known"]<=0 or baseline["known"]!=baseline["correct"]):
        raise ValueError("Auditoria anterior incompatível ou regressão não aprovada.")
    for key in ("dataset","database","checkpoint"):
        if Path(audit[key]).resolve()!=Path(training[key]).resolve():
            raise ValueError("Caminhos da auditoria anterior incompatíveis.")
    ev=audit["observed_evaluation"]
    if ev["known"]!=baseline["known"] or ev["correct"]!=baseline["correct"]:
        raise ValueError("Contagens da auditoria anterior incompatíveis.")


def evaluate_candidates(samples,entries,predictor,source_scores):
    by_path={s.path:s for s in samples}
    rows=[]
    for entry in entries:
        sample=by_path[entry["file"]]
        start=perf_counter()
        scores=predictor.predict(sample.pixels)
        elapsed=(perf_counter()-start)*1000
        row=score_case(entry,scores,source_scores[entry["source"]])
        row["elapsed_ms"]=elapsed
        rows.append(row)
    return rows


def audit(batch,dataset,database,model_dir,previous_audit):
    batch,dataset,database,model_dir,previous_audit=(
        Path(p).resolve() for p in (batch,dataset,database,model_dir,previous_audit))
    training_path=model_dir/"report.json"
    checkpoint=model_dir/"segment_model.pt"
    training_bytes=training_path.read_bytes()
    previous_bytes=previous_audit.read_bytes()
    training=json.loads(training_bytes)
    previous=json.loads(previous_bytes)
    real=read_samples(dataset,database)
    baseline,support,unsupported=check_baseline(training,real,dataset,database,checkpoint)
    verify_previous(previous,training_bytes,training,baseline,unsupported)

    samples,entries,manifest_hash=load_batch(batch,dataset)
    originals,_,_=scan(dataset,skip_originals=True)
    accepted,rejected=screen_candidates(samples,entries,originals,MODES)
    if not accepted:
        raise ValueError("Nenhum candidato passou pela triagem estrutural.")
    # All originals used by the manifest must also belong to the frozen training snapshot.
    real_by_path={r.file:r for r in real}
    for entry in accepted:
        for key,hash_key in (("source","source_pixel_sha256"),("donor","donor_pixel_sha256")):
            name=entry[key]
            if name is None:
                continue
            if name not in real_by_path or real_by_path[name].pixel_sha256!=entry[hash_key]:
                raise ValueError("Origem/doador fora do snapshot de treinamento: "+name)
        origin=real_by_path[entry["source"]]
        if tuple(entry["source_states"])!=origin.observed:
            raise ValueError("Origem diverge das anotações observadas: "+origin.file)

    predictor=SegmentPredictor(checkpoint,training["checkpoint_sha256"])
    if predictor.training_support!=support or predictor.parameter_count!=training["parameter_count"]:
        raise ValueError("Metadados do checkpoint incompatíveis.")
    for i in range(5):
        predictor.predict(real[i%len(real)].pixels)
    real_scores=[predictor.predict(r.pixels) for r in real]
    regression=summarize(real_scores,real)
    max_delta=max(abs(a-b) for old,new in zip(baseline["images"],regression["images"])
                  for a,b in zip(old["scores_on"],new["scores_on"]))
    if (regression["correct"]!=baseline["correct"] or regression["known"]!=baseline["known"]
            or max_delta>SCORE_TOLERANCE):
        raise ValueError("Checkpoint não reproduziu regressão antes do lote sintético.")
    source_scores={r.file:s for r,s in zip(real,real_scores)}
    rows=evaluate_candidates(samples,accepted,predictor,source_scores)
    summary=summarize_cases(rows)
    per_segment=segment_counts(rows)
    priority_rows=[r for r in rows if priority(r)]
    required_priority=sum(priority(r) for r in entries)
    synthetic_missing_support=[name for name,r in per_segment.items()
                               if not (r["all"]["on"] and r["all"]["off"])]
    combined_missing_support=[name for name,r in per_segment.items()
        if not (support[name]["on"]+r["all"]["on"] and support[name]["off"]+r["all"]["off"])]
    changed_coverage_missing=[name for name,r in per_segment.items() if not r["changed"]["total"]]
    known_goal=(not rejected and summary["all"]["known"]>0
                and summary["all"]["correct"]==summary["all"]["known"]
                and len(priority_rows)==required_priority and required_priority>0
                and all(r["all_known_correct"] for r in priority_rows))
    goal=(known_goal and not combined_missing_support and not changed_coverage_missing
          and not summary["changed"]["unknown_reference"])
    # Re-read the entire batch and all current real inputs before reporting.
    _,_,last_hash=load_batch(batch,dataset)
    if (last_hash!=manifest_hash or identity(read_samples(dataset,database))!=identity(real)
            or sha256(checkpoint.read_bytes()).hexdigest()!=predictor.sha256
            or training_path.read_bytes()!=training_bytes or previous_audit.read_bytes()!=previous_bytes):
        raise ValueError("Lote, dados, relatórios ou checkpoint mudaram durante a auditoria.")
    return {"schema":"odin-segment-resilience-v1","experimental_only":True,
            "synthetic_only":True,"independent_test":False,"human_reviewed":False,
            "training_authorized":False,"production_approved":False,"activated":False,
            "dataset":str(dataset),"batch":str(batch),"checkpoint":str(checkpoint),
            "checkpoint_sha256":predictor.sha256,"manifest_sha256":manifest_hash,
            "training_report_sha256":sha256(training_bytes).hexdigest(),
            "previous_audit_sha256":sha256(previous_bytes).hexdigest(),
            "threshold":THRESHOLD,"cpu_threads":predictor.threads,
            "planned_images":len(entries),"evaluated_images":len(rows),
            "planned_states":len(entries)*30,"evaluated_states":len(rows)*30,
            "selection_method":"automatic_structural_screening","rejected_candidates":rejected,
            "regression":{"known":regression["known"],"correct":regression["correct"],
                          "max_score_delta":max_delta},
            "known_state_goal_met":known_goal,"goal_met":goal,
            "training_segments_without_both_states":unsupported,
            "synthetic_segments_without_both_states":synthetic_missing_support,
            "combined_segments_without_both_states":combined_missing_support,
            "segments_without_synthetic_changes":changed_coverage_missing,
            "summary":summary,"by_mode":group_cases(rows,"mode"),
            "by_kind":group_cases(rows,"kind"),"by_source":group_cases(rows,"source"),
            "by_segment":per_segment,"dim":dim_summary(rows),
            "priority_hi":{"planned":required_priority,"summary":summarize_cases(priority_rows),
                           "images":[r["file"] for r in priority_rows]},
            "latency":latency_stats([r["elapsed_ms"] for r in rows]),
            "latency_scope":"V em memória + tensor + CPU CNN + sigmoid + scores",
            "images":rows,
            "limitations":["Estados sintéticos derivados da geometria e de origens/doadores do treino; não teste independente.",
                           "INCERTO com referência conhecida não é acerto; referência nula não pontua.",
                           "Localização de alterações usa padrão original fornecido pelo manifesto; não julgamento autônomo.",
                           "Redução de brilho não é estado binário calibrado; score reduzido não prova detecção de atenuação.",
                           "Cobertura sintética não substitui exemplos físicos, inclusive 1A/1B.",
                           "Sem validação temporal, treinamento, ativação ou mudança na inspeção."]}


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch",type=Path,required=True)
    parser.add_argument("--audit",type=Path,required=True)
    parser.add_argument("--model-dir",type=Path,default=ROOT/"reports"/"segment_v1")
    parser.add_argument("--report",type=Path,required=True)
    args=parser.parse_args(argv)
    try:
        output=args.report.resolve()
        if (args.report.exists() or args.report.is_symlink() or output.suffix.lower()!=".json"
                or not output.is_relative_to((ROOT/"reports"/"segment_resilience").resolve())
                or any(output.is_relative_to(p.resolve()) for p in
                       (args.batch,args.model_dir,ROOT/"dataset",DEFAULT_DB.parent))):
            raise ValueError("Informe relatório JSON novo em reports/segment_resilience.")
        result=audit(args.batch,ROOT/"dataset",DEFAULT_DB,args.model_dir,args.audit)
        output.parent.mkdir(parents=True,exist_ok=True)
        with output.open("x",encoding="utf-8") as handle:
            json.dump(result,handle,ensure_ascii=False,indent=2,allow_nan=False)
        print(f"Candidatos: {result['evaluated_images']}/{result['planned_images']}")
        for key in ("all","changed","preserved"):
            r=result["summary"][key]
            print(f"{key}: {r['correct']}/{r['known']} | ERROS={r['wrong']} | "
                  f"INCERTOS={r['uncertain']} | SEM_REFERENCIA={r['unknown_reference']}")
        hi=result["priority_hi"]
        print("HI sem I:",hi["summary"]["all_changed_known_correct_images"],"/",hi["planned"])
        print("Sem ambos estados (real + sintético):",result["combined_segments_without_both_states"])
        print("Latência CPU:",result["latency"])
        print("Relatório:",output)
        return 0 if result["goal_met"] else 1
    except (OSError,ValueError,KeyError,TypeError,RuntimeError,ImportError,sqlite3.Error) as exc:
        print("ERRO:",exc)
        return 2


if __name__=="__main__":
    raise SystemExit(main())
