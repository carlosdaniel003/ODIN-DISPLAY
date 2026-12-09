"""Explicit fixed-order registry; lazy model loading, no mutable sequence state."""
from types import MappingProxyType
from .neural_contract import HI_SPEC, BT_SPEC, USB_SPEC, FM_SPEC, AUX_SPEC

SPECS = MappingProxyType({"HI": HI_SPEC, "BT": BT_SPEC, "USB": USB_SPEC, "FM": FM_SPEC, "AUX": AUX_SPEC})
# The active weight directory is the single source of the displayed version.
MODEL_NAMES = MappingProxyType({check: spec.output_dir.rsplit("/", 1)[-1].upper().replace("_", " ")
                                for check, spec in SPECS.items()})


class ExpertRegistry:
    @property
    def initial_check(self):
        return self.available_checks[0]

    @property
    def available_checks(self):
        return tuple(SPECS)

    def spec(self, check):
        return SPECS[check]

    def load(self, check):
        from .neural_inference import HiPredictor, BtPredictor, UsbPredictor, FmPredictor, AuxPredictor
        return {"HI": HiPredictor, "BT": BtPredictor, "USB": UsbPredictor, "FM": FmPredictor, "AUX": AuxPredictor}[check]()
