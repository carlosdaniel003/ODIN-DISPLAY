"""Bounded photometric reading from the native oriented judgment image."""
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QImage

from .view_geometry import pixel_roi
from .hybrid import quantiles, compile_models


def sample_pixels(image, mask):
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
    return tuple(max(raw[i:i+3]) for y in range(patch.height())
                 for i in range(y*stride, y*stride+patch.width()*3, 3))


def measure(image, mask):
    return quantiles(sample_pixels(image,mask))


def read_segments(image, masks):
    return {m["id"]: measure(image, m) for m in masks}

def read_observations(image, masks, hybrid):
    readings, spatial = {}, {}
    for m in masks:
        mid = m["id"]
        pixels = sample_pixels(image,m)
        readings[mid] = quantiles(pixels)
        if mid in hybrid:
            spatial[mid] = pixels
    return readings, spatial


def prepare_hybrid(plan, images):
    references = {}
    sources = [(-1,plan.get("board_off_image"))]
    sources += [(i,c.get("reference_image")) for i,c in enumerate(plan["checks"])]
    size = None
    for i,meta in sources:
        data = images.get((meta or {}).get("sha256"))
        if not data:
            continue
        image = QImage.fromData(data,"PNG")
        if image.isNull():
            continue
        if size is None:
            size = image.size()
        elif image.size() != size:
            return {}
        references[i] = {m["id"]:sample_pixels(image,m) for m in plan["masks"]}
    return compile_models(plan,references)
