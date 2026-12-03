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
