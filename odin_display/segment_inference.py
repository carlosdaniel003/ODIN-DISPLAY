"""Read-only CPU inference for the experimental segment checkpoint."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import math

import numpy as np

from .segment_geometry import SIZE
from .segment_annotation import NAMES
from .train_segments import THRESHOLD


class SegmentPredictor:
    def __init__(self,path,expected_sha256,*,architecture="OdinSegmentV1"):
        import torch
        from .neural_model import tensor
        from .segment_model import ARCHITECTURE,SegmentNet
        if architecture=="OdinSegmentV2":
            from .segment_model_v2 import ARCHITECTURE,SegmentNetV2
            factory=SegmentNetV2
        elif architecture==ARCHITECTURE:
            factory=SegmentNet
        else:
            raise ValueError("Arquitetura de segmentos não suportada.")
        raw=Path(path).read_bytes()
        self.sha256=sha256(raw).hexdigest()
        if self.sha256!=expected_sha256:
            raise ValueError("SHA256 do checkpoint diferente do relatório de treino.")
        checkpoint=torch.load(BytesIO(raw),map_location="cpu",weights_only=True)
        if (not isinstance(checkpoint,dict)
                or checkpoint.get("architecture")!=ARCHITECTURE
                or checkpoint.get("experimental_only") is not True
                or tuple(checkpoint.get("segments",()))!=NAMES
                or tuple(checkpoint.get("input_size",()))!=SIZE
                or checkpoint.get("threshold")!=THRESHOLD):
            raise ValueError("Contrato "+ARCHITECTURE+" incompatível.")
        self.training_support=checkpoint["training_support"]
        torch.set_num_threads(min(4,torch.get_num_threads()))
        self.threads=torch.get_num_threads()
        self._torch,self._tensor=torch,tensor
        self._model=factory()
        self._model.load_state_dict(checkpoint["state_dict"],strict=True)
        if any(not torch.isfinite(v).all().item() for v in self._model.state_dict().values()):
            raise ValueError("Pesos neurais não finitos.")
        self._model.eval()
        self.parameter_count=sum(p.numel() for p in self._model.parameters())

    def copy_state_dict(self):
        """Detached CPU copy for authorized offline refinement only."""
        return {k:v.detach().clone() for k,v in self._model.state_dict().items()}

    def predict(self,values):
        if not isinstance(values,np.ndarray) or values.shape!=SIZE or values.dtype!=np.uint8:
            raise ValueError("Recorte V nativo de 660 × 200 exigido.")
        with self._torch.inference_mode():
            logits=self._model(self._tensor(values).unsqueeze(0))
            if tuple(logits.shape)!=(1,len(NAMES)) or not self._torch.isfinite(logits).all():
                raise ValueError("Logits neurais inválidos.")
            scores=tuple(logits.sigmoid()[0].tolist())
        if len(scores)!=len(NAMES) or any(not math.isfinite(s) or not 0<=s<=1 for s in scores):
            raise ValueError("Scores neurais inválidos.")
        return scores
