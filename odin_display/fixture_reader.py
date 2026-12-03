"""Read full camera context separately from the unchanged judgment crop."""
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QImage
from .fixture_model import GRID
from .view_geometry import orient,pixel_roi


def read_fixture(image):
    if image is None or image.isNull() or min(image.width(),image.height())<8:
        return None
    patch=image.scaled(GRID,GRID,Qt.AspectRatioMode.IgnoreAspectRatio,
                       Qt.TransformationMode.SmoothTransformation)
    patch=patch.convertToFormat(QImage.Format.Format_RGB888)
    raw=patch.constBits().asstring(patch.sizeInBytes())
    stride=patch.bytesPerLine()
    return tuple(v for y in range(GRID) for v in raw[y*stride:y*stride+GRID*3])



def split_fixture_frame(image,rotation,roi):
    """Same oriented native crop as judgment_image, plus original context."""
    full=orient(image,rotation)
    return full,full.copy(pixel_roi(full.size(),roi))
