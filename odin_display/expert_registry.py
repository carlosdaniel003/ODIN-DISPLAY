"""Explicit registry of neural experts; only HI is available in this migration."""
from types import MappingProxyType


def _load_hi():
    # Keep optional PyTorch and model I/O out of camera/application startup.
    from .neural_inference import HiPredictor
    return HiPredictor()


class ExpertRegistry:
    _loaders = MappingProxyType({"HI": _load_hi})

    @property
    def active_check(self):
        return "HI"

    @property
    def available_checks(self):
        return tuple(self._loaders)

    def load_active(self):
        """Return the active predictor, propagating load errors without fallback."""
        return self._loaders[self.active_check]()
