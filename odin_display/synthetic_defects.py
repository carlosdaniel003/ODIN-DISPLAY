"""Offline synthetic defect candidates; no runtime or training integration."""
from dataclasses import dataclass
from itertools import combinations
import random

import cv2
import numpy as np

from .segment_geometry import SEGMENTS, SIZE, bounds, read_segments

DIGITS = {tuple(int(c in lit) for c in 'ABCDEFG') for lit in (
    'ABCDEF','BC','ABDEG','ABCDG','BCFG','ACDFG','ACDEFG','ABC','ABCDEFG','ABCDFG')}
BLANK = (0,)*7


@dataclass(frozen=True)
class Reference:
    path: str
    mode: str
    digest: str
    pixels: np.ndarray
    dx: int
    dy: int
    states: tuple


@dataclass(frozen=True)
class Fault:
    kind: str
    indices: tuple


def valid_pattern(states, references):
    if not any(states) or any(states == ref.states for ref in references):
        return True
    # Operator-confirmed ambiguous BT variation must never become a known NG.
    for ref in references:
        if ref.mode == 'BT' and ref.states[7:14] == (0,0,0,1,1,1,0):
            alternate = ref.states[:7]+(0,1,1,1,1,1,1)+ref.states[14:]
            if states == alternate:
                return True
    # Reject valid frequency digit patterns with the observed FM indicator/layout.
    # Leading blank or 1..9 is allowed; no claim about an exact tuned frequency.
    return (states[28:] == (1,1) and
            states[:7] in DIGITS | {BLANK} and
            all(states[i:i+7] in DIGITS for i in (7,14,21)))


def proposals(ref, seed=42):
    on = [i for i,v in enumerate(ref.states) if v == 1]
    off = [i for i,v in enumerate(ref.states) if v == 0]
    for i in on:
        yield Fault('missing',(i,))
        yield Fault('dim',(i,))
    for i in off:
        yield Fault('extra',(i,))
    for start in range(0,28,7):
        group=tuple(i for i in on if start <= i < start+7)
        if len(group)>1:
            yield Fault('character_missing',group)
    pairs=list(combinations(on,2))
    random.Random(seed).shuffle(pairs)
    for pair in pairs[:12]:
        yield Fault('multiple_missing',pair)


def core(values, seg, dx, dy):
    x,y,w,h=bounds(seg,dx,dy)
    return values[y:y+h,x:x+w]


def mask_for(ref, indices):
    """Feather the full luminous area, preserving every unmodified core."""
    mask=np.zeros(SIZE,np.uint8)
    for i in indices:
        seg=SEGMENTS[i]
        if seg.name=='FM': axes,angle=(32,23),0
        elif seg.name=='PONTO': axes,angle=(12,12),0
        elif seg.name[-1] in 'ADG': axes,angle=(26,14),3
        else: axes,angle=(14,24),10
        cv2.ellipse(mask,(seg.x+ref.dx,seg.y+ref.dy),axes,angle,0,360,255,-1)
        x,y,w,h=bounds(seg,ref.dx,ref.dy)
        mask[y:y+h,x:x+w]=255
    alpha=cv2.GaussianBlur(mask.astype(np.float32)/255,(9,9),2)
    for i,seg in enumerate(SEGMENTS):
        x,y,w,h=bounds(seg,ref.dx,ref.dy)
        if i in indices:
            alpha[y:y+h,x:x+w]=1
        else:
            alpha[max(0,y-2):y+h+2,max(0,x-2):x+w+2]=0
    return alpha


def render(ref, fault, references):
    """Return (V plane, observed states, donor path) or a rejection reason."""
    expected=list(ref.states)
    for i in fault.indices:
        expected[i]=1 if fault.kind=='extra' else 0
    if fault.kind!='dim' and valid_pattern(tuple(expected),references):
        return None,'valid_or_ambiguous_pattern'
    alpha=mask_for(ref,fault.indices)
    source=ref.pixels
    donor=None
    if fault.kind=='extra':
        index=fault.indices[0]
        donors=[r for r in references if r.states[index]==1 and r.path!=ref.path]
        if not donors:
            return None,'no_lit_donor'
        # Pick the nearest pose donor at the same physical position.
        donor=min(donors,key=lambda r:(abs(r.dx-ref.dx)+abs(r.dy-ref.dy),r.path))
        target=cv2.warpAffine(donor.pixels,np.float32([[1,0,ref.dx-donor.dx],[0,1,ref.dy-donor.dy]]),
                              (SIZE[1],SIZE[0]),flags=cv2.INTER_LINEAR,borderMode=cv2.BORDER_REPLICATE)
    else:
        target=cv2.inpaint(source,(alpha>.1).astype(np.uint8),3,cv2.INPAINT_TELEA)
        if fault.kind=='dim':
            alpha*=.55
    result=np.clip(np.rint(source*(1-alpha)+target*alpha),0,255).astype(np.uint8)
    reading=read_segments(result)
    if reading is None:
        return None,'unreadable_geometry'
    dx,dy,states=reading
    if max(abs(dx-ref.dx),abs(dy-ref.dy))>4:
        return None,'registration_changed'
    changed=set(fault.indices)
    if any(states[i]!=v for i,v in enumerate(ref.states) if i not in changed):
        return None,'other_segment_changed'
    if fault.kind=='dim':
        i=fault.indices[0]; seg=SEGMENTS[i]
        before=float(np.median(core(source,seg,ref.dx,ref.dy)))
        after=float(np.median(core(result,seg,ref.dx,ref.dy)))
        if before-after<35 or states[i]==1:
            return None,'insufficient_dimming'
        # Treat dimming as a candidate even when the state is indeterminate;
        # reject if interpreted as another valid pattern with the core off.
        if valid_pattern(tuple(expected),references):
            return None,'valid_or_ambiguous_pattern'
    elif states!=tuple(expected):
        return None,'target_state_not_reached'
    if all(v is not None for v in states) and valid_pattern(states,references):
        return None,'valid_or_ambiguous_pattern'
    return (result,states,donor),'accepted'
