"""Review and partition synthetic candidates without leaking source/donor hashes."""
from collections import defaultdict
import random

import numpy as np

from .audit_resilience import load_batch
from .neural_dataset import scan
from .segment_geometry import SEGMENTS, read_segments
from .synthetic_defects import Reference, core, valid_pattern


def reviewed_entries(entries, review, manifest_hash):
    if (review["schema"] != "odin-synthetic-review-v1"
            or review["manifest_sha256"] != manifest_hash):
        raise ValueError("Revisão não corresponde ao manifesto.")
    decisions = review["decisions"]
    if (set(decisions) != {r["file"] for r in entries}
            or any(v not in ("ACEITAR", "REJEITAR") for v in decisions.values())):
        raise ValueError("Revise todos os candidatos; nenhuma decisão pode ficar pendente.")
    return [r for r in entries if decisions[r["file"]] == "ACEITAR"]


def screen_candidates(samples, entries, originals, checks):
    """Re-read physical states; select experimental labels, not human approvals."""
    references = {}
    for sample in originals:
        mode = sample.folder.upper().removeprefix("01_OK_")
        if mode not in checks:
            continue
        reading = read_segments(sample.pixels)
        if reading is not None and None not in reading[2]:
            references[sample.path] = Reference(sample.path,mode,sample.digest,sample.pixels,*reading)
    by_file = {s.path:s for s in samples}
    names = [s.name for s in SEGMENTS]
    accepted, rejected = [], []
    for row in entries:
        ref = references.get(row["source"])
        values = by_file[row["file"]].pixels
        reading = read_segments(values)
        indices = [names.index(n) for n in row["segments"]]
        kind = row["kind"]
        reason = None
        if ref is None or ref.states != tuple(row["source_states"]):
            reason = "origem_incompativel"
        elif (reading is None or reading[2] != tuple(row["observed_states"])
                or max(abs(reading[0]-ref.dx),abs(reading[1]-ref.dy))>4):
            reason = "leitura_incompativel"
        elif ((kind in ("missing","extra","dim") and len(indices)!=1)
              or (kind=="multiple_missing" and len(indices)!=2)
              or (kind=="character_missing" and
                  (len(indices)<2 or any(i>=28 or i//7!=indices[0]//7 for i in indices)
                   or set(indices)!={i for i in range(indices[0]//7*7,indices[0]//7*7+7)
                                     if ref.states[i]==1}))):
            reason = "tipo_de_defeito_incompativel"
        else:
            expected = list(ref.states)
            for i in indices:
                expected[i] = 1 if kind=="extra" else 0
            if valid_pattern(tuple(expected),list(references.values())):
                reason = "padrao_valido_ou_ambiguo"
            elif kind=="extra":
                donor = references.get(row["donor"])
                if donor is None or donor.states[indices[0]]!=1:
                    reason = "doador_incompativel"
            elif kind=="dim":
                seg = SEGMENTS[indices[0]]
                before = float(np.median(core(ref.pixels,seg,ref.dx,ref.dy)))
                after = float(np.median(core(values,seg,ref.dx,ref.dy)))
                if before-after<35:
                    reason = "atenuacao_insuficiente"
        if reason is None:
            accepted.append(row)
        else:
            rejected.append({"file":row["file"],"reason":reason})
    return accepted, rejected


def partition(entries, accepted, checks, seed=42):
    """Freeze a source split before training; discard cross-partition donors."""
    groups = defaultdict(set)
    for row in entries:
        groups[row["mode"]].add(row["source_pixel_sha256"])
    if set(groups) != set(checks) or any(len(g) < 2 for g in groups.values()):
        raise ValueError("São necessárias ao menos duas origens por modo.")
    rng = random.Random(seed)
    hold = {rng.choice(sorted(groups[mode])) for mode in sorted(groups)}
    train, validation, cross = [], [], []
    for row in accepted:
        deps = {row["source_pixel_sha256"], row["donor_pixel_sha256"]} - {None}
        target = validation if deps <= hold else train if not deps & hold else cross
        target.append(row)
    if any({r["mode"] for r in split} != set(checks) for split in (train,validation)):
        raise ValueError("Revisão/divisão sem cobertura dos cinco modos; obtenha mais referências.")
    def priority(row):
        return (row["mode"] == "HI" and row["kind"] == "character_missing"
                and set(row["segments"]) == {"3B","3C"})
    if not all(any(priority(r) for r in split) for split in (train,validation)):
        raise ValueError("HI sem I precisa de exemplos revisados em treino e validação.")
    return hold, train, validation, cross


def prepare(batch, dataset, review, checks, seed=42):
    samples, entries, manifest_hash = load_batch(batch,dataset)
    if review is None:
        originals,_,_ = scan(dataset,skip_originals=True)
        accepted, rejected = screen_candidates(samples,entries,originals,checks)
        selection = "automatic_structural_screening"
    else:
        accepted = reviewed_entries(entries,review,manifest_hash)
        rejected = [{"file":r["file"],"reason":"revisao_manual"}
                    for r in entries if review["decisions"][r["file"]]=="REJEITAR"]
        selection = "manual_review"
    hold, train, validation, cross = partition(entries,accepted,checks,seed)
    by_file = {s.path:s for s in samples}
    return {"manifest_sha256":manifest_hash, "holdout_source_hashes":sorted(hold),
            "selection_method":selection, "human_reviewed":review is not None,
            "rejected_candidates":rejected,
            "accepted":len(accepted),"rejected":len(entries)-len(accepted),
            "train":[r["file"] for r in train],
            "validation":[r["file"] for r in validation],
            "cross_excluded":[r["file"] for r in cross]}, by_file, entries
