"""Compact horizontal status strip; widgets update only when state changes."""
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QScrollArea, QSizePolicy, QWidget

from .check_progress import check_steps


COLORS = {
    "OK": ("#123526", "#86efac", "#22c55e"),
    "NG": ("#401d25", "#fda4af", "#ef4444"),
    "ANALISANDO": ("#10334a", "#7dd3fc", "#38bdf8"),
    "PENDENTE": ("#17263a", "#94a3b8", "#34465d"),
    "NÃO EXECUTADO": ("#17263a", "#94a3b8", "#34465d"),
}


class CheckProgressWidget(QScrollArea):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setWidgetResizable(True)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(61)
        self.container = QWidget()
        self.strip = QHBoxLayout(self.container)
        self.strip.setContentsMargins(0, 0, 0, 0)
        self.strip.setSpacing(8)
        self.strip.addStretch()
        self.setWidget(self.container)
        self.labels = []
        self.steps = None
        self.active_index = None
        self.render(None)

    def render(self, sequence):
        steps = check_steps(sequence)
        if steps == self.steps:
            return
        self.steps = steps
        if len(self.labels) != len(steps):
            while self.labels:
                label = self.labels.pop()
                self.strip.removeWidget(label)
                label.deleteLater()
            for _ in steps:
                label = QLabel()
                label.setTextFormat(Qt.TextFormat.PlainText)
                label.setAlignment(Qt.AlignmentFlag.AlignCenter)
                label.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
                label.setFixedHeight(39)
                self.strip.insertWidget(self.strip.count()-1, label)
                self.labels.append(label)
        self.setVisible(bool(steps))
        active = None
        for index, (label, step) in enumerate(zip(self.labels, steps)):
            bg, fg, border = COLORS[step.status]
            label.setText(step.text)
            label.setStyleSheet(
                f"QLabel {{ background:{bg}; color:{fg}; border:1px solid {border};"
                "border-radius:6px; padding:6px 12px; font-weight:700; }"
            )
            if step.status == "ANALISANDO":
                active = index
        self.container.adjustSize()
        if active is not None and active != self.active_index:
            self.ensureWidgetVisible(self.labels[active], 12, 0)
        self.active_index = active
