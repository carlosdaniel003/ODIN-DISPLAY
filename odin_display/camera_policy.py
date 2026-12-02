"""Pure selection policy; USB transport alone is not proof of external placement."""
from dataclasses import dataclass
from enum import Enum


class Kind(Enum):
    EXTERNAL = "externa"
    USB_UNKNOWN = "USB — confirmar origem"
    UNKNOWN = "origem não identificada"
    INTERNAL = "integrada"
    VIRTUAL = "virtual"


@dataclass(frozen=True)
class Device:
    id: str
    name: str
    position: str = "unknown"


INTERNAL_NAMES = (
    "integrated", "built-in", "builtin", "internal", "integrada", "interna",
    "facetime", "truevision", "user facing", "front facing",
    "camera front", "camera rear", "infrared", "ir camera", "windows hello",
)
VIRTUAL_NAMES = (
    "virtual", "obs camera", "obs studio", "manycam", "droidcam",
    "snap camera", "ndi video", "epoccam", "continuity camera",
)
EXTERNAL_NAMES = ("external", "externa", "logitech", "lumus", "brio", "streamcam", "razer kiyo")


def classify(device: Device) -> Kind:
    name = device.name.casefold()
    identity = device.id.casefold()
    if any(word in name for word in VIRTUAL_NAMES):
        return Kind.VIRTUAL
    if device.position in {"front", "back"} or any(word in name for word in INTERNAL_NAMES):
        return Kind.INTERNAL
    if any(word in name for word in EXTERNAL_NAMES):
        return Kind.EXTERNAL
    if "usb" in name or "uvc" in name or "usb#" in identity or "usb\\" in identity or "vid_" in identity:
        return Kind.USB_UNKNOWN
    return Kind.UNKNOWN


def candidates(devices: list[Device]) -> list[Device]:
    return [d for d in devices if classify(d) not in {Kind.INTERNAL, Kind.VIRTUAL}]


def choose(devices: list[Device], preferred_id: str = "", desktop_hint: bool = False) -> Device | None:
    eligible = candidates(devices)
    if preferred_id:
        saved = next((d for d in eligible if d.id == preferred_id), None)
        if saved:
            return saved
    external = [d for d in eligible if classify(d) == Kind.EXTERNAL]
    if len(external) == 1 and len(eligible) == 1:
        return external[0]
    if len(external) == 1 and all(classify(d) == Kind.UNKNOWN for d in eligible if d != external[0]):
        return external[0]
    if len(eligible) == 1 and classify(eligible[0]) == Kind.USB_UNKNOWN:
        if desktop_hint or any(classify(d) == Kind.INTERNAL for d in devices):
            return eligible[0]
    return None
