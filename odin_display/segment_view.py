"""Immutable frame-bound presentation data; no judgment or inference."""
from dataclasses import dataclass,replace

from .display_patterns import NAMES


@dataclass(frozen=True)
class SegmentView:
    token: int
    observed: tuple | None = None
    frozen: bool = False
    missing: tuple = ()
    extra: tuple = ()

    def __post_init__(self):
        if self.observed is not None and (len(self.observed)!=len(NAMES)
                or any(v not in (0,1,None) for v in self.observed)):
            raise ValueError("Visão neural exige 30 estados ternários.")

    @property
    def counts(self):
        if self.observed is None:
            return None
        return (self.observed.count(1),self.observed.count(0),self.observed.count(None))

    def with_detail(self,detail):
        """A diagnostic is accepted only for the current frozen frame."""
        if not self.frozen or detail is None or detail.observed is None:
            return self
        return replace(self,observed=tuple(detail.observed),
                       missing=tuple(r.segment for r in detail.regions if r.kind=="missing"),
                       extra=tuple(r.segment for r in detail.regions if r.kind=="extra"))

    def style_for(self,name):
        if self.observed is None:
            return "unavailable"
        state=self.observed[NAMES.index(name)]
        if state is None:
            return "uncertain"
        if state==0 and name in self.missing:
            return "missing"
        if state==1 and name in self.extra:
            return "extra"
        return "on" if state==1 else "off"
