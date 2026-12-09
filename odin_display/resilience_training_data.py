"""Review and partition synthetic candidates without leaking source/donor hashes."""
from collections import defaultdict
import random

from .audit_resilience import load_batch


def reviewed_entries(entries, review, manifest_hash):
    if (review["schema"] != "odin-synthetic-review-v1"
            or review["manifest_sha256"] != manifest_hash):
        raise ValueError("Revisão não corresponde ao manifesto.")
    decisions = review["decisions"]
    if (set(decisions) != {r["file"] for r in entries}
            or any(v not in ("ACEITAR", "REJEITAR") for v in decisions.values())):
        raise ValueError("Revise todos os candidatos; nenhuma decisão pode ficar pendente.")
    return [r for r in entries if decisions[r["file"]] == "ACEITAR"]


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
    accepted = reviewed_entries(entries,review,manifest_hash)
    hold, train, validation, cross = partition(entries,accepted,checks,seed)
    by_file = {s.path:s for s in samples}
    return {"manifest_sha256":manifest_hash, "holdout_source_hashes":sorted(hold),
            "accepted":len(accepted),"rejected":len(entries)-len(accepted),
            "train":[r["file"] for r in train],
            "validation":[r["file"] for r in validation],
            "cross_excluded":[r["file"] for r in cross]}, by_file, entries
