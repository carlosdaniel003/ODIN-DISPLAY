"""Presentation only: never acquires a camera, loads a model or runs inference."""
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QProgressBar,
                             QVBoxLayout)
from .neural_contract import CLASSES

LABELS = {
    "HI": ("HI IDENTIFICADO", "#4ade80"),
    "OUTRO_OK": ("AGUARDANDO HI", "#94a3b8"),
    "DEFEITO": ("INDÍCIO DE DEFEITO", "#f87171"),
    "OFF": ("PLACA DESLIGADA", "#67e8f9"),
    "INCERTO": ("CLASSIFICAÇÃO INCERTA", "#fb923c"),
}
NEUTRAL = "#cbd5e1"


class NeuralResultPanel(QFrame):
    def __init__(self, check="HI", parent=None):
        super().__init__(parent)
        self.setObjectName("neuralPanel")
        self.setStyleSheet("""
            QFrame#neuralPanel { background:#101b2b; border:1px solid #34465d; border-radius:8px; }
            QFrame#neuralPanel QLabel { background:transparent; }
            QFrame#neuralPanel QProgressBar {
                background:#243247; border:0; border-radius:4px;
                color:#e2e8f0; min-height:16px; max-height:16px;
                text-align:center; font-size:11px;
            }
            QFrame#neuralPanel QProgressBar::chunk { background:#367b92; border-radius:4px; }
        """)
        self.layout_body = QVBoxLayout(self)
        self.layout_body.setContentsMargins(18,16,18,16)
        self.layout_body.setSpacing(12)

        title = QLabel("CHECK ATUAL")
        title.setStyleSheet("color:#94a3b8;font-size:12px;font-weight:600")
        self.layout_body.addWidget(title)
        self.check_label = QLabel(check)
        self.check_label.setStyleSheet("font-size:34px;font-weight:700;color:#67e8f9")
        self.layout_body.addWidget(self.check_label)
        self.model_status = QLabel("HI V2 • MODELO NÃO CARREGADO")
        self.model_status.setWordWrap(True)
        self.model_status.setStyleSheet("color:#94a3b8;font-weight:600")
        self.layout_body.addWidget(self.model_status)

        self.result = QLabel()
        self.result.setWordWrap(True)
        self.result.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.result.setMinimumHeight(64)
        self.layout_body.addWidget(self.result)
        self.bars = {}
        for name in CLASSES:
            row = QHBoxLayout()
            label = QLabel(name)
            label.setStyleSheet(f"color:{LABELS[name][1]};font-weight:600;font-size:12px")
            label.setMinimumWidth(88)
            row.addWidget(label)
            bar = QProgressBar()
            bar.setRange(0,10000)
            row.addWidget(bar,1)
            self.bars[name] = bar
            self.layout_body.addLayout(row)

        self.timing = QLabel()
        self.timing.setStyleSheet("color:#94a3b8;font-size:12px")
        self.timing.setWordWrap(True)
        self.layout_body.addWidget(self.timing)
        self.layout_body.addStretch()
        note = QLabel("Experimental. Pontuações não calibradas; OFF é aparência visual, "
                      "não confirmação elétrica. Não aprova/reprova a placa.")
        note.setWordWrap(True)
        note.setStyleSheet("color:#94a3b8;font-size:12px")
        self.layout_body.addWidget(note)
        self.clear_reading("SEM LEITURA")

    def set_model_status(self, message):
        self.model_status.setText(message)

    def _set_result(self, message, color=NEUTRAL):
        if self.result.text() != message:
            self.result.setText(message)
        style = (f"font-size:20px;font-weight:700;color:{color};"
                 "background:#0b1220;border:1px solid #34465d;border-radius:6px;padding:8px")
        if self.result.styleSheet() != style:
            self.result.setStyleSheet(style)

    def clear_reading(self, message):
        self._set_result(message)
        if self.timing.text() != "Inferência: —":
            self.timing.setText("Inferência: —")
        for bar in self.bars.values():
            if bar.value() != 0:
                bar.setValue(0)
            if bar.format() != "—":
                bar.setFormat("—")

    def show_prediction(self, token, prediction):
        message, color = LABELS[prediction.label]
        if len(prediction.scores) != len(CLASSES):
            raise ValueError("Número de pontuações incompatível.")
        self._set_result(message, color)
        for name, score in zip(CLASSES, prediction.scores):
            bar = self.bars[name]
            value, display = round(score*10000), f"{score*100:.2f}%"
            if bar.value() != value:
                bar.setValue(value)
            if bar.format() != display:
                bar.setFormat(display)
        self.timing.setText(f"Frame {token} | Inferência + pré-processamento: {prediction.elapsed_ms:.2f} ms")
