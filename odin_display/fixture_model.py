"""Conservative visual references for presence and a separate power indicator."""
from .checks import valid_rect, overlap
from .fixture_cycle import EMPTY, PRESENT, UNKNOWN, OFF, ON

GRID = 16
LENGTH = GRID*GRID*3
MIN_SEPARATION = 18.
STATES = ("empty","off","on")


def distance(a,b):
    return sum(abs(x-y) for x,y in zip(a,b))/LENGTH


def valid_vector(v):
    return isinstance(v,(list,tuple)) and len(v)==LENGTH and all(type(x) is int and 0<=x<=255 for x in v)


class FixtureModel:
    def __init__(self,config):
        if not isinstance(config,dict) or config.get("version") != 1:
            raise ValueError("Calibração do suporte inválida.")
        rois=config.get("rois",{})
        if not isinstance(rois,dict) or not all(valid_rect(rois.get(k)) for k in ("presence","power")) or overlap(rois["presence"],rois["power"]):
            raise ValueError("Defina duas regiões independentes e sem sobreposição.")
        samples=config.get("samples",{})
        if not isinstance(samples,dict):
            raise ValueError("Referências do suporte inválidas.")
        for state in STATES:
            sample = samples.get(state,{})
            if not isinstance(sample,dict) or not all(valid_vector(sample.get(k)) for k in ("presence","power")):
                raise ValueError("Capture suporte vazio, placa desligada e placa energizada.")
        self.rois={k:tuple(rois[k]) for k in ("presence","power")}
        self.samples={s:{k:tuple(samples[s][k]) for k in self.rois} for s in STATES}
        e,o,n=(self.samples[s] for s in STATES)
        self.presence_gap=min(distance(e["presence"],o["presence"]),distance(e["presence"],n["presence"]))
        self.power_gap=distance(o["power"],n["power"])
        # Presence region should remain similar with power off and on.
        self.presence_variation=distance(o["presence"],n["presence"])
        if self.presence_gap < MIN_SEPARATION or self.presence_variation > self.presence_gap*.45:
            raise ValueError("Presença pouco distinguível ou dependente da iluminação. Escolha uma região fixa da placa fora do display.")
        if self.power_gap < MIN_SEPARATION:
            raise ValueError("Indicador de energia pouco distinguível. Use uma região de LED/sinal contínuo, não segmentos piscantes.")

    @staticmethod
    def choose(a,b,gap,first,second):
        if min(a,b)>min(25.,gap*.35) or abs(a-b)<gap*.25:
            return UNKNOWN
        return first if a<b else second

    def classify(self,presence,power):
        if not valid_vector(presence) or not valid_vector(power):
            return UNKNOWN,UNKNOWN,{}
        e,o,n=(self.samples[s] for s in STATES)
        a=distance(presence,e["presence"])
        b=min(distance(presence,o["presence"]),distance(presence,n["presence"]))
        present=self.choose(a,b,self.presence_gap,EMPTY,PRESENT)
        off=distance(power,o["power"])
        on=distance(power,n["power"])
        energized=self.choose(off,on,self.power_gap,OFF,ON) if present==PRESENT else UNKNOWN
        return present,energized,{"empty_distance":round(a,2),"present_distance":round(b,2),
                                 "power_off_distance":round(off,2),"power_on_distance":round(on,2)}
