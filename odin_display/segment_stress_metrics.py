"""Metrics for synthetic observed-state stress tests, not a live defect judge."""
from collections import defaultdict
import math

from .segment_annotation import NAMES
from .train_segments import THRESHOLD


def state(score):
    return 1 if score>=THRESHOLD else 0 if score<=1-THRESHOLD+1e-8 else None


def score_case(meta,scores,source_scores):
    if any(len(s)!=len(NAMES) or any(not math.isfinite(v) or not 0<=v<=1 for v in s)
           for s in (scores,source_scores)):
        raise ValueError("Scores sintéticos inválidos.")
    items=[]
    for i,name in enumerate(NAMES):
        before,truth=meta["source_states"][i],meta["observed_states"][i]
        predicted=state(scores[i])
        changed=name in meta["segments"]
        outcome=("unknown_reference" if truth is None else
                 "correct" if predicted==truth else "uncertain" if predicted is None else "wrong")
        items.append({"segment":name,"changed":changed,"source_state":before,
                      "observed":truth,"predicted":predicted,"score_on":scores[i],
                      "source_score_on":source_scores[i],"outcome":outcome})
    altered=[r for r in items if r["changed"]]
    known=[r for r in items if r["observed"] is not None]
    # A mismatch against the original pattern is a proxy only: the intended
    # pattern is supplied by the manifest, not inferred by the network.
    mismatches=[r["segment"] for r in items if r["predicted"] is not None
                and r["predicted"]!=r["source_state"]]
    return {**meta,"states":items,
            "all_known_correct":bool(known) and all(r["outcome"]=="correct" for r in known),
            "all_changed_known_correct":bool(altered) and all(r["outcome"]=="correct" for r in altered),
            "source_pattern_mismatches":mismatches,
            "all_intended_changes_localized":set(mismatches)==set(meta["segments"])
                and all(r["predicted"] is not None for r in items),
            "full_dark_prediction":all(r["predicted"]==0 for r in items)}


def counts(items):
    items=list(items)
    result={"total":len(items),"known":0,"correct":0,"wrong":0,"uncertain":0,
            "unknown_reference":0,"on":0,"off":0,"correct_on":0,"correct_off":0,
            "unknown_predicted_on":0,"unknown_predicted_off":0,"unknown_predicted_uncertain":0}
    for r in items:
        result[r["outcome"]]+=1
        if r["observed"] is None:
            suffix="on" if r["predicted"]==1 else "off" if r["predicted"]==0 else "uncertain"
            result["unknown_predicted_"+suffix]+=1
        else:
            result["known"]+=1
            key="on" if r["observed"]==1 else "off"
            result[key]+=1
            result["correct_"+key]+=int(r["outcome"]=="correct")
    result["accuracy"]=result["correct"]/result["known"] if result["known"] else None
    return result


def summarize_cases(rows):
    items=[r for row in rows for r in row["states"]]
    return {"images":len(rows),"all_known_correct_images":sum(r["all_known_correct"] for r in rows),
            "all_changed_known_correct_images":sum(r["all_changed_known_correct"] for r in rows),
            "all_intended_changes_localized_images":sum(r["all_intended_changes_localized"] for r in rows),
            "full_dark_predictions":sum(r["full_dark_prediction"] for r in rows),
            "all":counts(items),"changed":counts(r for r in items if r["changed"]),
            "preserved":counts(r for r in items if not r["changed"])}


def group_cases(rows,key):
    groups=defaultdict(list)
    for row in rows:
        groups[row[key]].append(row)
    return {k:summarize_cases(v) for k,v in sorted(groups.items())}


def segment_counts(rows):
    return {name:{"all":counts(r for row in rows for r in row["states"] if r["segment"]==name),
                  "changed":counts(r for row in rows for r in row["states"]
                                   if r["segment"]==name and r["changed"])}
            for name in NAMES}


def dim_summary(rows):
    items=[r for row in rows if row["kind"]=="dim" for r in row["states"] if r["changed"]]
    deltas=[r["source_score_on"]-r["score_on"] for r in items]
    return {"states":counts(items),"score_reduced":sum(d>0 for d in deltas),
            "mean_score_reduction":sum(deltas)/len(deltas) if deltas else None,
            "note":"Redução de score não é detector de brilho insuficiente. Referência nula não pontua."}
