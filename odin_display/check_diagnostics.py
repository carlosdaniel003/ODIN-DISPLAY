"""Visual projection of the shared validation, separating warnings from blockers."""
from dataclasses import dataclass
from .checks import ValidationIssue, validation_issues


@dataclass(frozen=True)
class Diagnostics:
    blocking: tuple
    warnings: tuple

    def for_check(self,index):
        return tuple(x for x in self.blocking if not x.checks or index in x.checks)

    def for_mask(self,index,mid):
        return tuple(x for x in self.for_check(index) if mid in x.masks)

    def warnings_for_check(self,index):
        return tuple(x for x in self.warnings if not x.checks or index in x.checks)


def diagnose(plan,hybrid):
    blocking = tuple(validation_issues(plan,hybrid))
    warnings = []
    for mid,model in hybrid.items():
        unsafe = tuple(i for i,t in model["templates"].items() if not t["safe"])
        if unsafe:
            checks = () if -1 in unsafe else unsafe
            warnings.append(ValidationIssue(f"{mid}: referência híbrida ambígua; pode impedir aprovação.",
                (mid,),checks,"Confira reflexão/alinhamento e recapture a referência afetada."))
    return Diagnostics(blocking,tuple(warnings))
