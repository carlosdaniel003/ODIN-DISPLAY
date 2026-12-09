"""Explicit fixed-order registry; lazy model loading, no mutable sequence state."""
from types import MappingProxyType
from .neural_contract import HI_SPEC, BT_SPEC, USB_SPEC, FM_SPEC, AUX_SPEC

SPECS = MappingProxyType({"HI": HI_SPEC, "BT": BT_SPEC, "USB": USB_SPEC, "FM": FM_SPEC, "AUX": AUX_SPEC})
MODEL_NAMES = MappingProxyType({"HI": "HI V2", "BT": "BT V1", "USB": "USB V2", "FM": "FM V1", "AUX": "AUX V1"})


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
