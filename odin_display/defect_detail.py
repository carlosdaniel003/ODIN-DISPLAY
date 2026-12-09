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
MAX_SHIFT = 8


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
    reference_count: int = 0
    distance: float | None = None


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


def align_reference(actual, reference):
    """Correct small translations using shared lit pixels, without resizing."""
    pad = MAX_SHIFT
    padded = cv2.copyMakeBorder(actual, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=0)
    scores = cv2.matchTemplate(padded.astype(np.float32), reference.astype(np.float32),
                               cv2.TM_CCORR)
    _, peak, _, (x,y) = cv2.minMaxLoc(scores)
    dx, dy = x-pad, y-pad
    # Avoid moving a reference based on weak or tied evidence.
    baseline = float(scores[pad,pad])
    if (max(abs(dx),abs(dy)) <= 2
            or peak-baseline < max(12., float(reference.sum())*.10)):
        return reference
    # If substantially different shifts are equally plausible, do not align.
    nearby = scores.copy()
    nearby[max(0,y-2):y+3,max(0,x-2):x+3] = -1
    if float(nearby.max()) >= peak*.98:
        return reference
    matrix = np.float32([[1,0,dx],[0,1,dy]])
    return cv2.warpAffine(reference,matrix,(reference.shape[1],reference.shape[0]),
                          flags=cv2.INTER_NEAREST,borderMode=cv2.BORDER_CONSTANT)


def differences(actual, reference):
    reference = align_reference(actual, reference)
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


def compare(values, references):
    """Select nearby patterns and keep only differences shared by plausible OKs."""
    actual = lit_pixels(values)
    if actual is None:
        return Detail("Localização indisponível: contraste insuficiente.")
    candidates = []
    count = 0
    closest = None
    for name, pixels in references:
        if pixels.shape != values.shape:
            continue
        reference = lit_pixels(pixels)
        if reference is None:
            continue
        count += 1
        distance, missing, extra = differences(actual,reference)
        closest = distance if closest is None else min(closest,distance)
        if distance <= MAX_DISTANCE:
            candidates.append((distance,name,missing,extra))
    if not candidates:
        message = ("Localização indisponível: nenhuma referência OK utilizável."
                   if not count else "Localização indisponível: sem referência OK semelhante.")
        return Detail(message,reference_count=count,distance=closest)
    candidates.sort(key=lambda x:(x[0],x[1]))
    best, name, missing, extra = candidates[0]
    common_missing, common_extra = missing.copy(), extra.copy()
    plausible = 1
    for distance, _, other_missing, other_extra in candidates[1:]:
        if distance > best + AMBIGUITY_MARGIN:
            break
        plausible += 1
        # Keep only the directional pixels on which all plausible references
        # agree. No speculative marker in areas where the expected pattern varies.
        common_missing &= other_missing
        common_extra &= other_extra
    regions = regions_of(common_missing,"missing") + regions_of(common_extra,"extra")
    if not regions:
        message = ("Localização indisponível: padrões OK ambíguos."
                   if plausible > 1 and (regions_of(missing,"missing") or regions_of(extra,"extra"))
                   else "NG mantido: nenhuma diferença localizada com segurança.")
        return Detail(message,reference=name,reference_count=count,distance=best)
    if len(regions) > 12:
        return Detail("Localização indisponível: diferenças dispersas.",
                      reference=name,reference_count=count,distance=best)
    return Detail("Possíveis segmentos divergentes em relação às referências OK.",
                  regions,name,count,best)


def inspect_values(values, dataset):
    """Shared comparison for a frozen NG and the offline diagnostic audit."""
    if values.size > MAX_PIXELS:
        return Detail("Localização indisponível: recorte muito grande.")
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

def inspect_crop(image, dataset):
    """Called once per frozen NG in an isolated, bounded diagnostic worker."""
    from .neural_inference import value_plane
    if image.width()*image.height() > MAX_PIXELS:
        return Detail("Localização indisponível: recorte muito grande.")
    return inspect_values(value_plane(image),dataset)
