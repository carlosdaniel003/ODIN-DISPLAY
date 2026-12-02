"""Bounded photometric reading from the native oriented judgment image."""
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QImage

from .view_geometry import pixel_roi


def measure(image, mask):
    rect = pixel_roi(image.size(), mask["roi"])
    if min(rect.width(), rect.height()) < 8:
        return None
    # Uniform bounded grid, HSV V = max(R,G,B), robust lower/upper quantiles.
    patch = image.copy(rect).scaled(min(24, rect.width()), min(24, rect.height()),
                                    Qt.AspectRatioMode.IgnoreAspectRatio,
                                    Qt.TransformationMode.FastTransformation)
    patch = patch.convertToFormat(QImage.Format.Format_RGB888)
    raw = patch.constBits().asstring(patch.sizeInBytes())
    stride = patch.bytesPerLine()
    vals = sorted(max(raw[i:i+3]) for y in range(patch.height())
                  for i in range(y*stride, y*stride+patch.width()*3, 3))
    return [vals[int(.10*(len(vals)-1))], vals[int(.90*(len(vals)-1))]] if vals else None


def read_segments(image, masks):
    return {m["id"]: measure(image, m) for m in masks}
