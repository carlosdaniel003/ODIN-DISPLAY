"""NG-only evidence for blinking phases; never changes the OK classifier."""
import math
from .checks import ON, OFF, UNKNOWN, valid_sample


def near_dark(sample, limits):
    """Small, explicitly bounded reflection tolerance for a missing ON only.

    Both quantiles must support darkness relative to the same-mask calibration.
    The 8-level / 4%-gap allowance is not an ON/OFF threshold for approval.
    """
    if limits is None or not valid_sample(sample):
        return False
    low, high = limits
    gap = (high-low)/.40
    off_reference = low-.30*gap
    q10,q90 = sample
    return (low < q90 <= low+min(8.,.04*gap)
            and q10 <= off_reference+.10*gap)


def assess_blink(ids, targets, index, observed, calibrated, readings, limits):
    target = targets[index]
    pattern = tuple(observed[mid] for mid in ids)
    known_failures = []
    tolerant = []
    unknown = [mid for mid,v in zip(ids,pattern) if v == UNKNOWN]
    for i,(mid,value,expected) in enumerate(zip(ids,pattern,target)):
        if value in (ON,OFF) and value != expected:
            known_failures.append((i,mid,expected,value))
        elif value == UNKNOWN and expected == ON and mid in calibrated and near_dark(readings.get(mid),limits[mid]):
            known_failures.append((i,mid,ON,OFF))
            tolerant.append(mid)
    info = {"unknown_ids":unknown,"near_dark_ids":tolerant,
            "failed_ids":[m for _,m,_,_ in known_failures]}
    def result(reason, **kwargs):
        return {"reason":reason,**info,**kwargs}
    if not any(v == ON for v in pattern):
        return result("unknown" if unknown else "off")
    if pattern == target:
        return result("correct")
    if any(pattern == t for i,t in enumerate(targets) if i != index):
        return result("other_pattern")
    if len(known_failures) != 1:
        return result("multiple" if len(known_failures)>1 else "unknown" if unknown else "multiple")
    bad,mid,expected,actual = known_failures[0]
    if mid not in calibrated:
        return result("uncalibrated_defect")
    previous = targets[index-1] if index else (OFF,)*len(ids)
    trusted = [i for i,m in enumerate(ids) if i != bad and m in calibrated
               and pattern[i] in (ON,OFF)]
    lit = [i for i in trusted if pattern[i] == target[i] == ON]
    remaining = sum(v == ON for i,v in enumerate(target) if i != bad)
    witnesses = [ids[i] for i in lit if previous[i] == OFF]
    info.update(new_on_witnesses=witnesses,lit_conforming=len(lit),
                lit_required=max(2,math.ceil(2*remaining/3)))
    alternatives = [t for i,t in enumerate(targets) if i != index]+[(OFF,)*len(ids)]
    distance = min(sum(pattern[i] != other[i] for i in trusted) for other in alternatives)
    info["other_min_distance"] = distance
    if distance<2:
        return result("ambiguous")
    if len(witnesses)<2 or len(lit)<info["lit_required"]:
        return result("weak_transition",failure=(mid,expected,actual))
    return result("candidate",failure=(mid,expected,actual))


def witness_dark(observed, witnesses):
    """Verify the SAME lit witnesses extinguished, with no observed ON elsewhere.

    Unknown unrelated masks do not provide dark evidence; they also do not
    erase a verified blink of the phase-identifying segments.
    """
    return (len(witnesses)>=2 and all(observed.get(mid)==OFF for mid in witnesses)
            and ON not in observed.values())
