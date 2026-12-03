"""Read-only view of one evaluated frame and the authoritative CHECK results."""
from dataclasses import dataclass
from .checks import ON, OFF, UNKNOWN
from .blink_policy import is_blinking

COLORS = {"on":"#22c55e","off":"#ef4444","pending":"#fb923c","ng":"#ff1744"}
WORDS = {ON:"ACESO",OFF:"APAGADO",UNKNOWN:"INCERTO"}


@dataclass(frozen=True)
class MaskReading:
    id: str
    roi: tuple
    observed: str
    expected: str
    failed: bool = False

    @property
    def color(self):
        if self.failed:
            return COLORS['ng']
        return COLORS[self.observed] if self.observed in (ON,OFF) and self.observed == self.expected else COLORS["pending"]

    @property
    def label(self):
        name = ("NG " if self.failed else "") + self.id.removeprefix("MASK_")
        if self.observed == UNKNOWN:
            return name + " ?"
        if self.observed != self.expected:
            return name + (" FALTA ACENDER" if self.expected == ON else " FALTA APAGAR")
        return name


@dataclass(frozen=True)
class InspectionView:
    headline: str
    tone: str
    caption: str
    masks: tuple = ()


def build_view(sequence, sampled_phase=None):
    if sequence is None:
        return None
    s = sequence
    checks = s.plan["checks"]
    approved = [c["name"] for c,r in zip(checks,s.results) if r == "OK"]
    last = f"CHECK {approved[-1]} APROVADO" if approved else ""
    if s.status == "OK":
        headline = f"{last} | PLACA OK — {len(checks)}/{len(checks)} CHECKS aprovados"
        tone = "ok"
    elif s.status == "NG":
        headline = f"CHECK {checks[s.index]['name']} REPROVADO | PLACA NG"
        tone = "ng"
    elif s.status == "CANCELADO":
        return InspectionView("INSPEÇÃO CANCELADA","neutral","Câmera ao vivo — sem julgamento")
    elif s.status == "ARMAR_OFF":
        headline,tone = "AGUARDANDO PLACA OFF","neutral"
    else:
        current = f"CHECK {s.current['name']} — ANALISANDO"
        headline = last+" | "+current if last else current
        tone = "ok" if last else "active"
    if sampled_phase is None:
        return InspectionView(headline,tone,"Câmera ao vivo — sem leitura atual")
    dark_interval = sampled_phase >= 0 and is_blinking(checks[sampled_phase]) and s.blink_dark
    expected = ({mid:OFF for mid in s.ids} if sampled_phase == -1 or dark_interval
                else checks[sampled_phase]["states"])
    failed = {mid:actual for mid,_,actual in s.failed} if s.status == "NG" else {}
    masks = tuple(MaskReading(m["id"],tuple(m["roi"]),
                failed.get(m["id"],s.observed.get(m["id"],UNKNOWN)),expected[m["id"]],m["id"] in failed) for m in s.plan["masks"])
    name = "PLACA OFF" if sampled_phase == -1 else "CHECK "+checks[sampled_phase]["name"]
    correct = sum(m.observed == m.expected for m in masks)
    uncertain = sum(m.observed == UNKNOWN for m in masks)
    missing_on = sum(m.observed == OFF and m.expected == ON for m in masks)
    extra_on = sum(m.observed == ON and m.expected == OFF for m in masks)
    caption = (f"Display digital | Leitura: {name} | {correct}/{len(masks)} conformes | "
               f"{uncertain} incertos | {missing_on} faltam acender | {extra_on} faltam apagar")
    if dark_interval:
        caption += " | INTERVALO APAGADO NORMAL (testemunhas OFF)"
    if s.auto_diagnostic.get("blinking"):
        caption += f" | Pulsos NG: {s.auto_diagnostic['pulses']}/2"
    if failed:
        caption += " | NG: " + "; ".join(m.label for m in masks if m.failed)
    if s.terminal:
        caption = "ÚLTIMO FRAME JULGADO (congelado) | "+caption
    return InspectionView(headline,tone,caption,masks)
