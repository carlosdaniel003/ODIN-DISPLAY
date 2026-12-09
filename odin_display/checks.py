"""Pure CHECK configuration, conservative per-segment calibration and sequence."""
import math
from copy import deepcopy
from collections import deque
from dataclasses import dataclass
from .blink_policy import BlinkEvidence, is_blinking, MIN_PULSE

ON = "on"
OFF = "off"
UNKNOWN = "unknown"
MIN_GAP = 35.0


def new_plan():
    return {"version": 1, "masks": [], "checks": [], "next_mask": 1}


def valid_rect(roi):
    try:
        x, y, w, h = map(float, roi)
        return (all(math.isfinite(v) for v in (x,y,w,h)) and
                x >= 0 and y >= 0 and w > 0 and h > 0 and
                x+w <= 1.000001 and y+h <= 1.000001)
    except (TypeError, ValueError, OverflowError):
        return False


def valid_sample(sample):
    try:
        lo, hi = map(float, sample)
        return 0 <= lo <= hi <= 255
    except (TypeError, ValueError, OverflowError):
        return False


def reference_gaps(plan):
    """Saved photos with absent/invalid per-mask measurements.

    Numeric-only legacy calibration retains its existing validation.
    A photo-backed phase must not silently omit a mask, even if another
    phase supplies enough samples to calculate global bounds.
    """
    gaps = {}
    ids = [m["id"] for m in plan["masks"]]
    sources = [(-1, plan.get("board_off_image"), plan.get("board_off", {}))]
    sources += [(i, c.get("reference_image"), c.get("reference", {}))
                for i, c in enumerate(plan["checks"])]
    for index, meta, samples in sources:
        if meta:
            missing = tuple(mid for mid in ids if not valid_sample(samples.get(mid)))
            if missing:
                gaps[index] = missing
    return gaps


def calibration_details(plan, mask):
    """Same evidence for validation, display and debug; never relax limits."""
    mid = mask["id"]
    values = {ON: [], OFF: []}

    def add(state, sample, source):
        if state in values and valid_sample(sample):
            values[state].append({"source": source, "q10": float(sample[0]), "q90": float(sample[1])})

    for state, sample in mask.get("manual", {}).items():
        add(state, sample, "calibração individual")
    add(OFF, plan.get("board_off", {}).get(mid), "placa OFF")
    for check in plan["checks"]:
        add(check.get("states", {}).get(mid), check.get("reference", {}).get(mid), check.get("name", "CHECK"))

    off = max((s["q90"] for s in values[OFF]), default=None)
    on = min((s["q10"] for s in values[ON]), default=None)
    gap = None if on is None or off is None else on - off
    missing = [state for state in (ON, OFF) if not values[state]]
    if missing:
        label = "Falta " + " e ".join("ACESO" if s == ON else "APAGADO" for s in missing)
        code = "missing_reference"
    elif gap < MIN_GAP:
        label = f"Separação insuficiente: {gap:g}/{MIN_GAP:g}"
        code = "insufficient_gap"
    else:
        label, code = "ON/OFF OK", "ready"
    limits = [off + .30 * gap, off + .70 * gap] if code == "ready" else None
    return {"mask_id": mid, "status": code, "label": label, "missing": missing,
            "off_max_q90": off, "on_min_q10": on, "gap": gap, "minimum_gap": MIN_GAP,
            "limits": limits, "samples": values}


def bounds(plan, mask):
    limits = calibration_details(plan, mask)["limits"]
    return tuple(limits) if limits is not None else None


def classify(sample, limits):
    if limits is None or not valid_sample(sample):
        return UNKNOWN
    lo, hi = sample
    off_max, on_min = limits
    if lo >= on_min:
        return ON
    if hi <= off_max:
        return OFF
    return UNKNOWN


def overlap(a, b):
    x,y,w,h = a
    X,Y,W,H = b
    return min(x+w,X+W)-max(x,X) > 1e-7 and min(y+h,Y+H)-max(y,Y) > 1e-7


@dataclass(frozen=True)
class ValidationIssue:
    message: str
    masks: tuple = ()
    checks: tuple = ()
    action: str = ""


def validation_issues(plan, hybrid=None):
    """Shared validation for sequence start and editor; empty checks means global."""
    if not isinstance(plan, dict) or plan.get("version") != 1:
        return [ValidationIssue("Versão de configuração inválida.")]
    masks, checks = plan.get("masks"), plan.get("checks")
    if not isinstance(masks, list) or not isinstance(checks, list):
        return [ValidationIssue("Configuração inválida.")]
    if not masks or not checks:
        return [ValidationIssue("Cadastre pelo menos uma máscara e um CHECK.",
                                action="Adicione um CHECK e desenhe as máscaras.")]
    errors = []
    ids = []
    for m in masks:
        if not isinstance(m, dict) or not isinstance(m.get("id"), str) or not valid_rect(m.get("roi")):
            return [ValidationIssue("Geometria de máscara inválida.")]
        ids.append(m["id"])
    if len(set(ids)) != len(ids):
        errors.append(ValidationIssue("IDs de máscaras duplicados."))
    for i, m in enumerate(masks):
        for other in masks[i+1:]:
            if overlap(m["roi"], other["roi"]):
                errors.append(ValidationIssue(f"Máscaras sobrepostas: {m['id']} / {other['id']}.",
                    (m["id"],other["id"]), action="Mova uma das máscaras para eliminar a sobreposição."))
    names, patterns = set(), {}
    for i,c in enumerate(checks):
        if not isinstance(c, dict) or not isinstance(c.get("states"), dict):
            return [ValidationIssue("CHECK inválido.",checks=(i,))]
        name = str(c.get("name", "")).strip()
        if not name or name.casefold() in names:
            errors.append(ValidationIssue("Nomes de CHECK vazios ou repetidos.",checks=(i,),
                                          action="Renomeie o CHECK."))
        names.add(name.casefold())
        states = c["states"]
        pattern = tuple(states.get(mid) for mid in ids)
        undefined = tuple(mid for mid in ids if states.get(mid) not in (ON,OFF))
        if set(states) != set(ids) or undefined:
            errors.append(ValidationIssue(f"{name}: configure TODOS os segmentos.",undefined,(i,),
                                          "Clique nas máscaras sem estado definido."))
        elif ON not in pattern:
            errors.append(ValidationIssue(f"{name}: deve conter pelo menos um ACESO; placa OFF não é CHECK.",
                                          checks=(i,),action="Confira os segmentos esperados ACESOS."))
        elif pattern in patterns:
            errors.append(ValidationIssue(f"{name}: padrão idêntico a outro CHECK.",
                                          checks=(patterns[pattern],i),action="Confira os estados esperados dos dois CHECKS."))
        patterns.setdefault(pattern,i)
        if "blinking" in c and type(c["blinking"]) is not bool:
            errors.append(ValidationIssue(f"{name}: modo intermitente inválido.",checks=(i,)))
        ms = c.get("stable_ms", 300)
        if type(ms) is not int or not 200 <= ms <= 5000:
            errors.append(ValidationIssue(f"{name}: estabilidade fora de 200–5000 ms.",
                                          checks=(i,),action="Ajuste o tempo de estabilidade."))
    for index, missing in reference_gaps(plan).items():
        name = "Placa OFF" if index == -1 else checks[index]["name"]
        errors.append(ValidationIssue(f"{name}: {len(missing)} amostra(s) ausente(s) na foto salva.",
            missing, () if index == -1 else (index,),
            "Use Recuperar amostras das fotos salvas e confirme os estados e o alinhamento."))
    for m in masks:
        detail = calibration_details(plan, m)
        if detail["status"] != "ready" and m["id"] not in (hybrid or {}):
            if detail["missing"] == [OFF]:
                action = "Desligue a placa e use Capturar placa OFF, ou selecione a máscara e Calibrar máscara APAGADA."
            elif detail["missing"] == [ON]:
                action = "Com o segmento fisicamente aceso, capture o CHECK correto ou use Calibrar máscara ACESA."
            elif detail["missing"]:
                action = "Capture referências reais ACESA e APAGADA."
            else:
                action = "Confira alinhamento, foco e reflexos; recapture as referências."
            errors.append(ValidationIssue(f"{m['id']}: {detail['label']}.",(m["id"],),action=action))
    return errors


def validate(plan, hybrid=None):
    return [issue.message for issue in validation_issues(plan,hybrid)]


class Sequence:
    """Single decision owner. Exact stable match advances; confirmed mismatch rejects."""
    def __init__(self, plan, hybrid=None, auto_ng=False, *, start_present=False):
        errors = validate(plan, hybrid)
        if errors:
            raise ValueError("\n".join(errors))
        self.plan = deepcopy(plan)
        self.hybrid = hybrid or {}
        self.evidence = {}
        self.ids = tuple(m["id"] for m in self.plan["masks"])
        self.limits = {m["id"]: bounds(self.plan, m) for m in self.plan["masks"]}
        self.auto_ng = bool(auto_ng)
        self.auto_diagnostic = {"reason":"waiting" if self.auto_ng else "disabled"}
        self.ng_source = None
        self.blink = BlinkEvidence()
        self.blink_trace = deque(maxlen=120)
        self._trace_origin = None
        self.blink_dark = False
        self._targets = tuple(tuple(c["states"][mid] for mid in self.ids) for c in self.plan["checks"])
        self._calibrated = frozenset(mid for mid,limits in self.limits.items() if limits is not None)
        self.index = 0
        self.results = ["PENDENTE"] * len(self.plan["checks"])
        # The automatic fixture owner may authorize direct evaluation only
        # after confirmed empty -> new stable presence. This is not a pass.
        self.start_mode = "fixture_present" if start_present else "manual_off"
        self.status = "AGUARDANDO" if start_present else "ARMAR_OFF"
        self.confirmed = False
        self.confirmed_pattern = None
        self.last_token = None
        self.last_time = None
        self.pattern = None
        self.since = None
        self.count = 0
        self.failed = []
        self.observed = {}

    @property
    def terminal(self):
        return self.status in ("OK", "NG", "CANCELADO")

    @property
    def current(self):
        return None if self.terminal else self.plan["checks"][self.index]

    def reset_stability(self):
        self.blink.reset()
        self.pattern = self.since = None
        self.count = 0
        self.auto_diagnostic = {"reason":"waiting" if self.auto_ng else "disabled"}

    def missing(self):
        if not self.terminal:
            if self.blink_trace and self.blink_trace[-1].get('event') != 'missing':
                self.blink_trace.append({'event':'missing','check_index':self.index})
            self.reset_stability()
            self.confirmed = False
            self.confirmed_pattern = None
            self.observed = {}
            self.evidence = {}
            self.blink_dark = False

    def confirm_phase(self, pattern=None):
        if self.status != "AGUARDANDO" or (is_blinking(self.current) and self.blink_dark):
            return
        observed = tuple(self.observed.get(mid, UNKNOWN) for mid in self.ids)
        if pattern is None:
            pattern = observed
        if len(pattern) != len(self.ids) or UNKNOWN in pattern:
            return
        self.confirmed = True
        self.confirmed_pattern = tuple(pattern)
        self.last_time = None
        self.reset_stability()

    def cancel(self):
        if not self.terminal:
            self.status = "CANCELADO"
            self.confirmed = False

    def feed(self, token, now, readings, spatial=None):
        if self.terminal or token == self.last_token:
            return
        if self.last_time is not None and (now <= self.last_time or now - self.last_time > .65):
            self.missing()
        self.last_token, self.last_time = token, now
        from .hybrid import assess
        self.observed = {}
        self.evidence = {}
        phase = -1 if self.status == "ARMAR_OFF" else self.index
        for mid in self.ids:
            if mid in self.hybrid:
                state, evidence = assess(self.hybrid[mid], (spatial or {}).get(mid), phase)
                self.observed[mid] = state
                self.evidence[mid] = evidence
            else:
                self.observed[mid] = classify(readings.get(mid), self.limits[mid])
                self.evidence[mid] = {"reason":"same_mask","reading":readings.get(mid),"limits":self.limits[mid]}
        blinking = phase >= 0 and is_blinking(self.current)
        self.blink_dark = False
        # OFF during a blink must be optically verified. Hybrid masks use
        # their board-OFF exemplar only when all individually read bits are OFF.
        if blinking and all(self.observed[mid] == OFF for mid in self.ids if mid not in self.hybrid):
            dark_evidence = {mid:assess(model,(spatial or {}).get(mid),-1)
                             for mid,model in self.hybrid.items()}
            if all(state == OFF for state,_ in dark_evidence.values()):
                self.blink_dark = True
                for mid,(state,evidence) in dark_evidence.items():
                    self.observed[mid],self.evidence[mid] = state,evidence
        pattern = tuple(self.observed[mid] for mid in self.ids)
        if self.confirmed and pattern != self.confirmed_pattern:
            self.confirmed = False
            self.confirmed_pattern = None
            self.reset_stability()
        if pattern != self.pattern:
            self.auto_diagnostic = {"reason":"waiting" if self.auto_ng else "disabled"}
            self.pattern, self.since, self.count = pattern, now, 1
        else:
            self.count += 1
        duration = .30 if self.status == "ARMAR_OFF" else self.current["stable_ms"]/1000
        # The OK path still requires the exact complete pattern. NG-only
        # evidence has its own stability clock, keyed by the proven defect.
        if blinking and self.auto_ng and not self.confirmed:
            from .blink_ng import assess_blink, witness_dark
            diagnostic = assess_blink(self.ids,self._targets,self.index,self.observed,
                                      self._calibrated,readings,self.limits)
            if not self.blink_dark and witness_dark(self.observed,self.blink.witnesses):
                self.blink_dark = True
            kind = "off" if self.blink_dark else diagnostic["reason"]
            if kind == "off" and not self.blink_dark:
                kind = "unknown"
            # NG is confirmed twice, so use an independent short lit-window
            # requirement rather than the continuous OK stability setting.
            required = MIN_PULSE
            failure = diagnostic.get("failure")
            blink_reject = self.blink.observe(failure,now,kind,required,
                                               diagnostic.get("new_on_witnesses",()))
            self.auto_diagnostic = {**diagnostic,"reason":kind if kind != "correct" else "waiting",
                                    "blinking":True,"pulses":2 if blink_reject else self.blink.pulses,
                                    "stable_ms":self.blink.run_ms(now),"required_ms":round(required*1000),
                                    "frames":self.blink.run_count,
                                    "dark_witnesses":sorted(self.blink.witnesses),
                                    **self.blink.diagnostics()}
            if self._trace_origin is None:
                self._trace_origin = now
            self.blink_trace.append({"elapsed_ms":round((now-self._trace_origin)*1000),
                "check_index":self.index,"observed":dict(self.observed),
                "samples":{mid:readings.get(mid) for mid in self.ids
                           if self.observed[mid] != self.current["states"][mid]},
                "diagnostic":dict(self.auto_diagnostic)})
            if blink_reject and failure:
                # Preserve strict readings in debug. The failed tuple contains
                # the separately corroborated NG-only observation.
                self._reject([failure],"auto_blink")
                return
        if self.count < 3 or now - self.since + 1e-9 < duration:
            return
        if self.status == "ARMAR_OFF":
            if all(state == OFF for state in pattern):
                self.status = "AGUARDANDO"
                self.reset_stability()
            return
        expected = self.current["states"]
        target = self._targets[self.index]
        if pattern == target:
            self.results[self.index] = "OK"
            self.index += 1
            self.confirmed = False
            self.confirmed_pattern = None
            self.reset_stability()
            if self.index == len(self.results):
                self.status = "OK"
            return
        failures = [(mid, expected[mid], self.observed[mid])
                    for mid in self.ids
                    if self.observed[mid] != UNKNOWN and self.observed[mid] != expected[mid]]
        if self.confirmed:
            if failures:
                self._reject(failures,"manual")
            return
        if blinking:
            return
        if self.auto_ng:
            from .auto_ng import assess_candidate, MIN_STABLE_SECONDS, MIN_FRAMES
            self.auto_diagnostic = assess_candidate(self.ids,self._targets,self.index,pattern,self._calibrated)
            elapsed = now-self.since
            required = max(duration,MIN_STABLE_SECONDS)
            self.auto_diagnostic.update(stable_ms=round(elapsed*1000),
                                        required_ms=round(required*1000),frames=self.count)
            if (self.auto_diagnostic["reason"] == "candidate"
                    and self.count >= MIN_FRAMES and elapsed+1e-9 >= required):
                self._reject(failures,"auto_visual")

    def _reject(self,failures,source):
        self.failed = list(failures)
        self.ng_source = source
        self.results[self.index] = "NG"
        self.status = "NG"
