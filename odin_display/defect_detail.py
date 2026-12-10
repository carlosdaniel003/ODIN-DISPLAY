"""Physical-segment explanation after NG; independent of the neural judge."""
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from .segment_geometry import SEGMENTS, SIZE, read_segments
from .display_patterns import DIGITS,mismatch,consensus

MAX_REFERENCES = 128
MAX_FILE_BYTES = 8 * 1024 * 1024
MODES = ('HI','BT','USB','FM','AUX')

@dataclass(frozen=True)
class Region:
    kind: str
    x: int
    y: int
    width: int
    height: int
    segment: str = ''

@dataclass(frozen=True)
class Detail:
    message: str
    regions: tuple[Region, ...] = ()
    reference: str = ''
    reference_count: int = 0
    distance: float | None = None


def numeric_expected(observed, fallback):
    # A valid numeral (even a different frequency) is not a segment defect.
    # For an invalid numeral, mark only states shared by all nearest numerals.
    if not any(v==1 for v in observed):
        return fallback  # blank position: keep observed reference expectation
    distances=[mismatch(observed,digit) for digit in DIGITS]
    best=min(distances)
    return consensus([d for d,n in zip(DIGITS,distances) if n==best])


def defer_bt_variation(observed, expected):
    """Defer only the exact jointly lit BT glyphs confirmed by the operator."""
    nominal=tuple(expected[7:14])
    actual=tuple(observed[7:14])
    if nominal!=(0,0,0,1,1,1,0):
        return
    # DEF -> CDEFG (2C/2G) or BCDEFG (2B/2C/2G).
    # Not a global segment exclusion; isolated extras and other glyphs remain
    # diagnosable. Called only after unambiguous BT reference selection.
    if actual in ((0,0,1,1,1,1,1),(0,1,1,1,1,1,1)):
        for index,(obs,exp) in enumerate(zip(actual,nominal),start=7):
            if obs==1 and exp==0:
                expected[index]=None


def region_for(segment, dx, dy, kind):
    if segment.name=='FM': w,h=52,36
    elif segment.name=='PONTO': w,h=16,16
    elif segment.name[-1] in 'ADG': w,h=42,15
    else: w,h=15,34
    x=max(0,segment.x+dx-w//2); y=max(0,segment.y+dy-h//2)
    return Region(kind,x,y,min(w,SIZE[1]-x),min(h,SIZE[0]-y),segment.name)


def compare(values, references):
    """References are (relative PNG path, native V plane); never use CHECK as mode."""
    actual=read_segments(values)
    if actual is None:
        return Detail('Localização indisponível: geometria ou iluminação incompatível.')
    dx,dy,observed=actual
    readings=[]
    for name,pixels in references:
        reading=read_segments(pixels)
        if reading is not None:
            readings.append((name,reading[2]))
    return compare_states(observed,readings,dx,dy)


def whole_character_missing(observed,expected):
    """Known exact remaining pattern; all differences are fully dark glyphs."""
    if any(v is None for v in observed) or not any(observed[:28]) or observed[28:]!=expected[28:]:
        return False
    missing=False
    for start in range(0,28,7):
        a,b=observed[start:start+7],expected[start:start+7]
        if a!=b:
            if any(a) or not any(b):
                return False
            missing=True
    return missing


def compare_states(observed,references,dx,dy,*,allow_whole_character=False):
    """Shared conservative expected-pattern comparison, independent of state reader."""
    candidates=[]
    for name,expected in references:
        mode=Path(name).parts[0].removeprefix('01_OK_')
        if mode not in MODES:
            continue
        if len(expected)!=len(SEGMENTS) or any(v is None for v in expected):
            continue
        candidates.append((mismatch(observed,expected),mode,name,expected))
    count=len(candidates)
    if not count:
        return Detail('Localização indisponível: nenhuma referência OK utilizável.')
    candidates.sort(key=lambda c:(c[0],c[1],c[2]))
    best,mode,name,_=candidates[0]
    distance=best/len(SEGMENTS)
    plausible=[c for c in candidates if c[0]<=best+1]
    # Relax only for a fully missing glyph with exact surviving pattern and
    # no competing mode. All plausible references must support that explanation.
    whole=allow_whole_character and all(whole_character_missing(observed,c[3]) for c in plausible)
    if (best>4 and not whole) or sum(v is None for v in observed)>5 or any(c[1]!=mode for c in plausible):
        return Detail('Localização indisponível: padrão físico ambíguo.',reference=name,
                      reference_count=count,distance=distance)
    expected=list(consensus([c[3] for c in plausible]))
    if mode=='BT':
        defer_bt_variation(observed, expected)
    if mode=='FM':
        for start in range(0,28,7):
            expected[start:start+7]=numeric_expected(observed[start:start+7],expected[start:start+7])
    regions=tuple(region_for(seg,dx,dy,'missing' if exp else 'extra')
                  for seg,obs,exp in zip(SEGMENTS,observed,expected)
                  if obs is not None and exp is not None and obs!=exp)
    if not regions:
        return Detail('NG mantido: nenhum segmento físico localizado com segurança.',
                      reference=name,reference_count=count,distance=distance)
    return Detail('Possíveis segmentos físicos divergentes da referência OK.',regions,name,count,distance)


def reference_images(dataset):
    """Bounded existing OK reference loader, shared by both diagnostic readers."""
    dataset=Path(dataset)
    paths=[]
    for mode in MODES:
        for path in (dataset/f'01_OK_{mode}').rglob('*'):
            if path.is_file() and path.suffix.lower()=='.png' and not path.stem.upper().endswith('_ORIGINAL'):
                paths.append(path)
                if len(paths)>MAX_REFERENCES:
                    raise ValueError('limite de referências excedido.')
    references=[]
    for path in sorted(paths):
        if path.stat().st_size>MAX_FILE_BYTES:
            continue
        pixels=cv2.imdecode(np.frombuffer(path.read_bytes(),np.uint8),cv2.IMREAD_COLOR)
        if pixels is not None and pixels.shape[:2]==SIZE:
            references.append((path.relative_to(dataset).as_posix(),pixels.max(axis=2)))
    return references


def inspect_values(values,dataset):
    if values.shape!=SIZE:
        return Detail('Localização indisponível: exige recorte nativo de 660 × 200.')
    try:
        return compare(values,reference_images(dataset))
    except ValueError as exc:
        return Detail('Localização indisponível: '+str(exc))


def inspect_crop(image,dataset):
    from .neural_inference import value_plane
    if (image.height(),image.width())!=SIZE:
        return Detail('Localização indisponível: exige recorte nativo de 660 × 200.')
    return inspect_values(value_plane(image),dataset)
