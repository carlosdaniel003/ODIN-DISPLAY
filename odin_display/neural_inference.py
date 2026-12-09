"""Experimental HI prediction, independent of the inspection state machine."""
from dataclasses import dataclass
from pathlib import Path
import math
import time

import numpy as np
from PyQt6.QtGui import QImage

from .neural_contract import ARCHITECTURE, CLASSES, DISPLAY_THRESHOLD

DEFAULT_HI_MODEL = Path(__file__).resolve().parents[1] / "reports" / "hi_v2" / "hi_expert.pt"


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


def experimental_prediction(scores, elapsed_ms):
    scores = tuple(float(v) for v in scores)
    if (len(scores) != len(CLASSES)
            or any(not math.isfinite(v) or not 0 <= v <= 1 for v in scores)
            or abs(sum(scores)-1) > 1e-4):
        raise ValueError("Saída neural inválida.")
    index = max(range(len(scores)), key=scores.__getitem__)
    # Display threshold only, not a calibrated confidence or verdict.
    label = CLASSES[index] if scores[index] >= DISPLAY_THRESHOLD else "INCERTO"
    return Prediction(scores, label, float(elapsed_ms))


class HiPredictor:
    def __init__(self, path=DEFAULT_HI_MODEL):
        path = Path(path)
        if not path.is_file():
            raise ValueError("Modelo não encontrado: " + str(path))
        import torch
        from .neural_model import HiExpert, tensor
        checkpoint = torch.load(path, map_location="cpu", weights_only=True)
        if (not isinstance(checkpoint, dict)
                or checkpoint.get("architecture") != ARCHITECTURE
                or tuple(checkpoint.get("classes", ())) != CLASSES
                or checkpoint.get("experimental_only") is not True):
            raise ValueError("Checkpoint incompatível com HI V2 (quatro classes). Treine a V2 sem substituir os pesos da V1.")
        size = checkpoint.get("input_size")
        if (not isinstance(size, (tuple,list)) or len(size)!=2
                or any(type(v) is not int or v<16 or v>4096 for v in size)):
            raise ValueError("Dimensões de entrada inválidas no modelo.")
        self.input_size = tuple(size)
        self._torch, self._tensor = torch, tensor
        self._model = HiExpert()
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
        return experimental_prediction(scores, (time.perf_counter()-start)*1000)
