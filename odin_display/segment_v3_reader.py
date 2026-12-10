"""Shared verified V3 loader and ternary neural state reader."""
import json
from pathlib import Path

from .segment_geometry import SEGMENTS
from .segment_inference import SegmentPredictor
from .segment_stress_metrics import state
from .train_segments import THRESHOLD

ROOT=Path(__file__).resolve().parents[1]
MODEL_DIR=ROOT/"reports"/"segment_v3"
# Authorized, locally trained V3 checkpoint verified against the supplied report.
APPROVED_SHA256="d4c14e0ea0ee1903a6373aadda30aaff67604430af48e0037c12b0feda924cfd"
MODEL_LABEL="ODIN SEGMENT V3"


class SegmentV3Reader:
    """One lazy reader per worker; no shared mutable model across workers."""
    def __init__(self,model_dir=MODEL_DIR):
        self.model_dir=Path(model_dir)
        self._predictor=None

    def _load(self):
        if self._predictor is None:
            report=json.loads((self.model_dir/"report.json").read_bytes())
            if (report["schema"]!="odin-segment-refinement-v3"
                    or report["architecture"]!="OdinSegmentV2"
                    or report["experimental_only"] is not True
                    or report["production_approved"] is not False
                    or report["activated"] is not False
                    or report["threshold"]!=THRESHOLD
                    or report["checkpoint_sha256"]!=APPROVED_SHA256):
                raise ValueError("Relatório V3 incompatível com candidato autorizado.")
            predictor=SegmentPredictor(self.model_dir/"segment_model.pt",APPROVED_SHA256,
                                       architecture="OdinSegmentV2")
            if (predictor.parameter_count!=report["parameter_count"]
                    or predictor.training_support!=report["training_support"]):
                raise ValueError("Metadados V3 incompatíveis.")
            self._predictor=predictor
        return self._predictor

    @staticmethod
    def _states(predictor,values):
        # The CNN alone decides states; registration does not supply labels.
        scores=predictor.predict(values)
        if len(scores)!=len(SEGMENTS):
            raise ValueError("Vetor V3 incompatível.")
        result=[]
        for seg,score in zip(SEGMENTS,scores):
            observed=state(score)
            support=predictor.training_support[seg.name]
            # Do not assert a state never represented in training (e.g. 1A/1B ON).
            if observed is not None and not support["on" if observed else "off"]:
                observed=None
            result.append(observed)
        return tuple(result)

    def read(self,values):
        return self._states(self._load(),values)
