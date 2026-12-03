"""Restricted visual inference, not independent phase synchronization."""
from .checks import ON, OFF

MIN_STABLE_SECONDS = 1.2
MIN_FRAMES = 5
REASONS = {
    "disabled":"NG automático desativado.",
    "waiting":"Aguardando padrão estável.",
    "unknown":"Há segmentos incertos.",
    "off":"Placa apagada; aguardando fase.",
    "other_pattern":"Padrão de outro CHECK; aguardando fase atual.",
    "multiple":"Divergências múltiplas; confirme a fase se necessário.",
    "uncalibrated_defect":"Divergência híbrida; confirme a fase.",
    "weak_transition":"Sem evidência suficiente dos segmentos acesos da fase atual.",
    "ambiguous":"Padrão próximo de outro CHECK; confirme a fase se necessário.",
    "candidate":"Possível NG de um segmento; verificando persistência.",
}


def assess_candidate(ids, targets, index, pattern, calibrated):
    current = targets[index]
    if len(pattern) != len(ids) or any(v not in (ON,OFF) for v in pattern):
        return {"reason":"unknown"}
    if ON not in pattern:
        return {"reason":"off"}
    if any(pattern == t for i,t in enumerate(targets) if i != index):
        return {"reason":"other_pattern"}
    failed = [i for i,(a,e) in enumerate(zip(pattern,current)) if a != e]
    if len(failed) != 1:
        return {"reason":"multiple"}
    bad = failed[0]
    if ids[bad] not in calibrated:
        return {"reason":"uncalibrated_defect","failed_ids":[ids[bad]]}
    previous = targets[index-1] if index else (OFF,)*len(ids)
    witnesses = [ids[i] for i,v in enumerate(pattern) if i != bad
                 and ids[i] in calibrated and v == current[i] == ON and previous[i] == OFF]
    info = {"failed_ids":[ids[bad]],"new_on_witnesses":witnesses}
    if len(witnesses) < 2:
        return {"reason":"weak_transition",**info}
    # Identify phase independently of the defective bit and hybrid-only masks.
    trusted = [i for i,mid in enumerate(ids) if i != bad and mid in calibrated]
    alternatives = [t for i,t in enumerate(targets) if i != index] + [(OFF,)*len(ids)]
    distance = min(sum(pattern[i] != other[i] for i in trusted) for other in alternatives)
    return {"reason":"candidate" if distance >= 2 else "ambiguous",
            "other_min_distance":distance,**info}
