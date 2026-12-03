"""Shared geometry mutations, independent of Qt and inspection runtime."""
from .checks import ON, OFF, overlap, valid_rect


def find_mask(plan, mid):
    return next((m for m in plan["masks"] if m["id"] == mid), None)


def translated_rect(roi, dx, dy):
    """Move without resizing; keep the complete rectangle inside the image."""
    x,y,w,h = roi
    return [max(0.,min(1.-w,x+dx)),max(0.,min(1.-h,y+dy)),w,h]


def can_place(plan, roi, exclude=None):
    return valid_rect(roi) and not any(
        m["id"] != exclude and overlap(m["roi"],roi) for m in plan["masks"])


def add_mask(plan, roi):
    if not plan["checks"]:
        raise ValueError("Cadastre um CHECK primeiro.")
    if not can_place(plan,roi):
        raise ValueError("Máscara inválida ou sobreposta a outra.")
    n = plan["next_mask"]
    while find_mask(plan,f"MASK_{n:03d}") is not None:
        n += 1
    mid = f"MASK_{n:03d}"
    plan["next_mask"] = n+1
    plan["masks"].append({"id":mid,"roi":list(roi),"manual":{}})
    # No invented expected states. Every CHECK must explicitly label it.
    return mid


def toggle_state(plan, index, mid):
    if find_mask(plan,mid) is None or not 0 <= index < len(plan["checks"]):
        raise ValueError("CHECK ou máscara inexistente.")
    c = plan["checks"][index]
    state = OFF if c["states"].get(mid) == ON else ON
    c["states"][mid] = state
    # The original photo is retained for visualization, but its sample
    # cannot be relabeled without a new physical confirmation.
    c["reference"].pop(mid,None)
    return state


def _clear_evidence(plan, mid):
    m = find_mask(plan,mid)
    if m is not None:
        m["manual"] = {}
    plan.get("board_off",{}).pop(mid,None)
    for c in plan["checks"]:
        c["reference"].pop(mid,None)


def move_mask(plan, mid, roi):
    m = find_mask(plan,mid)
    if m is None or not can_place(plan,roi,exclude=mid):
        raise ValueError("Posição inválida ou sobreposta a outra máscara.")
    if all(abs(a-b)<1e-9 for a,b in zip(m["roi"],roi)):
        return False
    m["roi"] = list(roi)
    _clear_evidence(plan,mid)
    # Keep per-CHECK expectations: this is the same physical segment.
    # Moving to a different physical segment requires operator review.
    return True


def delete_mask(plan, mid):
    m = find_mask(plan,mid)
    if m is None:
        return False
    _clear_evidence(plan,mid)
    for c in plan["checks"]:
        c["states"].pop(mid,None)
    plan["masks"].remove(m)
    return True
