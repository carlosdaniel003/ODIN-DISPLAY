"""Presentation only: never acquires a camera, loads a model or runs inference."""
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QProgressBar,
                             QVBoxLayout)
from .expert_registry import SPECS, MODEL_NAMES
from .ui_theme import PANEL_STYLE, SECTION_STYLE

LABELS = {
    "HI": ("HI IDENTIFICADO", "#82d8ad"),
    "BLUETOOTH": ("BLUETOOTH IDENTIFICADO", "#82d8ad"),
    "USB": ("USB IDENTIFICADO", "#82d8ad"),
    "FM": ("FM IDENTIFICADO", "#82d8ad"),
    "AUX": ("AUX IDENTIFICADO", "#82d8ad"),
    "OUTRO_OK": ("AGUARDANDO HI", "#9fb6c3"),
    "DEFEITO": ("INDÍCIO DE DEFEITO", "#efbec8"),
    "OFF": ("PLACA DESLIGADA", "#63cde7"),
    "INCERTO": ("CLASSIFICAÇÃO INCERTA", "#fb923c"),
}
NEUTRAL = "#cbd5e1"


class NeuralResultPanel(QFrame):
    def __init__(self, check="HI", parent=None):
        super().__init__(parent)
        self.setObjectName("neuralPanel")
        self.setStyleSheet("QFrame#neuralPanel {" + PANEL_STYLE + "}" + """
            QFrame#neuralPanel QLabel { background:transparent; }
            QFrame#neuralPanel QProgressBar {
                background:#152d3e; border:1px solid #294957; border-radius:3px;
                color:#e2e8f0; min-height:16px; max-height:16px;
                text-align:center; font-size:11px;
            }
            QFrame#neuralPanel QProgressBar::chunk { background:#297b94; border-radius:2px; }
        """)
        self.layout_body = QVBoxLayout(self)
        self.layout_body.setContentsMargins(10,9,10,9)
        self.layout_body.setSpacing(6)
        self.heading = QLabel("RESULTADO • INSPEÇÃO NEURAL")
        self.heading.setStyleSheet(SECTION_STYLE)
        self.layout_body.addWidget(self.heading)

        self.event = QLabel()
        self.event.setWordWrap(True)
        self.event.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.event.setMinimumHeight(54)
        self.layout_body.addWidget(self.event)
        self.set_event("AGUARDANDO HI", "idle")

        checks = QGridLayout()
        checks.setSpacing(6)
        self.check_cards = {}
        for i, name in enumerate(SPECS):
            card = QLabel()
            card.setAlignment(Qt.AlignmentFlag.AlignCenter)
            card.setWordWrap(False)
            card.setMinimumHeight(46)
            checks.addWidget(card, i//3, i%3)
            checks.setColumnStretch(i%3, 1)
            self.check_cards[name] = card
        self.layout_body.addLayout(checks)

        title = QLabel("CHECK ATUAL")
        title.setStyleSheet("color:#9fb6c3;font-size:12px;font-weight:600")
        self.layout_body.addWidget(title)
        self.check_label = QLabel(check)
        self.check_label.setStyleSheet("font-size:28px;font-weight:700;color:#63cde7")
        self.layout_body.addWidget(self.check_label)
        self.model_status = QLabel(f"{MODEL_NAMES[check]} • MODELO NÃO CARREGADO")
        self.model_status.setWordWrap(True)
        self.model_status.setStyleSheet("color:#9fb6c3;font-weight:600")
        self.layout_body.addWidget(self.model_status)

        self.result = QLabel()
        self.result.setWordWrap(True)
        self.result.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.result.setMinimumHeight(50)
        self.layout_body.addWidget(self.result)
        self.check = check
        self.classes = SPECS[check].classes
        self._class_labels = []
        self.bars = {}
        for name in self.classes:
            row = QHBoxLayout()
            label = QLabel(name)
            label.setStyleSheet(f"color:{LABELS[name][1]};font-weight:600;font-size:12px")
            label.setMinimumWidth(110)
            self._class_labels.append(label)
            row.addWidget(label)
            bar = QProgressBar()
            bar.setRange(0,10000)
            row.addWidget(bar,1)
            self.bars[name] = bar
            self.layout_body.addLayout(row)

        self.timing = QLabel()
        self.timing.setStyleSheet("color:#9fb6c3;font-size:12px")
        self.timing.setWordWrap(True)
        self.layout_body.addWidget(self.timing)
        self.progress = QLabel()
        self.progress.setWordWrap(True)
        self.layout_body.addWidget(self.progress)
        self.layout_body.addStretch()
        note = QLabel("Experimental. Pontuações não calibradas; OFF é aparência visual, "
                      "não confirmação elétrica. OK/NG visual experimental. "
                      "F2 reinicia; NG aguarda OFF.")
        note.setWordWrap(True)
        note.setStyleSheet("color:#9bb2c1;font-size:11px")
        self.layout_body.addWidget(note)
        self.set_check(check)
        self.clear_reading("SEM LEITURA")

    def set_compact(self, compact):
        self.layout_body.setSpacing(5 if compact else 9)
        margin = 9 if compact else 13
        self.layout_body.setContentsMargins(margin, margin, margin, margin)
        self.check_label.setStyleSheet(
            f"font-size:{26 if compact else 32}px;font-weight:700;color:#63cde7")

    def set_check(self, check, confirmed=(), *, rejected=False):
        if check != self.check:
            old_bars = list(self.bars.values())
            self.check = check
            self.classes = SPECS[check].classes
            self.check_label.setText(check)
            self.bars = dict(zip(self.classes, old_bars))
            for name, label in zip(self.classes, self._class_labels):
                label.setText(name)
                label.setStyleSheet(f"color:{LABELS[name][1]};font-weight:600;font-size:12px")
            self.clear_reading("AGUARDANDO FRAME RECENTE")
        for name, card in self.check_cards.items():
            if name == check and rejected:
                state, color, background = "REPROVADO", "#efbec8", "#34212b"
            elif name in confirmed:
                state, color, background = "APROVADO", "#82d8ad", "#122c27"
            elif name == check:
                state, color, background = "ATUAL", "#63cde7", "#102b3a"
            else:
                state, color, background = "PENDENTE", "#9fb6c3", "#0e202e"
            text = f"{name}\n{state}"
            style = (f"color:{color};background:{background};border:1px solid {color};"
                     "border-radius:5px;padding:3px;font-size:12px;font-weight:700")
            if card.text() != text:
                card.setText(text)
            if card.styleSheet() != style:
                card.setStyleSheet(style)
        progress = f"{len(confirmed)}/{len(SPECS)} CHECKS APROVADOS"
        if self.progress.text() != progress:
            self.progress.setText(progress)

    def set_event(self, message, state):
        color, background = {"OK":("#82d8ad","#122c27"),
                             "NG":("#efbec8","#34212b"),
                             "idle":("#63cde7","#102b3a")}[state]
        style = (f"color:{color};background:{background};border:1px solid {color};border-left:3px solid {color};"
                 "border-radius:5px;padding:5px;font-size:16px;font-weight:700")
        if self.event.text() != message:
            self.event.setText(message)
        if self.event.styleSheet() != style:
            self.event.setStyleSheet(style)

    def set_model_status(self, message):
        self.model_status.setText(message)

    def _set_result(self, message, color=NEUTRAL):
        if self.result.text() != message:
            self.result.setText(message)
        style = (f"font-size:17px;font-weight:700;color:{color};"
                 "background:#07111c;border:1px solid #315e71;border-radius:5px;padding:5px")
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

    def show_prediction(self, token, prediction, *, validation_message=None, validation_color=None):
        message, color = LABELS[prediction.label]
        if self.check != "HI" and prediction.label == "OFF":
            message = f"DISPLAY APAGADO — AGUARDANDO {self.check}"
        elif prediction.label == "OUTRO_OK":
            message = f"AGUARDANDO {self.check}"
        if prediction.label not in (*self.classes, "INCERTO") or len(prediction.scores) != len(self.classes):
            raise ValueError("Número de pontuações incompatível.")
        self._set_result(validation_message or message, validation_color or color)
        for name, score in zip(self.classes, prediction.scores):
            bar = self.bars[name]
            value, display = round(score*10000), f"{score*100:.2f}%"
            if bar.value() != value:
                bar.setValue(value)
            if bar.format() != display:
                bar.setFormat(display)
        self.timing.setText(f"Frame {token} | Inferência + pré-processamento: {prediction.elapsed_ms:.2f} ms")
