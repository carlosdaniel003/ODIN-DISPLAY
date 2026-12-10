"""Shared neural confirmation for all five CHECKS; no optical classification."""
from dataclasses import dataclass

from .display_patterns import NAMES,expected_for
from .segment_v3_reader import SegmentV3Reader
from .neural_sequence import NeuralSequence

@dataclass(frozen=True)
class SegmentValidation:
    status: str
    missing: tuple=()
    extra: tuple=()
    uncertain: tuple=()
    observed: tuple | None=None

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


def assess_check(check,observed):
    if len(observed)!=len(NAMES) or any(v not in (0,1,None) for v in observed):
        raise ValueError("Vetor de estados de segmentos inválido.")
    distance,expected=expected_for(check,observed)
    missing=tuple(n for n,e,v in zip(NAMES,expected,observed) if e==1 and v==0)
    extra=tuple(n for n,e,v in zip(NAMES,expected,observed) if e==0 and v==1)
    uncertain=tuple(n for n,v in zip(NAMES,observed) if v is None)
    # No NG from ambiguous states or a wholly dark pattern conflicting with HI.
    if uncertain or not any(v==1 for v in observed) or (distance and not (missing or extra)):
        return SegmentValidation("uncertain",missing,extra,uncertain,tuple(observed))
    if missing or extra:
        return SegmentValidation("mismatch",missing,extra,observed=tuple(observed))
    return SegmentValidation("match",observed=tuple(observed))


class CheckSegmentGuard:
    def __init__(self,reader=None):
        self.reader=SegmentV3Reader() if reader is None else reader

    def prepare(self):
        """Load the same validated V3 reader in its inference worker."""
        self.reader._load()

    def validate(self,check,image):
        from .neural_inference import value_plane
        return assess_check(check,self.reader.read(value_plane(image)))


class SegmentFaultEvidence:
    """Same freshness/stability policy as approval, but separate fault evidence."""
    def __init__(self):
        self.sequence=NeuralSequence(("SEGMENT_FAULT",))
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
        return self.sequence.observe(token,received,"SEGMENT_FAULT","SEGMENT_FAULT")
