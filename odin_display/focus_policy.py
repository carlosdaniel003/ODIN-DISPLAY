"""Focus preference and ROI coordinate policy, independent of Qt."""
import math


def normalize_focus(value):
    if isinstance(value, dict) and value.get("mode") == "manual":
        raw = value.get("raw")
        if type(raw) is int and -(2**31) <= raw < 2**31:
            return {"mode":"manual","raw":raw}
        try:
            distance = float(value["distance"])
            if math.isfinite(distance) and 0 <= distance <= 1:
                return {"mode": "manual", "distance": distance}
        except (KeyError, TypeError, ValueError, OverflowError):
            pass
    return {"mode": "auto"}


def focus_target(roi, rotation):
    x, y, w, h = roi
    u, v = x + w/2, y + h/2
    point = {90: (v, 1-u), 180: (1-u, 1-v), 270: (1-v, u)}.get(rotation % 360, (u, v))
    return tuple(max(0., min(1., n)) for n in point)


def choose_focus(preference, auto_supported, manual_supported):
    preference = normalize_focus(preference)
    if preference["mode"] == "manual" and manual_supported:
        return preference
    if auto_supported:
        return {"mode": "auto"}
    return {"mode": "driver"}


def has_feature(features, feature):
    """PyQt6 6.8 may expose QFlags as plain Enum rather than Flag."""
    bits = int(getattr(features, "value", features))
    flag = int(getattr(feature, "value", feature))
    return flag != 0 and (bits & flag) == flag
