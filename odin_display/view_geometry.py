"""One coordinate system: decoded frame, operator rotation, normalized ROI."""
import math

from PyQt6.QtCore import QRect, QRectF, QSize
from PyQt6.QtGui import QTransform


FULL_ROI = (0.0, 0.0, 1.0, 1.0)


def normalize_roi(values):
    try:
        x, y, w, h = map(float, values)
        if not all(math.isfinite(v) for v in (x, y, w, h)):
            return FULL_ROI
        if min(x, y) < 0 or max(x, y) >= 1 or min(w, h) <= 0 or x + w > 1.000001 or y + h > 1.000001:
            return FULL_ROI
        return x, y, min(w, 1-x), min(h, 1-y)
    except (ValueError, TypeError, OverflowError):
        return FULL_ROI


def orient(image, degrees):
    return image if degrees % 360 == 0 else image.transformed(QTransform().rotate(degrees))


def pixel_roi(size: QSize, roi):
    x, y, w, h = normalize_roi(roi)
    width, height = size.width(), size.height()
    left = max(0, min(width-1, math.floor(x * width + 1e-8)))
    top = max(0, min(height-1, math.floor(y * height + 1e-8)))
    right = min(width, max(left+1, math.ceil((x+w)*width - 1e-8)))
    bottom = min(height, max(top+1, math.ceil((y+h)*height - 1e-8)))
    return QRect(left, top, right-left, bottom-top)


def fit_rect(size, bounds):
    if size.width() <= 0 or size.height() <= 0 or bounds.isEmpty():
        return QRectF()
    scale = min(bounds.width()/size.width(), bounds.height()/size.height())
    w, h = size.width()*scale, size.height()*scale
    return QRectF(bounds.x()+(bounds.width()-w)/2, bounds.y()+(bounds.height()-h)/2, w, h)


def selection_roi(selection, fitted, size):
    """Map a drag over the entire oriented image to exact source pixels."""
    hit = selection.normalized().intersected(fitted)
    if hit.isEmpty() or fitted.isEmpty():
        return None
    x = (hit.x()-fitted.x())/fitted.width()
    y = (hit.y()-fitted.y())/fitted.height()
    w, h = hit.width()/fitted.width(), hit.height()/fitted.height()
    rect = pixel_roi(size, (x, y, w, h))
    if min(rect.width(), rect.height()) < 8:
        return None
    return rect.x()/size.width(), rect.y()/size.height(), rect.width()/size.width(), rect.height()/size.height()


def judgment_image(image, rotation, roi):
    """Return original-resolution pixels for future inspection, never UI pixels."""
    oriented = orient(image, rotation)
    return oriented.copy(pixel_roi(oriented.size(), roi))
