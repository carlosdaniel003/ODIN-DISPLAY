"""Lightweight, static AOI-inspired header artwork."""
from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtGui import QColor, QPainter, QPen, QPolygonF
from PyQt6.QtWidgets import QWidget, QSizePolicy
from .ui_theme import CYAN, EDGE


def paint_odin_mark(painter, size):
    """Original AOI mark in its 24-unit coordinate system, recolored in gold."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.scale(size / 24, size / 24)
    painter.setPen(QPen(QColor(CYAN), 1.7, Qt.PenStyle.SolidLine,
                        Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPolygon(QPolygonF([QPointF(x, y) for x, y in
                                  ((2, 21), (12, 3), (22, 21), (12, 15))]))
    for x1, y1, x2, y2 in ((7, 12, 17, 12), (8, 8, 16, 20), (16, 8, 8, 20)):
        painter.drawLine(QPointF(x1, y1), QPointF(x2, y2))
    painter.restore()


class OdinMark(QWidget):
    """Original ODIN AOI emblem, preserving the header's 34 px footprint."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(34, 34)

    def paintEvent(self, event):
        painter = QPainter(self)
        paint_odin_mark(painter, min(self.width(), self.height()))
        painter.end()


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
