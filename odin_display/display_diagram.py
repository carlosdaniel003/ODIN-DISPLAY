"""Independent vector display, built from the configured segment geometry.

This widget never reads camera pixels or classifies a segment. Each shape is
bound to the same stable mask ID used by the inspection engine.
"""
from PyQt6.QtCore import QEvent, QPointF, QRectF, QSize, Qt
from PyQt6.QtGui import QColor, QPainter, QPen, QPolygonF
from PyQt6.QtWidgets import QWidget, QToolTip

from .checks import valid_rect
from .inspection_visual import WORDS
from .view_geometry import fit_rect

NEUTRAL = "#475569"


def segment_rect(fitted,roi):
    x,y,w,h = roi
    return QRectF(fitted.x()+x*fitted.width(), fitted.y()+y*fitted.height(),
                  w*fitted.width(),h*fitted.height())


def segment_polygon(rect):
    """Beveled LED shape, retaining the real segment's orientation and bounds."""
    x,y,w,h = rect.x(),rect.y(),rect.width(),rect.height()
    if w >= 1.6*h:
        tip = min(h*.5,w*.25)
        points = [(x+tip,y),(x+w-tip,y),(x+w,y+h/2),
                  (x+w-tip,y+h),(x+tip,y+h),(x,y+h/2)]
    elif h >= 1.6*w:
        tip = min(w*.5,h*.25)
        points = [(x,y+tip),(x+w/2,y),(x+w,y+tip),
                  (x+w,y+h-tip),(x+w/2,y+h),(x,y+h-tip)]
    else:
        # Small symbols and decimal points are not assumed to be digits.
        tip = min(w,h)*.20
        points = [(x+tip,y),(x+w-tip,y),(x+w,y+tip),(x+w,y+h-tip),
                  (x+w-tip,y+h),(x+tip,y+h),(x,y+h-tip),(x,y+tip)]
    return QPolygonF([QPointF(a,b) for a,b in points])


class DisplayDiagram(QWidget):
    def __init__(self,parent=None):
        super().__init__(parent)
        self._segments = ()
        self._readings = {}
        self._source_size = QSize(660,200)
        self._fitted = QRectF()
        self._message = "Configure CHECKS para desenhar o display."
        self.setMinimumSize(160,100)
        self.setMouseTracking(True)

    @property
    def segment_ids(self):
        return tuple(mid for mid,_ in self._segments)

    def set_layout(self,masks,size=None,message=""):
        self._segments = tuple((m["id"],tuple(m["roi"])) for m in masks
                               if valid_rect(m["roi"]))
        self._readings = {}
        if size is not None and size.width()>0 and size.height()>0:
            self._source_size = QSize(size)
        self._message = message or ("Aguardando inspeção — sem leitura"
                                    if self._segments else "Configure CHECKS para desenhar o display.")
        self.update()

    def set_readings(self,readings,size=None):
        readings = tuple(readings)
        changed = False
        if readings:
            # The authoritative inspected recipe can differ from an idle draft.
            segments = tuple((m.id,m.roi) for m in readings)
            changed = segments != self._segments
            self._segments = segments
            if size is not None and size.width()>0 and size.height()>0:
                changed = changed or size != self._source_size
                self._source_size = QSize(size)
        mapped = {m.id:m for m in readings}
        if changed or mapped != self._readings:
            self._readings = mapped
            self.update()

    def color_for(self,mid):
        reading = self._readings.get(mid)
        return reading.color if reading else NEUTRAL

    def paintEvent(self,event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(),QColor("#020617"))
        bounds = QRectF(self.rect()).adjusted(12,12,-12,-12)
        self._fitted = fit_rect(self._source_size,bounds)
        if not self._segments or self._fitted.isEmpty():
            p.setPen(QColor("#94a3b8"))
            p.drawText(bounds,Qt.AlignmentFlag.AlignCenter.value | Qt.TextFlag.TextWordWrap.value,self._message)
            return
        # Preserve the full crop aspect and relative placement, rather than
        # assigning masks to a guessed fixed seven-segment digit.
        bezel = self._fitted.adjusted(-5,-5,5,5)
        p.setPen(QPen(QColor("#334155"),1))
        p.setBrush(QColor("#111827"))
        p.drawRoundedRect(bezel,5,5)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#080f16"))
        p.drawRoundedRect(self._fitted,3,3)
        for mid,roi in self._segments:
            rect = segment_rect(self._fitted,roi)
            color = QColor(self.color_for(mid))
            reading = self._readings.get(mid)
            if reading and reading.color != NEUTRAL:
                glow = QColor(color)
                glow.setAlpha(30)
                p.setBrush(glow)
                p.drawPolygon(segment_polygon(rect.adjusted(-1,-1,1,1)))
            p.setBrush(color)
            p.drawPolygon(segment_polygon(rect))
            if reading and reading.failed:
                p.setPen(QPen(QColor("#ffffff"),2))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawPolygon(segment_polygon(rect.adjusted(-2,-2,2,2)))
                p.setPen(Qt.PenStyle.NoPen)
        if not self._readings:
            p.setPen(QColor("#94a3b8"))
            p.drawText(QRectF(self.rect()).adjusted(8,0,-8,-3),
                       Qt.AlignmentFlag.AlignBottom.value | Qt.AlignmentFlag.AlignHCenter.value |
                       Qt.TextFlag.TextWordWrap.value,self._message)

    def event(self,event):
        if event.type() == QEvent.Type.ToolTip:
            for mid,roi in self._segments:
                if segment_rect(self._fitted,roi).contains(QPointF(event.pos())):
                    reading = self._readings.get(mid)
                    text = mid
                    if reading:
                        text += f" | Observado: {WORDS[reading.observed]} | Esperado: {WORDS[reading.expected]}"
                        if reading.observed != reading.expected:
                            text += " | "+reading.label
                    else:
                        text += " | Sem leitura"
                    QToolTip.showText(event.globalPos(),text,self)
                    return True
            QToolTip.hideText()
            return True
        return super().event(event)
