"""Sample bounded RGB patches from the oriented full camera frame."""
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QImage
from .view_geometry import pixel_roi
from .fixture_model import GRID


def read_patch(image,roi):
    if image is None or image.isNull():
        return None
    rect=pixel_roi(image.size(),roi)
    if min(rect.width(),rect.height())<8:
        return None
    patch=image.copy(rect).scaled(GRID,GRID,Qt.AspectRatioMode.IgnoreAspectRatio,
                                 Qt.TransformationMode.SmoothTransformation)
    patch=patch.convertToFormat(QImage.Format.Format_RGB888)
    raw=patch.constBits().asstring(patch.sizeInBytes())
    stride=patch.bytesPerLine()
    return tuple(v for y in range(GRID) for v in raw[y*stride:y*stride+GRID*3])


def read_fixture(image,rois):
    return {k:read_patch(image,roi) for k,roi in rois.items()}
