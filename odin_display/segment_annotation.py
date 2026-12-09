"""In-memory annotation workspace, independent of the live neural judge."""
from dataclasses import dataclass, field
from pathlib import Path
from .neural_dataset import label_for
from .segment_geometry import SEGMENTS, SIZE, read_segments
from .defect_detail import region_for, inspect_values

STATES = {"unknown": (None,None), "lit": (1,1), "off": (0,0),
          "missing": (0,1), "extra": (1,0), "visible": (1,None), "dark": (0,None)}
NAMES = tuple(s.name for s in SEGMENTS)


def list_crops(root):
    root = Path(root).resolve()
    if not root.is_dir():
        return []
    return sorted(p for folder in root.iterdir()
                  if folder.is_dir() and label_for(folder.name) is not None
                  for p in folder.rglob("*") if p.is_file()
                  and p.suffix.lower()==".png" and not p.stem.upper().endswith("_ORIGINAL")
                  and p.resolve().is_relative_to(root))


@dataclass(frozen=True)
class Mark:
    state: str
    rect: tuple
    origin: str = "suggested"

    @property
    def observed(self):
        return STATES[self.state][0]

    @property
    def expected(self):
        return STATES[self.state][1]


@dataclass
class Draft:
    marks: dict
    confirmed: bool = False
    history: list = field(default_factory=list, repr=False)

    def _remember(self):
        self.history.append((self.marks.copy(),self.confirmed))
        self.confirmed=False

    def set_mark(self,name,state,rect=None):
        if name not in NAMES or state not in STATES:
            raise ValueError("Segmento ou estado inválido.")
        x,y,w,h=self.marks[name].rect if rect is None else rect
        if (any(type(v) is not int for v in (x,y,w,h))
                or min(x,y)<0 or min(w,h)<3 or x+w>SIZE[1] or y+h>SIZE[0]):
            raise ValueError("Retângulo fora do recorte nativo.")
        self._remember()
        self.marks[name]=Mark(state,(x,y,w,h),"manual")

    def none_lit(self,normal=False):
        self._remember()
        self.marks={name:Mark("off" if normal else "dark",mark.rect,"manual")
                    for name,mark in self.marks.items()}

    def undo(self):
        if self.history:
            self.marks,self.confirmed=self.history.pop()

    def confirm(self):
        self._remember()
        self.confirmed=True

    @property
    def observed_count(self):
        return sum(m.observed is not None for m in self.marks.values())


def initial_draft(values,relative,dataset):
    if values.shape!=SIZE:
        raise ValueError("Use recorte nativo de 660 × 200.")
    reading=read_segments(values)
    dx,dy,observed=reading if reading is not None else (0,0,(None,)*len(SEGMENTS))
    folder=Path(relative).parts[0].upper()
    normal=folder.startswith("01_OK_") and folder!="01_OK_OFF"
    marks={}
    for seg,state in zip(SEGMENTS,observed):
        status=("lit" if normal else "visible") if state==1 else (
            ("off" if normal else "dark") if state==0 else "unknown")
        region=region_for(seg,dx,dy,"")
        marks[seg.name]=Mark(status,(region.x,region.y,region.width,region.height))
    if folder.startswith("02_NG_") and reading is not None:
        for region in inspect_values(values,dataset).regions:
            if region.segment in marks:
                marks[region.segment]=Mark(region.kind,marks[region.segment].rect)
    return Draft(marks),reading is not None
