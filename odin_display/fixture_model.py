"""Physical presence from the existing camera crop, excluding luminous masks."""
from .checks import valid_rect
from .fixture_cycle import EMPTY, PRESENT, UNKNOWN

GRID = 32
LENGTH = GRID*GRID*3
MIN_SEPARATION = 18.
MIN_CELLS = 16
STATES = ("empty","off","on")


def valid_vector(v):
    return isinstance(v,(list,tuple)) and len(v)==LENGTH and all(type(x) is int and 0<=x<=255 for x in v)


def mask_geometry(masks):
    """Canonical geometry only; changing expected states does not invalidate it."""
    rectangles = []
    for m in masks:
        roi = m["roi"]
        if not valid_rect(roi):
            raise ValueError("Máscara CHECK inválida para reconhecimento de presença.")
        rectangles.append(tuple(float(v) for v in roi))
    return [list(r) for r in sorted(set(rectangles))]


def presence_config(config, masks):
    """Old independent-ROI samples cannot be reinterpreted as full-crop samples."""
    excluded = mask_geometry(masks)
    fresh = {"version":3,"excluded":excluded,"samples":{}}
    if not isinstance(config,dict) or config.get("version") != 3 or config.get("excluded") != excluded:
        return fresh
    samples = config.get("samples")
    if isinstance(samples,dict):
        fresh["samples"] = {s:list(samples[s]) for s in STATES if valid_vector(samples.get(s))}
    return fresh


def cell_distance(a,b,i):
    k=i*3
    return sum(abs(a[k+j]-b[k+j]) for j in range(3))/3


def outside_segments(i,rectangles):
    # Reject cells that touch any mask, with half a cell of extra margin.
    x,y=i%GRID/GRID,i//GRID/GRID
    pad=.5/GRID
    return not any(x < a+w+pad and x+1/GRID > a-pad
                   and y < b+h+pad and y+1/GRID > b-pad
                   for a,b,w,h in rectangles)


class FixtureModel:
    def __init__(self,config,phase_samples=()):
        if not isinstance(config,dict) or config.get("version") != 3:
            raise ValueError("Capture as referências no recorte atual da câmera.")
        excluded=config.get("excluded")
        if not isinstance(excluded,list) or not excluded or not all(valid_rect(r) for r in excluded):
            raise ValueError("Configure as máscaras dos CHECKS primeiro.")
        samples=config.get("samples",{})
        if not isinstance(samples,dict) or not all(valid_vector(samples.get(s)) for s in STATES):
            raise ValueError("Capture suporte vazio, placa desligada e placa com HI aceso.")
        self.samples={s:tuple(samples[s]) for s in STATES}
        e,o,n=(self.samples[s] for s in STATES)
        # The three fixture captures remain the only classification templates.
        # Saved CHECK images can only veto cells affected by mode illumination.
        phases=tuple(phase_samples)
        if not all(valid_vector(v) for v in phases):
            raise ValueError("Referências CHECK incompatíveis com a calibração do suporte.")
        self.phase_reference_count=len(phases)
        self.cells=[]
        self.phase_excluded=0
        for i in range(GRID*GRID):
            if not outside_segments(i,excluded):
                continue
            gap=min(cell_distance(e,o,i),cell_distance(e,n,i))
            variation=cell_distance(o,n,i)
            if gap >= MIN_SEPARATION and variation <= min(12.,gap*.35):
                # Require each physical detail to remain close to BOTH seated
                # calibration images and far from empty in every saved phase.
                if any(max(cell_distance(v,o,i),cell_distance(v,n,i)) > min(12.,gap*.35)
                       or cell_distance(v,e,i) < MIN_SEPARATION
                       for v in phases):
                    self.phase_excluded+=1
                    continue
                self.cells.append(i)
        if (len(self.cells)<MIN_CELLS or len({i%GRID for i in self.cells})<2
                or len({i//GRID for i in self.cells})<2):
            raise ValueError("Recorte sem detalhes físicos estáveis suficientes. Amplie o recorte da câmera para incluir uma borda da placa/suporte e recapture as referências.")
        self.cells=tuple(self.cells)
        self.presence_gap=min(self._distance(e,o),self._distance(e,n))
        self.presence_variation=self._distance(o,n)

    def _distance(self,a,b):
        return sum(cell_distance(a,b,i) for i in self.cells)/len(self.cells)

    def classify(self,presence):
        if not valid_vector(presence):
            return UNKNOWN,{}
        e,o,n=(self.samples[s] for s in STATES)
        a=self._distance(presence,e)
        b=min(self._distance(presence,o),self._distance(presence,n))
        empty_votes=present_votes=0
        for i in self.cells:
            de=cell_distance(presence,e,i)
            dp=min(cell_distance(presence,o,i),cell_distance(presence,n,i))
            gap=min(cell_distance(e,o,i),cell_distance(e,n,i))
            if min(de,dp)<=min(25.,gap*.35) and abs(de-dp)>=gap*.25:
                empty_votes += de<dp
                present_votes += dp<de
        state=UNKNOWN
        # Both aggregate distance and broad local agreement must support
        # the same class. Ambiguity never releases an inspection lock.
        if min(a,b)<=min(25.,self.presence_gap*.35) and abs(a-b)>=self.presence_gap*.25:
            if a<b and empty_votes>=.85*len(self.cells):
                state=EMPTY
            elif b<a and present_votes>=.85*len(self.cells):
                state=PRESENT
        return state,{"empty_distance":round(a,2),"present_distance":round(b,2),
                      "stable_cells":len(self.cells),"phase_reference_count":self.phase_reference_count,
                      "phase_excluded":self.phase_excluded,"empty_votes":empty_votes,
                      "present_votes":present_votes}
