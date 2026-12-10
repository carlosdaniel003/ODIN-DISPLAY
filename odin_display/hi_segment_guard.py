"""HI-only neural confirmation, with no optical classification or disk scan."""
from dataclasses import dataclass

from .segment_geometry import SEGMENTS
from .segment_v3_reader import SegmentV3Reader
from .neural_sequence import NeuralSequence

NAMES=tuple(s.name for s in SEGMENTS)
# Actual complete HI pattern from the five existing OK HI references.
HI_LIT=frozenset(("2B","2C","2E","2F","2G","3B","3C"))
HI_EXPECTED=tuple(int(n in HI_LIT) for n in NAMES)


@dataclass(frozen=True)
class HiValidation:
    status: str
    missing: tuple=()
    extra: tuple=()
    uncertain: tuple=()

    @property
    def signature(self):
        return self.missing,self.extra

    @property
    def explanation(self):
        parts=[]
        if self.missing:
            parts.append("FALTA: "+", ".join(self.missing))
        if self.extra:
            parts.append("EXTRA: "+", ".join(self.extra))
        if self.uncertain:
            parts.append("INCERTO: "+", ".join(self.uncertain))
        return " | ".join(parts)


def assess_hi(observed):
    if len(observed)!=len(NAMES) or any(v not in (0,1,None) for v in observed):
        raise ValueError("Vetor de estados HI inválido.")
    missing=tuple(n for n,e,v in zip(NAMES,HI_EXPECTED,observed) if e==1 and v==0)
    extra=tuple(n for n,e,v in zip(NAMES,HI_EXPECTED,observed) if e==0 and v==1)
    uncertain=tuple(n for n,v in zip(NAMES,observed) if v is None)
    # No NG from ambiguous states or a wholly dark pattern conflicting with HI.
    if uncertain or not any(v==1 for v in observed):
        return HiValidation("uncertain",missing,extra,uncertain)
    if missing or extra:
        return HiValidation("mismatch",missing,extra)
    return HiValidation("match")


class HiSegmentGuard:
    def __init__(self,reader=None):
        self.reader=SegmentV3Reader() if reader is None else reader

    def validate(self,image):
        from .neural_inference import value_plane
        return assess_hi(self.reader.read(value_plane(image)))


class HiFaultEvidence:
    """Same freshness/stability policy as approval, but separate fault evidence."""
    def __init__(self):
        self.sequence=NeuralSequence(("HI_FAULT",))
        self.signature=None

    def reset(self):
        self.sequence.reset()
        self.signature=None

    def observe(self,token,received,validation):
        if validation is None or validation.status!="mismatch":
            self.reset()
            return False
        if validation.signature!=self.signature:
            self.reset()
            self.signature=validation.signature
        return self.sequence.observe(token,received,"HI_FAULT","HI_FAULT")
