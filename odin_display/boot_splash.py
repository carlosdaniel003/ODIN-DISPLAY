"""Splash HUD local: progresso real de preparação, arte vetorial Qt."""
from __future__ import annotations

import math

from PyQt6.QtCore import QPointF, QRect, QRectF, Qt
from PyQt6.QtGui import (
    QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen,
    QPolygonF, QRadialGradient, QPixmap,
)
from PyQt6.QtWidgets import QApplication, QWidget

from .ui_identity import WINDOW_TITLE, mark_image
from .ui_theme import CYAN, INK as WHITE, MUTED

BRAND_NAME = WINDOW_TITLE
BRAND_SUBTITLE = "OBSERVADOR DIGITAL INTELIGENTE"

DESIGN_WIDTH = 800
DESIGN_HEIGHT = 450
STAGES = (("Bibliotecas", 0, 30), ("CHECKS", 30, 50),
          ("Segmentos", 50, 80), ("Interface", 80, 90), ("Câmera / IA", 90, 100))


def splash_geometry(available: QRect) -> QRect:
    """Centraliza no monitor disponível sem ocupar a tela inteira."""
    scale = min(1.0, available.width() * .64 / DESIGN_WIDTH,
                available.height() * .68 / DESIGN_HEIGHT)
    width = max(1, round(DESIGN_WIDTH * scale))
    height = max(1, round(DESIGN_HEIGHT * scale))
    return QRect(available.x() + (available.width() - width) // 2,
                 available.y() + (available.height() - height) // 2,
                 width, height)


class BootSplash(QWidget):
    """Painel sem moldura nativa, com arte vetorial independente da aplicação."""

    def __init__(self):
        super().__init__(None, Qt.WindowType.SplashScreen |
                         Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowTitle(WINDOW_TITLE)
        self.setAccessibleName("Inicialização do ODIN - DISPLAY")
        self.progress = 0
        self.camera_ready = None
        self.reading_ready = None
        self.radar_angle = 90
        self.message = "INICIALIZANDO ODIN - DISPLAY"
        self.mark = QPixmap.fromImage(mark_image(224))

    def center_on_screen(self):
        from PyQt6.QtGui import QCursor
        screen = QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()
        if screen is not None:
            self.setGeometry(splash_geometry(screen.availableGeometry()))

    def set_progress(self, value: int, message: str | None = None):
        self.progress = max(0, min(100, value))
        if message is not None:
            self.message = message
        self.update()

    def animate_radar(self):
        self.radar_angle = (self.radar_angle - 5) % 360
        self.update()

    def closeEvent(self, event):
        # Não deixa um fechamento da apresentação encerrar a inicialização.
        event.ignore()

    @staticmethod
    def _text(p, rect, value, size, color=WHITE, *, bold=False,
              family="Segoe UI", spacing=0):
        font = QFont(family)
        font.setPixelSize(size)
        font.setBold(bold)
        if spacing:
            font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
        p.setFont(font)
        p.setPen(QColor(color))
        p.drawText(QRectF(*rect), Qt.AlignmentFlag.AlignCenter, value)

    @staticmethod
    def _line(p, a, b, color, width=1):
        p.setPen(QPen(QColor(color), width))
        p.drawLine(QPointF(*a), QPointF(*b))

    def _frame(self, p):
        outline = QPainterPath()
        outline.moveTo(18, 4)
        for x, y in ((782, 4), (796, 18), (796, 432), (782, 446),
                     (18, 446), (4, 432), (4, 18)):
            outline.lineTo(x, y)
        outline.closeSubpath()
        background = QLinearGradient(0, 0, 800, 450)
        background.setColorAt(0, QColor("#251e10"))
        background.setColorAt(.5, QColor("#080909"))
        background.setColorAt(1, QColor("#14120e"))
        p.fillPath(outline, background)
        p.save()
        p.setClipPath(outline)
        halo = QRadialGradient(400, 145, 225)
        halo.setColorAt(0, QColor("#30240c"))
        halo.setColorAt(1, QColor(0, 0, 0, 0))
        p.fillRect(QRectF(0, 0, 800, 450), halo)
        for x in range(32, 800, 40):
            self._line(p, (x, 22), (x, 420), "#332b16", .5)
        for y in range(25, 450, 40):
            self._line(p, (16, y), (784, y), "#332b16", .5)
        # Malha luminosa decorativa; não representa dados de sensores.
        for row in range(7):
            for x in range(16, 785, 7):
                y = 415 + row * 3 + 9 * math.sin(x / 48 + row * .25)
                p.setPen(QColor(218, 169, 44, 80 - row * 8))
                p.drawPoint(QPointF(x, y))
        p.restore()
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor("#806924"), 1.4))
        p.drawPath(outline)
        for a, b in (((20, 16), (150, 16)), ((650, 16), (780, 16)),
                     ((20, 434), (150, 434)), ((650, 434), (780, 434))):
            self._line(p, a, b, CYAN, 2)
        for i in range(3):
            p.fillRect(QRectF(26 + 12 * i, 26, 6, 6), QColor(CYAN))
        self._text(p, (570, 20, 200, 20), "INSPEÇÃO DE DISPLAYS", 10, MUTED,
                   spacing=1)

    def _radar(self, p):
        cx, cy = 400, 132
        p.setBrush(Qt.BrushStyle.NoBrush)
        for radius, color in ((88, "#59491f"), (72, "#806924"), (62, "#443718")):
            p.setPen(QPen(QColor(color), 1))
            p.drawEllipse(QPointF(cx, cy), radius, radius)
        for i in range(72):
            a = i * math.tau / 72
            r = 93 if i % 6 == 0 else 96
            self._line(p, (cx + r * math.cos(a), cy + r * math.sin(a)),
                       (cx + 100 * math.cos(a), cy + 100 * math.sin(a)),
                       "#a48329" if i % 6 == 0 else "#59491f")
        p.setPen(QPen(QColor("#947019"), 4))
        ring = QRectF(cx - 82, cy - 82, 164, 164)
        p.drawArc(ring, 12 * 16, 145 * 16)
        p.setPen(QPen(QColor(CYAN), 4))
        p.drawArc(ring, self.radar_angle * 16, 76 * 16)
        p.drawPixmap(QRectF(cx - 56, cy - 56, 112, 112), self.mark,
                     QRectF(self.mark.rect()))
        for x, direction in ((280, 1), (520, -1)):
            for y, vertical in ((69, 1), (195, -1)):
                self._line(p, (x, y), (x + 18 * direction, y), CYAN)
                self._line(p, (x, y), (x, y + 18 * vertical), CYAN)
        for x, direction in ((72, 1), (728, -1)):
            for i in range(4):
                y = 105 + i * 14
                self._line(p, (x, y), (x + (34 + i * 9) * direction, y),
                           "#695522", 1.2)

    def _progress_bar(self, p):
        bar = QRectF(112, 326, 540, 21)
        border = QPainterPath()
        border.addRoundedRect(bar, 5, 5)
        p.fillPath(border, QColor("#15120b"))
        p.setPen(QPen(QColor("#806924"), 1.4))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(border)
        inner = bar.adjusted(4, 4, -4, -4)
        length = inner.width() * self.progress / 100
        p.save()
        p.setClipRect(QRectF(inner.x(), inner.y(), length, inner.height()))
        gradient = QLinearGradient(inner.left(), 0, inner.right(), 0)
        gradient.setColorAt(0, QColor("#a2781d"))
        gradient.setColorAt(.65, QColor(CYAN))
        gradient.setColorAt(1, QColor("#fff09a"))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(gradient)
        for i in range(0, 560, 23):
            x = inner.x() + i
            y = inner.y()
            p.drawPolygon(QPolygonF([QPointF(x + 7, y), QPointF(x + 22, y),
                                    QPointF(x + 15, inner.bottom()),
                                    QPointF(x, inner.bottom())]))
        p.restore()
        self._text(p, (664, 319, 82, 34), f"{self.progress:02d}%", 23, CYAN,
                   bold=True)
        for i, (stage, lower, upper) in enumerate(STAGES):
            x = 28 + i * 150
            unavailable = stage == "Câmera / IA" and (self.camera_ready is False or self.reading_ready is False)
            done = self.progress >= upper and not unavailable
            active = lower <= self.progress < upper
            color = "#efbec8" if unavailable else CYAN if done or active else "#716448"
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(color), 1.6))
            p.drawEllipse(QPointF(x + 12, 371), 9, 9)
            if unavailable:
                self._line(p, (x+8, 367), (x+16, 375), color, 1.6)
                self._line(p, (x+16, 367), (x+8, 375), color, 1.6)
            elif done:
                self._line(p, (x+7, 371), (x+11, 375), CYAN, 1.6)
                self._line(p, (x+11, 375), (x+18, 367), CYAN, 1.6)
            elif active:
                p.setBrush(QColor(CYAN))
                p.drawEllipse(QPointF(x+12, 371), 3, 3)
            self._text(p, (x+25, 360, 120, 22), stage, 13,
                       WHITE if active or done else MUTED)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.scale(self.width() / DESIGN_WIDTH, self.height() / DESIGN_HEIGHT)
        self._frame(p)
        self._radar(p)
        # Mesma composição tipográfica da marca do cabeçalho.
        font = QFont("Georgia")
        font.setPixelSize(45)
        font.setBold(True)
        p.setFont(font)
        left, right = BRAND_NAME.split("DISPLAY", 1)
        metrics = p.fontMetrics()
        x = (800 - metrics.horizontalAdvance(left + "DISPLAY" + right)) / 2
        p.setPen(QColor(WHITE))
        p.drawText(QPointF(x, 265), left)
        p.setPen(QColor(CYAN))
        p.drawText(QPointF(x + metrics.horizontalAdvance(left), 265), "DISPLAY" + right)
        self._text(p, (40, 273, 720, 22), BRAND_SUBTITLE, 15, WHITE,
                   bold=True, spacing=3)
        self._text(p, (40, 299, 720, 20), self.message, 12, MUTED, spacing=1.5)
        self._progress_bar(p)
        self._text(p, (160, 390, 480, 20),
                   "HI · BT · USB · FM · AUX  |  ODIN SEGMENT V3", 10, MUTED, spacing=1)
        p.end()


