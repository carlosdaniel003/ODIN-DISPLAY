"""Native camera controls with live cropped preview and saved focus preference."""
import json
from PyQt6.QtCore import Qt

from PyQt6.QtWidgets import (QApplication, QComboBox, QDialog, QDoubleSpinBox, QFormLayout,
                             QLabel, QPushButton, QVBoxLayout, QSlider, QHBoxLayout, QWidget)

from .preview import LivePreview
from .focus_policy import normalize_focus


class CameraSettingsDialog(QDialog):
    def __init__(self, camera, apply_format, focus, rotation, roi, parent=None, *, selecting=False):
        super().__init__(parent)
        self.setWindowTitle("Configurações da câmera")
        self.resize(640, 660)
        self.camera = camera
        self.apply_format = apply_format
        self.focus = normalize_focus(focus)
        self.changed = False
        self.action = None
        layout = QVBoxLayout(self)
        self.preview = LivePreview()
        self.preview.camera = camera
        self.preview.rotation = rotation
        self.preview.roi = roi
        self.preview.setMinimumHeight(140)
        self.preview.setMaximumHeight(230)
        layout.addWidget(self.preview)
        geometry = QHBoxLayout()
        for label, action in (("Cancelar recorte" if selecting else "Selecionar recorte", "select_roi"),
                              ("Imagem inteira", "reset_roi"),
                              ("Trocar câmera", "choose_camera")):
            button = QPushButton(label)
            button.clicked.connect(lambda checked=False, value=action: self._finish_action(value))
            geometry.addWidget(button)
        layout.addLayout(geometry)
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
        self.native = values.get("focus_backend") == "Windows KS"
        self.native_range = values.get("focus_range")
        self.unknown_range = self.native and not self.native_range
        self.distance = QSlider(Qt.Orientation.Horizontal)
        self.distance.setTracking(False)
        self.value_label = QLabel()
        self.minus = QPushButton("−")
        self.plus = QPushButton("+")
        self.minus.clicked.connect(lambda: self._step(-1))
        self.plus.clicked.connect(lambda: self._step(1))
        if self.native_range:
            lo,hi,step = self.native_range
            self.distance.setRange(0,(hi-lo)//step)
            self.distance.setValue(round((values.get("focus_raw",lo)-lo)/step))
        elif not self.native:
            self.distance.setRange(0,1000)
            self.distance.setValue(round(values.get("focus_distance",0)*1000))
        else:
            self.distance.setRange(0,0)
        self.distance.setSingleStep(1)
        control = QWidget()
        bar = QHBoxLayout(control)
        bar.setContentsMargins(0,0,0,0)
        bar.addWidget(self.minus)
        bar.addWidget(self.distance,1)
        bar.addWidget(self.plus)
        bar.addWidget(self.value_label)
        form.addRow("Ajuste de foco",control)
        self._update_slider(values)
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
        note = QLabel("Arraste a barra e solte para aplicar. Use −/+ para ajuste fino. Se a faixa não for informada pelo driver, somente passos unitários a partir do valor real são permitidos. "
                      "O foco salvo é restaurado ao abrir a câmera. O driver pode não aceitar os controles. "
                      "Alterar foco ou exposição exige recapturar as referências CHECKS. "
                      "O valor manual não representa a posição medida pelo autofoco.")
        note.setWordWrap(True)
        layout.addWidget(note)
        close = QPushButton("Salvar foco e fechar")
        close.clicked.connect(self.accept)
        layout.addWidget(close)

    def _finish_action(self, action):
        self.action = action
        self.accept()

    @staticmethod
    def _backend_text(values):
        text = "Controle: " + values.get("focus_backend","indisponível")
        if values.get("focus_range"):
            lo,hi,step = values["focus_range"]
            text += f" | Faixa nativa: {lo}–{hi} | passo {step} | atual: {values.get('focus_raw')}"
        if values.get("focus_backend") == "Windows KS" and not values.get("focus_range"):
            text += f" | Faixa não informada | valor atual: {values.get('focus_raw')}"
        if values.get("focus_native_error"):
            text += " | " + values["focus_native_error"]
        return text

    def _disconnect_preview(self, *_):
        self.camera.frame_changed.disconnect(self.preview.update)

    def _update_slider(self, values):
        manual = self.mode.currentData() == "manual"
        self.distance.setEnabled(manual and not self.unknown_range)
        self.minus.setEnabled(manual)
        self.plus.setEnabled(manual)
        if self.native:
            self.value_label.setText(str(values.get("focus_raw","—")))
        else:
            self.value_label.setText(f"{values.get('focus_distance',0):.3f}")

    def _step(self, direction):
        if self.mode.currentData() != "manual":
            return
        if self.unknown_range:
            current = (self.camera.controls() or {}).get("focus_raw")
            if type(current) is int:
                self._apply_focus({"mode":"manual","raw":current+direction})
        else:
            self.distance.setValue(self.distance.value()+direction)

    def _apply_focus(self, requested):
        self.changed = True
        self.camera.apply_focus(requested)
        context = self.camera.focus_context()
        self.focus = normalize_focus(context["requested"])
        values = context["driver_controls"]
        self.focus_status.setText(self.camera.focus_description)
        self.backend_status.setText(self._backend_text(values))
        self._update_slider(values)
        if self.native_range and type(values.get("focus_raw")) is int:
            lo,hi,step = self.native_range
            self.distance.blockSignals(True)
            self.distance.setValue(round((values["focus_raw"]-lo)/step))
            self.distance.blockSignals(False)

    def _focus(self, *_):
        mode = self.mode.currentData()
        if mode not in ("manual","auto"):
            return
        if mode == "auto":
            requested = {"mode":"auto"}
        elif self.native_range:
            lo,hi,step = self.native_range
            requested = {"mode":"manual","raw":lo+step*self.distance.value()}
        elif self.unknown_range:
            current = (self.camera.controls() or {}).get("focus_raw")
            if type(current) is not int:
                return
            requested = {"mode":"manual","raw":current}
        else:
            requested = {"mode":"manual","distance":self.distance.value()/1000}
        self._apply_focus(requested)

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
