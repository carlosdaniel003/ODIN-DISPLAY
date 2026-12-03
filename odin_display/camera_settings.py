"""Native camera controls with live cropped preview and saved focus preference."""
import json

from PyQt6.QtWidgets import (QApplication, QComboBox, QDialog, QDoubleSpinBox, QFormLayout,
                             QLabel, QPushButton, QVBoxLayout)

from .preview import LivePreview
from .focus_policy import normalize_focus


class CameraSettingsDialog(QDialog):
    def __init__(self, camera, apply_format, focus, rotation, roi, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Configurações da câmera")
        self.resize(640, 660)
        self.camera = camera
        self.apply_format = apply_format
        self.focus = normalize_focus(focus)
        self.changed = False
        layout = QVBoxLayout(self)
        self.preview = LivePreview()
        self.preview.camera = camera
        self.preview.rotation = rotation
        self.preview.roi = roi
        self.preview.setMinimumHeight(140)
        self.preview.setMaximumHeight(230)
        layout.addWidget(self.preview)
        camera.frame_changed.connect(self.preview.update)
        self.finished.connect(self._disconnect_preview)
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
        self.mode = QComboBox()
        if values.get("auto_focus"):
            self.mode.addItem("Automático — priorizar recorte quando suportado", "auto")
        if values.get("manual_focus"):
            self.mode.addItem("Manual — manter distância fixa", "manual")
        if not self.mode.count():
            self.mode.addItem("Controlado pelo driver / ajuste físico", "driver")
            self.mode.setEnabled(False)
        actual_manual = values.get("manual_focus") and not values.get("focus_auto")
        selected = self.mode.findData(self.focus["mode"])
        if selected < 0 and actual_manual:
            selected = self.mode.findData("manual")
        self.mode.setCurrentIndex(max(0,selected))
        form.addRow("Foco", self.mode)
        self.distance = QDoubleSpinBox()
        self.distance.setRange(0, 1)
        self.distance.setDecimals(3)
        native_range = values.get("focus_range")
        self.distance.setSingleStep(max(.001, native_range[2]/(native_range[1]-native_range[0])) if native_range else .01)
        self.distance.setKeyboardTracking(False)
        self.distance.setValue(values.get("focus_distance", 1))
        self.distance.setEnabled(self.mode.currentData() == "manual")
        form.addRow("Distância de foco (0–1)", self.distance)
        self.focus_status = QLabel(camera.focus_description)
        self.focus_status.setWordWrap(True)
        form.addRow(self.focus_status)
        self.backend_status = QLabel(self._backend_text(values))
        self.backend_status.setWordWrap(True)
        form.addRow(self.backend_status)
        debug = QPushButton("Copiar debug do foco")
        debug.clicked.connect(lambda: QApplication.clipboard().setText(json.dumps(camera.focus_context(), ensure_ascii=False, indent=2)))
        form.addRow(debug)
        self.mode.currentIndexChanged.connect(self._focus)
        self.distance.valueChanged.connect(self._focus)
        refocus = QPushButton("Reaplicar foco automático")
        refocus.setEnabled(bool(values.get("auto_focus")))
        refocus.clicked.connect(self._refocus)
        form.addRow(refocus)
        self.exposure = QDoubleSpinBox()
        self.exposure.setRange(-3, 3)
        self.exposure.setSingleStep(.25)
        self.exposure.setValue(values.get("exposure", 0))
        self.exposure.setEnabled(bool(values.get("exposure_supported")))
        self.exposure.valueChanged.connect(self._exposure)
        form.addRow("Compensação de exposição (EV)", self.exposure)
        note = QLabel("Ajuste olhando a prévia. Para placa fixa, prefira foco manual e confirme a nitidez. "
                      "O foco salvo é restaurado ao abrir a câmera. O driver pode não aceitar os controles. "
                      "Alterar foco ou exposição exige recapturar as referências CHECKS. "
                      "O valor manual não representa a posição medida pelo autofoco.")
        note.setWordWrap(True)
        layout.addWidget(note)
        close = QPushButton("Salvar foco e fechar")
        close.clicked.connect(self.accept)
        layout.addWidget(close)

    @staticmethod
    def _backend_text(values):
        text = "Controle: " + values.get("focus_backend","indisponível")
        if values.get("focus_range"):
            lo,hi,step = values["focus_range"]
            text += f" | Faixa nativa: {lo}–{hi} | passo {step} | atual: {values.get('focus_raw')}"
        if values.get("focus_native_error"):
            text += " | " + values["focus_native_error"]
        return text

    def _disconnect_preview(self, *_):
        self.camera.frame_changed.disconnect(self.preview.update)

    def _focus(self, *_):
        mode = self.mode.currentData()
        self.distance.setEnabled(mode == "manual")
        if mode not in ("manual","auto"):
            return
        self.changed = True
        self.focus = normalize_focus({"mode":mode,"distance":self.distance.value()})
        self.camera.apply_focus(self.focus)
        self.focus_status.setText(self.camera.focus_description)
        self.backend_status.setText(self._backend_text(self.camera.controls() or {}))

    def _refocus(self):
        index = self.mode.findData("auto")
        if index >= 0:
            if index == self.mode.currentIndex():
                self._focus()
            else:
                self.mode.setCurrentIndex(index)

    def _exposure(self, value):
        self.changed = True
        self.camera.set_exposure(value)

    def _apply(self):
        self.apply_format(self.formats.currentData())
        self.accept()
