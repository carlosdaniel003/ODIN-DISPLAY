"""Optional optical explanation of an already rejected crop, not a judge."""
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from .expert_registry import SPECS

MAX_REFERENCES = 128
MAX_FILE_BYTES = 8 * 1024 * 1024
MAX_PIXELS = 1_000_000
MAX_DISTANCE = .25
AMBIGUITY_MARGIN = .06


@dataclass(frozen=True)
class Region:
    kind: str
    x: int
    y: int
    width: int
    height: int


@dataclass(frozen=True)
class Detail:
    message: str
    regions: tuple[Region, ...] = ()
    reference: str = ""


def lit_pixels(values):
    """Estimate bright segments; refuse flat or globally bright images."""
    if (values.ndim != 2 or values.dtype != np.uint8
            or values.size > MAX_PIXELS or min(values.shape) < 16):
        return None
    threshold, _ = cv2.threshold(values, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    mask = values > threshold
    count = int(mask.sum())
    if count < 24 or count > values.size * .45:
        return None
    if float(np.median(values[mask])) - float(np.median(values[~mask])) < 25:
        return None
    return mask.astype(np.uint8)


def differences(actual, reference):
    kernel = np.ones((5,5), np.uint8)
    missing = reference & (1-cv2.dilate(actual,kernel))
    extra = actual & (1-cv2.dilate(reference,kernel))
    denominator = int((actual | reference).sum())
    distance = float(missing.sum()+extra.sum()) / max(1,denominator)
    return distance, missing, extra


def regions_of(mask, kind):
    n, _, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    minimum = max(12, round(mask.size * .0001))
    return tuple(Region(kind,int(x),int(y),int(w),int(h))
                 for x,y,w,h,area in stats[1:n]
                 if area >= minimum and w >= 2 and h >= 2)


def agrees(a, b):
    union = int((a | b).sum())
    if not union:
        return True
    # Tiny unstructured differences are ignored by the same region filter.
    if not regions_of(a,"test") and not regions_of(b,"test"):
        return True
    return int((a & b).sum()) / union >= .65


def compare(values, references):
    """Select a close known pattern, never equate current CHECK with actual mode."""
    actual = lit_pixels(values)
    if actual is None:
        return Detail("Localização indisponível: contraste insuficiente.")
    candidates = []
    for name, pixels in references:
        if pixels.shape != values.shape:
            continue
        reference = lit_pixels(pixels)
        if reference is None:
            continue
        distance, missing, extra = differences(actual,reference)
        if distance <= MAX_DISTANCE:
            candidates.append((distance,name,missing,extra))
    if not candidates:
        return Detail("Localização indisponível: sem referência OK semelhante.")
    candidates.sort(key=lambda x:(x[0],x[1]))
    best, name, missing, extra = candidates[0]
    for distance, _, other_missing, other_extra in candidates[1:]:
        if distance > best + AMBIGUITY_MARGIN:
            break
        if not agrees(missing,other_missing) or not agrees(extra,other_extra):
            return Detail("Localização indisponível: padrões OK ambíguos.")
    regions = regions_of(missing,"missing") + regions_of(extra,"extra")
    if not regions:
        return Detail("NG mantido: nenhuma diferença localizada com segurança.")
    if len(regions) > 12:
        return Detail("Localização indisponível: diferenças dispersas.")
    return Detail("Possíveis segmentos divergentes em relação à referência OK.",regions,name)


def inspect_crop(image, dataset):
    """Called once per frozen NG in an isolated, bounded diagnostic worker."""
    from .neural_inference import value_plane
    if image.width()*image.height() > MAX_PIXELS:
        return Detail("Localização indisponível: recorte muito grande.")
    values = value_plane(image)
    dataset = Path(dataset)
    paths = []
    for spec in SPECS.values():
        folder = dataset / spec.target_folder
        for path in folder.rglob("*"):
            if (path.is_file() and path.suffix.lower()==".png"
                    and not path.stem.upper().endswith("_ORIGINAL")):
                paths.append(path)
                if len(paths)>MAX_REFERENCES:
                    return Detail("Localização indisponível: limite de referências excedido.")
    references = []
    for path in sorted(paths):
        if path.stat().st_size > MAX_FILE_BYTES:
            continue
        raw = path.read_bytes()
        pixels = cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_COLOR)
        if pixels is not None and pixels.shape[:2] == values.shape:
            references.append((path.relative_to(dataset).as_posix(),pixels.max(axis=2)))
    return compare(values,references)
