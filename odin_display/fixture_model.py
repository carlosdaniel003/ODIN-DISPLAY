"""Conservative visual references for physical board presence only."""
from .checks import valid_rect
from .fixture_cycle import EMPTY, PRESENT, UNKNOWN

GRID = 16
LENGTH = GRID*GRID*3
MIN_SEPARATION = 18.
STATES = ("empty","off","on")


def distance(a,b):
    return sum(abs(x-y) for x,y in zip(a,b))/LENGTH


def valid_vector(v):
    return isinstance(v,(list,tuple)) and len(v)==LENGTH and all(type(x) is int and 0<=x<=255 for x in v)


def presence_config(config):
    """Reuse valid physical presence references from version 1, without energy ROI."""
    if not isinstance(config,dict) or config.get("version") not in (1,2):
        return {"version":2,"rois":{},"samples":{}}
    rois=config.get("rois",{})
    samples=config.get("samples",{})
    if not isinstance(rois,dict) or not isinstance(samples,dict):
        return {"version":2,"rois":{},"samples":{}}
    return {"version":2,
            "rois":{"presence":list(rois["presence"])} if valid_rect(rois.get("presence")) else {},
            "samples":{s:{"presence":list(samples[s]["presence"])} for s in STATES
                       if isinstance(samples.get(s),dict) and valid_vector(samples[s].get("presence"))}}


class FixtureModel:
    def __init__(self,config):
        config=presence_config(config)
        rois=config["rois"]
        if "presence" not in rois:
            raise ValueError("Desenhe uma região física de presença fora dos segmentos.")
        samples=config["samples"]
        if any(s not in samples for s in STATES):
            raise ValueError("Capture suporte vazio, placa desligada e placa com HI aceso.")
        self.rois={"presence":tuple(rois["presence"])}
        self.samples={s:tuple(samples[s]["presence"]) for s in STATES}
        e,o,n=(self.samples[s] for s in STATES)
        self.presence_gap=min(distance(e,o),distance(e,n))
        self.presence_variation=distance(o,n)
        if self.presence_gap < MIN_SEPARATION or self.presence_variation > self.presence_gap*.45:
            raise ValueError("Presença pouco distinguível ou dependente da luz. Marque uma região física fixa fora do display.")

    def classify(self,presence):
        if not valid_vector(presence):
            return UNKNOWN,{}
        e,o,n=(self.samples[s] for s in STATES)
        a=distance(presence,e)
        b=min(distance(presence,o),distance(presence,n))
        state=UNKNOWN
        if min(a,b)<=min(25.,self.presence_gap*.35) and abs(a-b)>=self.presence_gap*.25:
            state=EMPTY if a<b else PRESENT
        return state,{"empty_distance":round(a,2),"present_distance":round(b,2)}
