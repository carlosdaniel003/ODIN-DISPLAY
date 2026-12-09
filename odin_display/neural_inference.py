"""Experimental prediction for independent neural display experts."""
from dataclasses import dataclass
from pathlib import Path
import math
import time

import numpy as np
from PyQt6.QtGui import QImage

from .neural_contract import HI_SPEC, BT_SPEC, USB_SPEC, FM_SPEC, AUX_SPEC, DISPLAY_THRESHOLD

from .expert_registry import SPECS, MODEL_NAMES

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_HI_MODEL = ROOT / HI_SPEC.output_dir / HI_SPEC.model_filename
DEFAULT_BT_MODEL = ROOT / BT_SPEC.output_dir / BT_SPEC.model_filename
DEFAULT_USB_MODEL = ROOT / USB_SPEC.output_dir / USB_SPEC.model_filename
DEFAULT_FM_MODEL = ROOT / FM_SPEC.output_dir / FM_SPEC.model_filename
DEFAULT_AUX_MODEL = ROOT / AUX_SPEC.output_dir / AUX_SPEC.model_filename
MODEL_LABELS = {spec: MODEL_NAMES[check] for check, spec in SPECS.items()}


def value_plane(image):
    """Same max(R,G,B) as PNG training; respect Qt row padding."""
    if image is None or image.isNull():
        raise ValueError("Recorte indisponível.")
    rgb = image.convertToFormat(QImage.Format.Format_RGB888)
    ptr = rgb.constBits()
    ptr.setsize(rgb.sizeInBytes())
    rows = np.frombuffer(ptr, dtype=np.uint8).reshape(rgb.height(), rgb.bytesPerLine())
    pixels = rows[:, :rgb.width()*3].reshape(rgb.height(), rgb.width(), 3)
    return pixels.max(axis=2)


@dataclass(frozen=True)
class Prediction:
    scores: tuple
    label: str
    elapsed_ms: float


def experimental_prediction(scores, elapsed_ms, *, spec=HI_SPEC):
    classes = spec.classes
    scores = tuple(float(v) for v in scores)
    if (len(scores) != len(classes)
            or any(not math.isfinite(v) or not 0 <= v <= 1 for v in scores)
            or abs(sum(scores)-1) > 1e-4):
        raise ValueError("Saída neural inválida.")
    index = max(range(len(scores)), key=scores.__getitem__)
    # Display threshold only, not a calibrated confidence or verdict.
    label = classes[index] if scores[index] >= DISPLAY_THRESHOLD else "INCERTO"
    return Prediction(scores, label, float(elapsed_ms))


class ExpertPredictor:
    def __init__(self, path, *, spec):
        self.spec = spec
        path = Path(path)
        if not path.is_file():
            raise ValueError("Modelo não encontrado: " + str(path))
        import torch
        from .neural_model import DisplayExpert, tensor
        checkpoint = torch.load(path, map_location="cpu", weights_only=True)
        if (not isinstance(checkpoint, dict)
                or checkpoint.get("architecture") != spec.architecture
                or tuple(checkpoint.get("classes", ())) != spec.classes
                or checkpoint.get("experimental_only") is not True):
            raise ValueError(f"Checkpoint incompatível com {MODEL_LABELS.get(spec, spec.architecture)} ({spec.architecture}): classes {spec.classes}.")
        size = checkpoint.get("input_size")
        if (not isinstance(size, (tuple,list)) or len(size)!=2
                or any(type(v) is not int or v<16 or v>4096 for v in size)):
            raise ValueError("Dimensões de entrada inválidas no modelo.")
        self.input_size = tuple(size)
        self._torch, self._tensor = torch, tensor
        self._model = DisplayExpert(len(spec.classes))
        self._model.load_state_dict(checkpoint["state_dict"], strict=True)
        if any(not torch.isfinite(v).all().item() for v in self._model.state_dict().values()):
            raise ValueError("Pesos neurais inválidos.")
        self._model.eval()
        # CPU-only; limit parallelism as in the training script.
        torch.set_num_threads(min(4,torch.get_num_threads()))

    def predict(self, image):
        if image is None or image.isNull():
            raise ValueError("Recorte indisponível.")
        actual = (image.height(), image.width())
        if actual != self.input_size:
            h,w = self.input_size
            raise ValueError(f"Recorte incompatível: {actual[1]} × {actual[0]}; modelo exige {w} × {h}.")
        start = time.perf_counter()
        values = value_plane(image)
        with self._torch.inference_mode():
            scores = self._model(self._tensor(values).unsqueeze(0)).softmax(1)[0].tolist()
        return experimental_prediction(scores, (time.perf_counter()-start)*1000, spec=self.spec)


class HiPredictor(ExpertPredictor):
    def __init__(self, path=DEFAULT_HI_MODEL):
        super().__init__(path, spec=HI_SPEC)


class BtPredictor(ExpertPredictor):
    def __init__(self, path=DEFAULT_BT_MODEL):
        super().__init__(path, spec=BT_SPEC)


class UsbPredictor(ExpertPredictor):
    def __init__(self, path=DEFAULT_USB_MODEL):
        super().__init__(path, spec=USB_SPEC)


class FmPredictor(ExpertPredictor):
    def __init__(self, path=DEFAULT_FM_MODEL):
        super().__init__(path, spec=FM_SPEC)


class AuxPredictor(ExpertPredictor):
    def __init__(self, path=DEFAULT_AUX_MODEL):
        super().__init__(path, spec=AUX_SPEC)
