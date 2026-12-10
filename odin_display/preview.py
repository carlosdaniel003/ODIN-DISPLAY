"""Coalesced painting from the latest frame; no Python capture loop or frame queue."""
from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPen
from PyQt6.QtWidgets import QWidget

from .view_geometry import FULL_ROI, fit_rect, orient, pixel_roi, selection_roi


class LivePreview(QWidget):
    roi_selected = pyqtSignal(object)
    selection_cancelled = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.camera = None
        self._frozen_frame = None
        self._detail = None
        self.rotation = 0
        self.roi = FULL_ROI
        self.selecting = False
        self._start = self._end = None
        self._fitted = QRectF()
        self._size = None
        self.setMinimumSize(100, 100)

    @property
    def is_frozen(self):
        return self._frozen_frame is not None

    def set_frozen_frame(self, image):
        # The image is already the native, oriented crop used for inference.
        self._frozen_frame = image
        self._detail = None
        self.update()

    def set_defect_detail(self, detail):
        self._detail = detail if self.is_frozen else None
        self.update()

    def begin_selection(self):
        if self.is_frozen:
            return
        self.selecting = True
        self._start = self._end = None
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.update()

    def end_selection(self):
        self.selecting = False
        self._start = self._end = None
        self.unsetCursor()
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#050504"))
        self._fitted = QRectF()
        self._size = None
        if self.is_frozen:
            image = self._frozen_frame
            fitted = fit_rect(image.size(), QRectF(self.rect()))
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.drawImage(fitted, image, QRectF(image.rect()))
            if self._detail is not None:
                sx, sy = fitted.width()/image.width(), fitted.height()/image.height()
                painter.save()
                painter.setClipRect(fitted)
                for index, region in enumerate(self._detail.regions, 1):
                    color = QColor("#fbbf24" if region.kind == "missing" else "#f87171")
                    fill = QColor(color)
                    fill.setAlpha(55)
                    painter.setPen(QPen(color, 3))
                    painter.setBrush(fill)
                    rect = QRectF(fitted.x()+region.x*sx, fitted.y()+region.y*sy,
                                  region.width*sx, region.height*sy)
                    # Keep tiny segments visible even on a reduced preview.
                    width, height = max(16.,rect.width()+8), max(16.,rect.height()+8)
                    marked = QRectF(rect.center().x()-width/2,rect.center().y()-height/2,
                                    width,height).intersected(fitted)
                    painter.setPen(QPen(QColor("#050504"), 7))
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.drawRect(marked)
                    painter.setPen(QPen(color, 3))
                    painter.setBrush(fill)
                    painter.drawRect(marked)
                    painter.setPen(QPen(color))
                    label = f"{region.segment or index} {'FALTA' if region.kind == 'missing' else 'EXTRA'}"
                    font = painter.font()
                    font.setBold(True)
                    font.setPixelSize(14)
                    painter.setFont(font)
                    tw = painter.fontMetrics().horizontalAdvance(label)+10
                    tx = max(fitted.left(),min(marked.left(),fitted.right()-tw))
                    ty = marked.top()-22 if marked.top()-22 >= fitted.top() else marked.bottom()+2
                    ty = min(ty,fitted.bottom()-20)
                    tag = QRectF(tx,ty,tw,20)
                    painter.fillRect(tag,QColor("#050504"))
                    painter.drawText(tag,Qt.AlignmentFlag.AlignCenter,label)
                painter.restore()
            return
        image = self.camera.latest_image() if self.camera else None
        if image is None:
            return
        image = orient(image, self.rotation)
        source = pixel_roi(image.size(), FULL_ROI if self.selecting else self.roi)
        fitted = fit_rect(source.size(), QRectF(self.rect()))
        self._fitted = fitted
        self._size = image.size()
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawImage(fitted, image, QRectF(source))
        if self.selecting:
            x, y, w, h = self.roi
            existing = QRectF(fitted.x()+x*fitted.width(), fitted.y()+y*fitted.height(),
                              w*fitted.width(), h*fitted.height())
            painter.setPen(QPen(QColor("#ffd84d"), 2, Qt.PenStyle.DashLine))
            painter.drawRect(existing)
            if self._start is not None and self._end is not None:
                painter.setPen(QPen(QColor("#ffca39"), 2))
                painter.setBrush(QColor(255, 202, 57, 35))
                painter.drawRect(QRectF(self._start, self._end).normalized().intersected(fitted))

    def _bounded(self, point):
        return QPointF(max(self._fitted.left(), min(self._fitted.right(), point.x())),
                       max(self._fitted.top(), min(self._fitted.bottom(), point.y())))

    def mousePressEvent(self, event):
        if self.selecting and event.button() == Qt.MouseButton.RightButton:
            self.selection_cancelled.emit()
        elif self.selecting and event.button() == Qt.MouseButton.LeftButton and self._fitted.contains(event.position()):
            self._start = self._end = self._bounded(event.position())
            self.update()

    def mouseMoveEvent(self, event):
        if self.selecting and self._start is not None:
            self._end = self._bounded(event.position())
            self.update()

    def mouseReleaseEvent(self, event):
        if not self.selecting or self._start is None or event.button() != Qt.MouseButton.LeftButton:
            return
        roi = None
        if self._size is not None and not self._fitted.isEmpty():
            roi = selection_roi(QRectF(self._start, self._bounded(event.position())), self._fitted, self._size)
        self._start = self._end = None
        if roi is not None:
            self.roi_selected.emit(roi)
        self.update()
