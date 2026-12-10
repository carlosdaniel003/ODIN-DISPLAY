"""Lightweight, static AOI-inspired header artwork."""
from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtGui import QColor, QPainter, QPen, QPolygonF
from PyQt6.QtWidgets import QWidget, QSizePolicy
from .ui_theme import CYAN, EDGE


class OdinMark(QWidget):
    """Geometric emblem inspired by the provided reference, not an external asset."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(34, 34)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.scale(self.width()/34, self.height()/34)
        p.setPen(QPen(QColor(CYAN), 1.8, Qt.PenStyle.SolidLine,
                      Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        for points in (((17,3),(3,30),(17,22),(31,30),(17,3)),
                       ((10,17),(24,17),(17,9),(10,17)),
                       ((7,23),(17,16),(27,23),(17,28))):
            p.drawPolyline(QPolygonF([QPointF(x,y) for x,y in points]))
        p.end()


class CircuitTrace(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumWidth(0)
        self.setFixedHeight(30)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def paintEvent(self, event):
        if self.width() < 45:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = self.width()
        for y, end in ((17,.96),(25,.81)):
            pts = [(0,y),(.36*w,y),(.46*w,y-7),(end*w,y-7)]
            p.setPen(QPen(QColor(EDGE), 1))
            p.drawPolyline(QPolygonF([QPointF(x,v) for x,v in pts]))
            p.setPen(QPen(QColor(CYAN), 1.5))
            p.drawLine(QPointF(.13*w,y), QPointF(.19*w,y))
            p.fillRect(int(end*w)-2, y-9, 4, 4, QColor(CYAN))
        p.end()
