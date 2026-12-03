"""Coalesced painting from the latest frame; no Python capture loop or frame queue."""
from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPen
from PyQt6.QtWidgets import QWidget

from .view_geometry import FULL_ROI, fit_rect, orient, pixel_roi, selection_roi
from .inspection_overlay import paint_masks


class LivePreview(QWidget):
    roi_selected = pyqtSignal(object)
    selection_cancelled = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.camera = None
        self.rotation = 0
        self.roi = FULL_ROI
        self.selecting = False
        self._start = self._end = None
        self._fitted = QRectF()
        self._size = None
        self._inspection_image = None
        self._inspection_view = None
        self.setMinimumSize(100, 100)

    def set_inspection_view(self,view,image):
        self._inspection_view = view
        self._inspection_image = image
        self.update()

    def begin_selection(self):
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
        painter.fillRect(self.rect(), QColor("#020617"))
        self._fitted = QRectF()
        self._size = None
        if not self.selecting and self._inspection_image is not None and self._inspection_view is not None:
            image = self._inspection_image
            fitted = fit_rect(image.size(), QRectF(self.rect()))
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.drawImage(fitted,image)
            paint_masks(painter,fitted,self._inspection_view.masks)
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
            painter.setPen(QPen(QColor("#67e8f9"), 2, Qt.PenStyle.DashLine))
            painter.drawRect(existing)
            if self._start is not None and self._end is not None:
                painter.setPen(QPen(QColor("#22d3ee"), 2))
                painter.setBrush(QColor(34, 211, 238, 35))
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
