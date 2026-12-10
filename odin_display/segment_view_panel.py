"""Compact read-only Qt schematic of the actual V3 states."""
from PyQt6.QtCore import Qt,QRectF,QSize
from PyQt6.QtGui import QColor,QPainter,QPen,QFont
from PyQt6.QtWidgets import QFrame,QLabel,QVBoxLayout,QWidget

from .display_patterns import NAMES
from .ui_theme import PANEL_STYLE, BACKGROUND

COLORS={"on":("#166534","#bbf7d0"),"off":("#29384b","#cbd5e1"),
        "uncertain":("#92400e","#ffedd5"),"missing":("#fbbf24","#422006"),
        "extra":("#b91c1c","#fee2e2"),"unavailable":("#172334","#64748b")}
# Stylized fixed display coordinates: no geometric claim about camera pixels.
GLYPH=((18,0,42,12),(64,15,14,33),(64,64,14,33),
       (18,100,42,12),(0,64,14,33),(0,15,14,33),(18,50,42,12))


class SegmentDiagram(QWidget):
    def __init__(self,parent=None):
        super().__init__(parent)
        self.reading=None
        self.setMinimumHeight(94)
        self.setMaximumHeight(132)
        self.setAccessibleName("Estados individuais dos 30 segmentos")

    def sizeHint(self):
        return QSize(540,118)

    def set_reading(self,reading):
        if self.reading!=reading:
            self.reading=reading
            self.update()

    def paintEvent(self,event):
        painter=QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(),QColor(BACKGROUND))
        scale=min(self.width()/510,self.height()/122)
        painter.translate((self.width()-510*scale)/2,(self.height()-122*scale)/2)
        painter.scale(scale,scale)
        painter.setFont(QFont("Segoe UI",9))
        def segment(name,x,y,w,h):
            style="unavailable" if self.reading is None else self.reading.style_for(name)
            fill,ink=COLORS[style]
            rect=QRectF(x,y,w,h)
            painter.setPen(QPen(QColor(ink),1) if style in ("missing","extra","uncertain")
                           else Qt.PenStyle.NoPen)
            painter.setBrush(QColor(fill))
            painter.drawRoundedRect(rect,3,3)
            painter.setPen(QColor(ink))
            painter.drawText(rect,Qt.AlignmentFlag.AlignCenter,name)
        for digit in range(4):
            for letter,(x,y,w,h) in zip("ABCDEFG",GLYPH):
                segment(f"{digit+1}{letter}",10+digit*102+x,5+y,w,h)
        segment("FM",419,30,82,29)
        segment("PONTO",419,73,82,29)
        painter.end()


class SegmentViewPanel(QFrame):
    def __init__(self,parent=None):
        super().__init__(parent)
        self.reading=None
        self.setObjectName("segmentView")
        self.setStyleSheet("QFrame#segmentView {" + PANEL_STYLE + "}"
                           " QFrame#segmentView QLabel {background:transparent;}")
        layout=QVBoxLayout(self)
        layout.setContentsMargins(10,6,10,6)
        layout.setSpacing(4)
        self.title=QLabel("VISÃO NEURAL — ODIN SEGMENT V3")
        self.title.setStyleSheet("color:#67e8f9;font-weight:700;font-size:12px")
        layout.addWidget(self.title)
        self.diagram=SegmentDiagram(self)
        layout.addWidget(self.diagram)
        self.summary=QLabel()
        self.summary.setWordWrap(True)
        self.summary.setStyleSheet("color:#cbd5e1;font-size:12px")
        layout.addWidget(self.summary)
        legend=QLabel("Verde: aceso  |  Cinza: apagado  |  Laranja: incerto  |  "
                      "Amarelo: falta  |  Vermelho: extra")
        legend.setWordWrap(True)
        legend.setStyleSheet("color:#94a3b8;font-size:11px")
        layout.addWidget(legend)
        self.set_reading(None)

    def set_compact(self, compact):
        self.diagram.setMinimumHeight(90 if compact else 120)
        self.diagram.setMaximumHeight(120 if compact else 190)

    def set_reading(self,reading):
        self.reading=reading
        self.diagram.set_reading(reading)
        if reading is None:
            text="SEM LEITURA V3 VÁLIDA"
        elif reading.counts is None:
            text=f"Frame {reading.token} • NG CONGELADO • aguardando leitura V3" if reading.frozen else "SEM LEITURA V3"
        else:
            on,off,unknown=reading.counts
            source="NG CONGELADO" if reading.frozen else "ÚLTIMO FRAME ANALISADO"
            faults=sum(reading.style_for(n) in ("missing","extra") for n in NAMES)
            text=(f"Frame {reading.token} • {source} | Acesos: {on} | Apagados: {off} | "
                  f"Incertos: {unknown}")
            if reading.frozen:
                text+=f" | Divergências destacadas: {faults}"
        if self.summary.text()!=text:
            self.summary.setText(text)

    def apply_diagnostic(self,detail):
        if self.reading is not None:
            self.set_reading(self.reading.with_detail(detail))
