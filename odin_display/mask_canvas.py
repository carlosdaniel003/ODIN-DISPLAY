"""Interactive drawing surface. Emits intent; never edits recipe or calibration."""
from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPen
from PyQt6.QtWidgets import QApplication, QWidget

from .checks import ON, OFF, overlap
from .mask_edit import translated_rect
from .view_geometry import fit_rect, selection_roi

STATE_COLORS = {ON:"#22c55e", OFF:"#ef4444", None:"#fbbf24"}


class MaskCanvas(QWidget):
    added = pyqtSignal(object)
    toggled = pyqtSignal(str)
    selection_changed = pyqtSignal(object)
    moved = pyqtSignal(str,object)
    delete_requested = pyqtSignal()

    def __init__(self,image,parent=None):
        super().__init__(parent)
        self.image = image
        self.masks = []
        self.states = {}
        self.pending = set()
        self.review = set()
        self.selected = None
        self.start = self.end = None
        self._drag_mask = None
        self._drag_roi = None
        self._dragged = False
        self.fitted = QRectF()
        self.setMinimumSize(320,220)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def cancel_gesture(self):
        self.start = self.end = None
        self._drag_mask = self._drag_roi = None
        self._dragged = False

    def _rect(self,roi):
        x,y,w,h = roi
        return QRectF(self.fitted.x()+x*self.fitted.width(),
                      self.fitted.y()+y*self.fitted.height(),
                      w*self.fitted.width(),h*self.fitted.height())

    def _hit(self,point):
        return next((m for m in reversed(self.masks) if self._rect(m["roi"]).contains(point)),None)

    def _select(self,mid):
        self.selected = mid
        self.selection_changed.emit(mid)
        self.update()

    def _candidate(self,point):
        if self.fitted.isEmpty() or self._drag_roi is None:
            return None
        delta = point-self.start
        return translated_rect(self._drag_roi,delta.x()/self.fitted.width(),
                               delta.y()/self.fitted.height())

    def _valid_candidate(self,roi):
        return roi is not None and not any(
            m["id"] != self._drag_mask and overlap(m["roi"],roi) for m in self.masks)

    def paintEvent(self,event):
        p = QPainter(self)
        p.fillRect(self.rect(),QColor("#020617"))
        self.fitted = fit_rect(self.image.size(),QRectF(self.rect()))
        if self.fitted.isEmpty():
            return
        p.drawImage(self.fitted,self.image)
        p.save()
        p.setClipRect(self.fitted)
        for m in self.masks:
            mid = m["id"]
            moving = self._dragged and mid == self._drag_mask and self.end is not None
            roi = self._candidate(self.end) if moving else m["roi"]
            if roi is None:
                roi = m["roi"]
            r = self._rect(roi)
            state = self.states.get(mid)
            color = QColor(STATE_COLORS.get(state,STATE_COLORS[None]))
            if moving and not self._valid_candidate(roi):
                color = QColor("#f97316")
            fill = QColor(color)
            fill.setAlpha(45)
            p.fillRect(r,fill)
            p.setPen(QPen(color,2))
            p.drawRect(r)
            if mid == self.selected:
                p.setPen(QPen(QColor("#ffffff"),1,Qt.PenStyle.DashLine))
                p.drawRect(r.adjusted(-3,-3,3,3))
            # Short identifier; the legend and selected details give the state.
            label = mid.removeprefix("MASK_")
            if mid in self.pending or mid in self.review:
                accent = QColor("#fb923c" if mid in self.pending else "#fbbf24")
                p.setPen(QPen(accent,3,Qt.PenStyle.DashLine))
                p.drawRect(r.adjusted(-2,-2,2,2))
                label = ("! " if mid in self.pending else "? ")+label
                p.setPen(QPen(accent))
                label_rect = p.fontMetrics().boundingRect(label)
                x = max(self.fitted.left(),min(r.x(),self.fitted.right()-label_rect.width()-6))
                y = max(self.fitted.top()+label_rect.height()+4,r.y()-5)
                p.fillRect(QRectF(x,y-label_rect.height(),label_rect.width()+6,label_rect.height()+4),QColor("#020617"))
                p.drawText(QPointF(x,y),label)
            else:
                p.setPen(QPen(color))
                p.drawText(QPointF(r.x(),max(self.fitted.top()+12.,r.y()-3)),label)
        if self._dragged and self._drag_mask is None and self.start is not None and self.end is not None:
            p.setPen(QPen(QColor("#fbbf24"),2))
            p.drawRect(QRectF(self.start,self.end).normalized().intersected(self.fitted))
        p.restore()

    def mousePressEvent(self,event):
        if self.fitted.isEmpty() or not self.fitted.contains(event.position()):
            return
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        hit = self._hit(event.position())
        if event.button() == Qt.MouseButton.RightButton:
            self.cancel_gesture()
            self._select(hit["id"] if hit else None)
            return
        if event.button() != Qt.MouseButton.LeftButton:
            return
        self.cancel_gesture()
        self.start = self.end = event.position()
        if hit:
            self._drag_mask = hit["id"]
            self._drag_roi = tuple(hit["roi"])
        self._select(self._drag_mask)

    def mouseMoveEvent(self,event):
        if self.start is not None:
            self.end = event.position()
            delta = self.end-self.start
            if abs(delta.x())+abs(delta.y()) >= QApplication.startDragDistance():
                self._dragged = True
            self.update()

    def mouseReleaseEvent(self,event):
        if self.start is None or event.button() != Qt.MouseButton.LeftButton:
            return
        point = event.position()
        delta = point-self.start
        dragged = self._dragged or abs(delta.x())+abs(delta.y()) >= QApplication.startDragDistance()
        mid = self._drag_mask
        target = self._candidate(point) if mid and dragged else None
        new_roi = (selection_roi(QRectF(self.start,point),self.fitted,self.image.size())
                   if not mid and dragged else None)
        self.cancel_gesture()
        self.update()
        if mid is not None:
            if dragged and target is not None:
                self.moved.emit(mid,target)
            elif not dragged and self.fitted.contains(point):
                self.toggled.emit(mid)
        elif new_roi is not None:
            self.added.emit(new_roi)

    def keyPressEvent(self,event):
        if event.key() == Qt.Key.Key_Delete and self.selected is not None:
            self.delete_requested.emit()
            event.accept()
        elif event.key() == Qt.Key.Key_Escape and self.start is not None:
            self.cancel_gesture()
            self.update()
            event.accept()
        else:
            super().keyPressEvent(event)
