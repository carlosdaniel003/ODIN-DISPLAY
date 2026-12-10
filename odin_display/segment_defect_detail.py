"""Experimental V3 post-NG diagnostic; independent of the live judgment."""
from dataclasses import replace
from .defect_detail import Detail,compare_states,reference_images
from .segment_geometry import SIZE,register_segments
from .segment_v3_reader import SegmentV3Reader,MODEL_LABEL


class SegmentDefectDetail(SegmentV3Reader):
    """Owned by the existing diagnostic worker."""
    def inspect_values(self,values,dataset):
        if values.shape!=SIZE:
            return Detail(MODEL_LABEL+" — localização indisponível: exige recorte nativo de 660 × 200.")
        # Registration only provides rectangle coordinates. Never substitute its
        # photometric states for V3 scores. Out-of-pose/dark images abstain.
        registered=register_segments(values)
        if registered is None:
            return Detail(MODEL_LABEL+" — localização indisponível: geometria incompatível.")
        predictor=self._load()
        observed=self._states(predictor,values)
        if sum(v==1 for v in observed[:28])<3:
            return Detail(MODEL_LABEL+" — localização indisponível: estados acesos insuficientes.")
        references=[]
        for name,pixels in reference_images(dataset):
            if register_segments(pixels) is not None:
                references.append((name,self._states(predictor,pixels)))
        detail=compare_states(observed,references,*registered)
        return replace(detail,message=MODEL_LABEL+" — "+detail.message)

    def inspect_crop(self,image,dataset):
        from .neural_inference import value_plane
        if (image.height(),image.width())!=SIZE:
            return Detail(MODEL_LABEL+" — localização indisponível: exige recorte nativo de 660 × 200.")
        return self.inspect_values(value_plane(image),dataset)
