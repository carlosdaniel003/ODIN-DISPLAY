"""Physical presence from full oriented camera context, outside the CHECK crop."""
from .checks import valid_rect
from .fixture_cycle import EMPTY, PRESENT, UNKNOWN

GRID = 48
LENGTH = GRID*GRID*3
MIN_SEPARATION = 18.
MIN_CELLS = 16
STATES = ("empty","off","on")


def valid_vector(v):
    return isinstance(v,(list,tuple)) and len(v)==LENGTH and all(type(x) is int and 0<=x<=255 for x in v)


def presence_config(config,roi):
    """Old crop-only captures are not evidence from the original camera frame."""
    if not valid_rect(roi):
        raise ValueError("Recorte de julgamento inválido.")
    roi=list(map(float,roi))
    fresh={"version":4,"source":"full_context","excluded":[roi],"samples":{}}
    if (not isinstance(config,dict) or config.get("version")!=4
            or config.get("source")!="full_context" or config.get("excluded")!=[roi]):
        return fresh
    samples=config.get("samples")
    if isinstance(samples,dict):
        fresh["samples"]={s:list(samples[s]) for s in STATES if valid_vector(samples.get(s))}
    return fresh


def cell_distance(a,b,i):
    k=i*3
    return (abs(a[k]-b[k])+abs(a[k+1]-b[k+1])+abs(a[k+2]-b[k+2]))/3


def outside_segments(i,rectangles):
    # Exclude the entire judgment crop, plus one grid cell to reduce glow.
    x,y=i%GRID/GRID,i//GRID/GRID
    pad=1/GRID
    return not any(x<a+w+pad and x+1/GRID>a-pad
                   and y<b+h+pad and y+1/GRID>b-pad for a,b,w,h in rectangles)


class FixtureModel:
    def __init__(self,config):
        if not isinstance(config,dict) or config.get("version")!=4 or config.get("source")!="full_context":
            raise ValueError("Capture as três referências do suporte na imagem original (uma única vez).")
        excluded=config.get("excluded")
        if not isinstance(excluded,list) or len(excluded)!=1 or not valid_rect(excluded[0]):
            raise ValueError("Recorte de julgamento inválido.")
        samples=config.get("samples",{})
        if not isinstance(samples,dict) or not all(valid_vector(samples.get(s)) for s in STATES):
            raise ValueError("Capture suporte vazio, placa desligada e placa com HI aceso. As capturas anteriores ficam salvas.")
        self.samples={s:tuple(samples[s]) for s in STATES}
        e,o,n=(self.samples[s] for s in STATES)
        cells=[]
        for i in range(GRID*GRID):
            if not outside_segments(i,excluded):
                continue
            gap=min(cell_distance(e,o,i),cell_distance(e,n,i))
            variation=cell_distance(o,n,i)
            if gap>=MIN_SEPARATION and variation<=min(12.,gap*.35):
                cells.append((i,min(25.,gap*.35),gap*.25))
        self.cells=tuple(i for i,_,_ in cells)
        if (len(self.cells)<MIN_CELLS or len({i%GRID for i in self.cells})<2
                or len({i//GRID for i in self.cells})<2):
            raise ValueError(f"Imagem original: {len(self.cells)}/{MIN_CELLS} detalhes físicos estáveis fora do display. "
                             "Referências salvas. Confira iluminação fixa e ausência de mãos durante as capturas. "
                             "Não altere o recorte dos CHECKS. Se não houver contraste físico visível, será necessário um sensor de presença.")
        self._cells=tuple(cells)
        self.presence_gap=min(self._distance(e,o),self._distance(e,n))
        self.presence_variation=self._distance(o,n)

    def _distance(self,a,b):
        return sum(cell_distance(a,b,i) for i in self.cells)/len(self.cells)

    def classify(self,presence):
        if not valid_vector(presence):
            return UNKNOWN,{}
        e,o,n=(self.samples[s] for s in STATES)
        total_e=total_o=total_n=0.
        empty_votes=present_votes=0
        for i,tolerance,margin in self._cells:
            de=cell_distance(presence,e,i)
            do=cell_distance(presence,o,i)
            dn=cell_distance(presence,n,i)
            total_e+=de
            total_o+=do
            total_n+=dn
            dp=min(do,dn)
            if min(de,dp)<=tolerance and abs(de-dp)>=margin:
                empty_votes+=de<dp
                present_votes+=dp<de
        count=len(self.cells)
        a=total_e/count
        b=min(total_o,total_n)/count
        state=UNKNOWN
        if min(a,b)<=min(25.,self.presence_gap*.35) and abs(a-b)>=self.presence_gap*.25:
            if a<b and empty_votes>=.85*count:
                state=EMPTY
            elif b<a and present_votes>=.85*count:
                state=PRESENT
        return state,{"source":"full_context","empty_distance":round(a,2),
                      "present_distance":round(b,2),"stable_cells":count,
                      "empty_votes":empty_votes,"present_votes":present_votes}
