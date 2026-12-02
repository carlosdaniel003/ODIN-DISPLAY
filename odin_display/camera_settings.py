"""Native camera settings, with unavailable features visibly disabled."""
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFormLayout,
                             QLabel, QPushButton, QVBoxLayout)


class CameraSettingsDialog(QDialog):
    def __init__(self, camera, apply_format, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Configurações da câmera")
        self.resize(540, 300)
        self.camera = camera
        self.apply_format = apply_format
        layout = QVBoxLayout(self)
        form = QFormLayout()
        layout.addLayout(form)
        self.formats = QComboBox()
        self.formats.addItem("Automático (driver)", "")
        for key, label in camera.formats():
            self.formats.addItem(label, key)
        self.formats.setCurrentIndex(max(0, self.formats.findData(camera.requested_format)))
        form.addRow("Resolução / FPS", self.formats)
        apply = QPushButton("Aplicar formato e fechar")
        apply.clicked.connect(self._apply)
        form.addRow(apply)
        values = camera.controls() or {}
        self.auto = QCheckBox("Automático")
        self.auto.setChecked(values.get("focus_auto", True))
        self.auto.setEnabled(bool(values.get("auto_focus") and values.get("manual_focus")))
        form.addRow("Foco", self.auto)
        self.distance = QDoubleSpinBox()
        self.distance.setRange(0, 1)
        self.distance.setSingleStep(.05)
        self.distance.setValue(values.get("focus_distance", 0))
        self.distance.setEnabled(bool(values.get("manual_focus") and not self.auto.isChecked()))
        form.addRow("Distância de foco (0–1)", self.distance)
        self.auto.toggled.connect(self._focus)
        self.distance.valueChanged.connect(self._focus)
        self.exposure = QDoubleSpinBox()
        self.exposure.setRange(-3, 3)
        self.exposure.setSingleStep(.25)
        self.exposure.setValue(values.get("exposure", 0))
        self.exposure.setEnabled(bool(values.get("exposure_supported")))
        self.exposure.valueChanged.connect(camera.set_exposure)
        form.addRow("Compensação de exposição (EV)", self.exposure)
        note = QLabel("Controles desabilitados não são anunciados pelo driver. Foco e exposição são aplicados à sessão atual; o formato é salvo por câmera. A taxa efetiva depende do dispositivo.")
        note.setWordWrap(True)
        layout.addWidget(note)
        close = QPushButton("Fechar")
        close.clicked.connect(self.accept)
        layout.addWidget(close)

    def _focus(self, *_):
        self.distance.setEnabled(not self.auto.isChecked() and bool((self.camera.controls() or {}).get("manual_focus")))
        self.camera.set_focus(self.auto.isChecked(), self.distance.value())

    def _apply(self):
        key = self.formats.currentData()
        self.accept()
        self.apply_format(key)
