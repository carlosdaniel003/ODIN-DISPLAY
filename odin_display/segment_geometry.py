"""Diagnostic-only geometry calibrated on native 660x200 display crops."""
from dataclasses import dataclass
import cv2
import numpy as np

SIZE = (200, 660)
MAX_SHIFT = 20

@dataclass(frozen=True)
class Segment:
    name: str
    x: int
    y: int
    w: int
    h: int

# Core centers in the nominal pose, measured on the real display. Each core
# excludes the ends and halo of the physical luminous segment.
CENTERS = (
    ((230,68),(253,88),(247,133),(222,154),(200,132),(207,87),(229,111)),
    ((312,73),(339,92),(331,136),(304,157),(284,135),(292,91),(310,115)),
    ((428,77),(451,98),(441,141),(414,161),(394,140),(400,96),(421,119)),
    ((508,82),(532,103),(523,145),(495,166),(475,144),(482,101),(501,125)),
)
SEGMENTS = tuple(Segment(f'{i+1}{letter}',x,y,21 if letter in 'ADG' else 7,
                         7 if letter in 'ADG' else 19)
                 for i, centers in enumerate(CENTERS)
                 for letter,(x,y) in zip('ABCDEFG',centers)) + (
    Segment('FM',41,125,23,15),Segment('PONTO',452,168,7,7))


def bounds(segment, dx=0, dy=0):
    return (segment.x-segment.w//2+dx,segment.y-segment.h//2+dy,segment.w,segment.h)


def register_segments(values, *, lit_names=None):
    """Locate nominal geometry; no classification of individual states."""
    if values.shape != SIZE or values.dtype != np.uint8:
        return None
    cores=SEGMENTS[:28] if lit_names is None else tuple(s for s in SEGMENTS[:28] if s.name in lit_names)
    if lit_names is not None and len(cores)<2:
        return None
    minimum=3 if lit_names is None else .7*len(cores)
    p=MAX_SHIFT
    bright=(values>=180).astype(np.uint8)
    integral=cv2.integral(bright,sdepth=cv2.CV_32S)
    # Evaluate all bounded translations at once. The sum of coverage of the
    # digit cores is independent of which particular segments are illuminated.
    coverage=[]
    for seg in cores:
        x,y,w,h=bounds(seg,-p,-p)
        n=2*p+1
        coverage.append((integral[y+h:y+h+n,x+w:x+w+n]-integral[y:y+n,x+w:x+w+n]
                         -integral[y+h:y+h+n,x:x+n]+integral[y:y+n,x:x+n])/(w*h))
    scores=np.sum(coverage,axis=0)
    # Prefer center for ties, without overpowering physical alignment.
    yy,xx=np.mgrid[-p:p+1,-p:p+1]
    scores-=.0005*(xx*xx+yy*yy)
    iy,ix=np.unravel_index(np.argmax(scores),scores.shape)
    dx,dy=int(ix-p),int(iy-p)
    if abs(dx)==p or abs(dy)==p or scores[iy,ix]<minimum:
        return None
    return dx,dy


def read_segments(values):
    """Historical optical annotation reader; not the live V3 state reader."""
    registered=register_segments(values)
    if registered is None:
        return None
    dx,dy=registered
    states=[]
    for seg in SEGMENTS:
        x,y,w,h=bounds(seg,dx,dy)
        patch=values[y:y+h,x:x+w]
        if patch.shape!=(h,w):
            states.append(None);continue
        lit=float((patch>=180).mean())
        states.append(1 if lit>=.7 else 0 if lit<=.15 and float(np.median(patch))<=130 else None)
    if sum(s==1 for s in states[:28])<3:
        return None
    return dx,dy,tuple(states)
