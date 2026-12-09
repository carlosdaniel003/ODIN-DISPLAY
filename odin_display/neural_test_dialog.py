"""Opt-in live HI test; one latest frame, no inspection decisions."""
from collections import deque
import json

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QPixmap
from PyQt6.QtWidgets import (QApplication, QDialog, QHBoxLayout, QLabel,
                             QProgressBar, QPushButton, QVBoxLayout)
from .neural_dataset import CLASSES


class NeuralTestDialog(QDialog):
    def __init__(self, snapshot, predictor, parent=None):
        super().__init__(parent)
        self.setWindowTitle("ODIN DISPLAY | TESTE NEURAL HI V2")
        self.resize(800, 560)
        self._snapshot = snapshot
        self._predictor = predictor
        self._last_token = None
        self._history = deque(maxlen=120)
        layout = QVBoxLayout(self)
        heading = QLabel("HI V2 — TESTE NEURAL AO VIVO")
        heading.setStyleSheet("font-size:21px;font-weight:700;color:#67e8f9")
        layout.addWidget(heading)
        note = QLabel("Experimental • Pontuações não calibradas • Não aprova/reprova placa. "
                      "OFF é aparência visual, não confirmação elétrica. Defeitos inéditos não foram validados.")
        note.setWordWrap(True)
        layout.addWidget(note)
        self.preview = QLabel("Aguardando recorte recente…")
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setMinimumSize(240,160)
        self.preview.setStyleSheet("background:#020617;border:1px solid #34465d")
        layout.addWidget(self.preview,1)
        self.result = QLabel()
        self.result.setWordWrap(True)
        self.result.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.result.setStyleSheet("font-size:19px;font-weight:700;color:#cbd5e1")
        layout.addWidget(self.result)
        self.bars = {}
        for name in CLASSES:
            line = QHBoxLayout()
            label = QLabel(name)
            label.setMinimumWidth(100)
            line.addWidget(label)
            bar = QProgressBar()
            bar.setRange(0,10000)
            bar.setFormat("—")
            line.addWidget(bar,1)
            self.bars[name]=bar
            layout.addLayout(line)
        self.timing = QLabel("Sem leitura")
        layout.addWidget(self.timing)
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
        self.result.setText(message)
        self.result.setStyleSheet("font-size:19px;font-weight:700;color:#cbd5e1")
        self.timing.setText("Sem leitura válida")
        for bar in self.bars.values():
            bar.setValue(0)
            bar.setFormat("—")
        self._last_token = None

    def sample(self):
        if not self.isVisible():
            return
        try:
            current = self._snapshot()
            if current is None:
                self.clear_reading("Aguardando câmera/recorte recente ou inspeção inativa.")
                return
            token,image = current
            if token == self._last_token:
                return
            prediction = self._predictor.predict(image)
            self._last_token = token
            pixmap = QPixmap.fromImage(image)
            self.preview.setPixmap(pixmap.scaled(self.preview.size(), Qt.AspectRatioMode.KeepAspectRatio,
                                                 Qt.TransformationMode.SmoothTransformation))
            names = {"HI":"HI IDENTIFICADO","OUTRO_OK":"OUTRO CHECK — OK (hipótese)",
                     "DEFEITO":"INDÍCIO DE DEFEITO","OFF":"PLACA DESLIGADA","INCERTO":"CLASSIFICAÇÃO INCERTA"}
            self.result.setText(names[prediction.label])
            color = {"HI":"#4ade80","OUTRO_OK":"#94a3b8","DEFEITO":"#f87171","OFF":"#67e8f9","INCERTO":"#fb923c"}[prediction.label]
            self.result.setStyleSheet(f"font-size:19px;font-weight:700;color:{color}")
            for name,score in zip(CLASSES,prediction.scores):
                self.bars[name].setValue(round(score*10000))
                self.bars[name].setFormat(f"{score*100:.2f}%")
            self.timing.setText(f"Frame {token} | Inferência + pré-processamento: {prediction.elapsed_ms:.2f} ms")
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
