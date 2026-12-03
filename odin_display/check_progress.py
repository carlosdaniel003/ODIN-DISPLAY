"""Read-only presentation of the existing Sequence state."""
from dataclasses import dataclass


@dataclass(frozen=True)
class CheckStep:
    name: str
    status: str

    @property
    def text(self):
        return f"CHECK {self.name} - {self.status}"


def check_steps(sequence):
    if sequence is None:
        return ()
    steps = []
    for index, (check, result) in enumerate(zip(sequence.plan["checks"], sequence.results)):
        if result in ("OK", "NG"):
            status = result
        elif sequence.status == "AGUARDANDO" and index == sequence.index:
            status = "ANALISANDO"
        elif sequence.status in ("NG", "CANCELADO", "OK"):
            status = "NÃO EXECUTADO"
        else:
            status = "PENDENTE"
        steps.append(CheckStep(check["name"], status))
    return tuple(steps)
