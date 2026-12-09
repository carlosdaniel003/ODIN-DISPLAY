"""Recover missing measurements from operator-reviewed, verified saved PNGs.

No live capture, no state inference, no threshold changes. A retained photo
can predate a mask move or state toggle, so matching dimensions alone are
insufficient permission to reuse its label.
"""
from PyQt6.QtGui import QImage

from .checks import ON, OFF, reference_gaps, valid_sample
from .reference_store import image_key
from .segment_reader import read_segments


def reference_source(plan, index):
    if index == -1:
        return ("PLACA OFF", plan.get("board_off_image"),
                {m["id"]: OFF for m in plan["masks"]}, plan.get("board_off", {}))
    if not 0 <= index < len(plan["checks"]):
        raise ValueError("Referência inexistente.")
    check = plan["checks"][index]
    return check["name"], check.get("reference_image"), check["states"], check.get("reference", {})


def recovery_image(plan, images, index, expected_size):
    name, meta, states, _ = reference_source(plan, index)
    if index not in reference_gaps(plan):
        raise ValueError(f"{name}: nenhuma amostra pendente.")
    if any(states.get(m["id"]) not in (ON, OFF) for m in plan["masks"]):
        raise ValueError(f"{name}: defina todos os estados antes de recuperar.")
    key = (meta or {}).get("sha256")
    data = images.get(key)
    if not data or image_key(data) != key:
        raise ValueError(f"{name}: foto ausente ou corrompida.")
    image = QImage.fromData(data, "PNG")
    if image.isNull() or image.size() != expected_size:
        raise ValueError(f"{name}: foto incompatível com o recorte atual.")
    return image


def recover_samples(plan, images, index, expected_size, *, confirmed=False):
    """Fill only missing/invalid samples after explicit review of this photo.

    Return recovered IDs. Failure leaves every existing sample unchanged.
    Valid samples are checked against the same PNG and sampler, not replaced.
    """
    if not confirmed:
        return ()
    image = recovery_image(plan, images, index, expected_size)
    name, _, _, existing = reference_source(plan, index)
    missing = reference_gaps(plan)[index]
    measured = read_segments(image, plan["masks"])
    if any(not valid_sample(measured.get(m["id"])) for m in plan["masks"]):
        raise ValueError(f"{name}: máscara pequena ou inválida na foto.")
    for mid, sample in existing.items():
        if mid in measured and valid_sample(sample) and tuple(sample) != tuple(measured[mid]):
            raise ValueError(f"{name}: amostra existente incompatível com a foto ({mid}). "
                             "Confira a referência antes de substituí-la.")
    updated = dict(existing)
    updated.update({mid: measured[mid] for mid in missing})
    if index == -1:
        plan["board_off"] = updated
    else:
        plan["checks"][index]["reference"] = updated
    return missing
