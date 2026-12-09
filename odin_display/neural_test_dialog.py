"""Opt-in live HI test; one latest frame, no inspection decisions."""
from collections import deque
import json

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QPixmap
from PyQt6.QtWidgets import (QApplication, QDialog, QHBoxLayout, QLabel,
                             QPushButton, QVBoxLayout)
from .neural_contract import CLASSES
from .neural_result_panel import NeuralResultPanel


class NeuralTestDialog(QDialog):
    def __init__(self, snapshot, predictor, parent=None):
        super().__init__(parent)
        self.setWindowTitle("ODIN DISPLAY | TESTE NEURAL HI V2")
        self.resize(800, 650)
        self._snapshot = snapshot
        self._predictor = predictor
        self._last_token = None
        self._history = deque(maxlen=120)
        layout = QVBoxLayout(self)
        heading = QLabel("HI V2 — TESTE NEURAL AO VIVO")
        heading.setStyleSheet("font-size:21px;font-weight:700;color:#67e8f9")
        layout.addWidget(heading)
        self.preview = QLabel("Aguardando recorte recente…")
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setMinimumSize(240,160)
        self.preview.setStyleSheet("background:#020617;border:1px solid #34465d")
        layout.addWidget(self.preview,1)
        self.reading = NeuralResultPanel()
        self.reading.set_model_status("HI V2 • MODELO CARREGADO")
        layout.addWidget(self.reading)
        buttons = QHBoxLayout()
        copy = QPushButton("Copiar últimas leituras")
        copy.clicked.connect(self._copy)
        close = QPushButton("Fechar teste")
        close.clicked.connect(self.reject)
        buttons.addWidget(copy)
        buttons.addStretch()
        buttons.addWidget(close)
        layout.addLayout(buttons)
        self.timer = QTimer(self)
        self.timer.setInterval(200)
        self.timer.timeout.connect(self.sample)
        self.finished.connect(self._stop)
        self.clear_reading("Aguardando recorte recente…")

    def showEvent(self,event):
        super().showEvent(event)
        self.timer.start()

    def _stop(self, _result):
        self.timer.stop()
        self._last_token = None

    def clear_reading(self, message):
        self.preview.clear()
        self.preview.setText("Sem amostra válida")
        self.reading.clear_reading(message)
        self._last_token = None

    def sample(self):
        if not self.isVisible():
            return
        try:
            current = self._snapshot()
            if current is None:
                self.clear_reading("Aguardando câmera ou recorte recente.")
                return
            token,image = current
            if token == self._last_token:
                return
            prediction = self._predictor.predict(image)
            self._last_token = token
            pixmap = QPixmap.fromImage(image)
            self.preview.setPixmap(pixmap.scaled(self.preview.size(), Qt.AspectRatioMode.KeepAspectRatio,
                                                 Qt.TransformationMode.SmoothTransformation))
            self.reading.show_prediction(token, prediction)
            self._history.append({"frame":token,"label":prediction.label,
                                  "scores":dict(zip(CLASSES,prediction.scores)),
                                  "elapsed_ms":prediction.elapsed_ms})
        except Exception as exc:
            # Diagnostic failure never propagates to the main camera/inspection.
            self.clear_reading("Teste neural interrompido: "+str(exc))
            self.timer.stop()

    def _copy(self):
        data = {"schema":"odin-hi-live-v2","experimental_only":True,
                "readings":list(self._history)}
        QApplication.clipboard().setText(json.dumps(data,ensure_ascii=False,indent=2))
