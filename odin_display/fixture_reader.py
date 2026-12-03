"""Sample the exact existing camera crop, with no additional ROI."""
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QImage
from .fixture_model import GRID


def read_fixture(image):
    if image is None or image.isNull() or min(image.width(),image.height())<8:
        return None
    patch=image.scaled(GRID,GRID,Qt.AspectRatioMode.IgnoreAspectRatio,
                       Qt.TransformationMode.SmoothTransformation)
    patch=patch.convertToFormat(QImage.Format.Format_RGB888)
    raw=patch.constBits().asstring(patch.sizeInBytes())
    stride=patch.bytesPerLine()
    return tuple(v for y in range(GRID) for v in raw[y*stride:y*stride+GRID*3])


def reference_samples(plan,images,size):
    """Read valid native CHECK crops once, outside the sampling timer.

    Never use a photo as positive evidence of presence; the model only
    excludes cells that vary when the display changes modes.
    """
    result=[]
    metas=[plan.get("board_off_image")]
    metas.extend(c.get("reference_image") for c in plan["checks"])
    seen=set()
    for meta in metas:
        digest=(meta or {}).get("sha256")
        if not digest or digest in seen:
            continue
        seen.add(digest)
        data=images.get(digest)
        if not data:
            raise ValueError("Foto de referência CHECK indisponível.")
        image=QImage.fromData(data,"PNG")
        if image.isNull() or image.size()!=size:
            raise ValueError("Foto CHECK não corresponde ao recorte atual.")
        vector=read_fixture(image)
        if vector is None:
            raise ValueError("Foto CHECK inválida para reconhecimento do suporte.")
        result.append(vector)
    return tuple(result)
