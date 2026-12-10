"""Full-screen operator interface and composition."""
from PyQt6.QtCore import QSettings, Qt, QTimer, QProcess
import sys
from PyQt6.QtGui import QKeySequence, QShortcut
from datetime import datetime
from pathlib import Path
import hashlib
import json

from PyQt6.QtCore import QStandardPaths
from PyQt6.QtWidgets import QFileDialog, QMessageBox
from .preview import LivePreview
from .camera_settings import CameraSettingsDialog
from .focus_policy import normalize_focus, focus_target
from .view_geometry import FULL_ROI, normalize_roi, judgment_image
from .expert_registry import ExpertRegistry
from .neural_result_panel import NeuralResultPanel
from .segment_view_panel import SegmentViewPanel
from .neural_live import NeuralLiveController
from .defect_detail_controller import DefectDetailController
from PyQt6.QtWidgets import (
    QComboBox, QHBoxLayout, QLabel, QMainWindow, QPushButton,
    QSizePolicy, QStackedLayout, QVBoxLayout, QWidget,
)

from .camera import CameraSession, desktop_hint
from .camera_policy import candidates, choose, classify


STYLE = """
QMainWindow, QWidget { background: #0b1220; color: #e2e8f0; font-family: 'Segoe UI'; font-size: 14px; }
QLabel#brand { font-size: 25px; font-weight: 700; letter-spacing: 1px; color: #f1f5f9; }
QLabel#subtitle, QLabel#details { color: #94a3b8; font-size: 13px; }
QLabel#status { color: #67e8f9; font-weight: 600; }
QLabel#placeholder { background: #020617; color: #94a3b8; font-size: 20px; }
QPushButton, QComboBox { background: #17263a; border: 1px solid #34465d; border-radius: 6px; padding: 9px 14px; }
QPushButton:hover { background: #243b53; }
QPushButton:disabled { color: #64748b; }
QPushButton#open { background: #075985; border-color: #0ea5e9; }
QPushButton#open:hover { background: #0369a1; }
QComboBox QAbstractItemView { background: #17263a; selection-background-color: #075985; }
"""


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("ODIN DISPLAY")
        self.setStyleSheet(STYLE)
        self.resize(1100, 720)
        self._settings = QSettings()
        self._desktop = desktop_hint()
        self._listed = []
        self._closing = False
        self._camera_dialog_open = False
        self._profile_id = None
        self._roi_size = None
        self._format = ""
        self._focus = normalize_focus(None)
        self.experts = ExpertRegistry()

        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(24, 18, 24, 16)
        layout.setSpacing(12)

        header = QHBoxLayout()
        brand_box = QVBoxLayout()
        brand = QLabel("ODIN  |  DISPLAY")
        brand.setObjectName("brand")
        subtitle = QLabel("INSPEÇÃO NEURAL  /  MODO EXPERIMENTAL")
        subtitle.setObjectName("subtitle")
        brand_box.addWidget(brand)
        brand_box.addWidget(subtitle)
        header.addLayout(brand_box)
        header.addStretch()
        self.combo = QComboBox()
        self.combo.setMinimumContentsLength(16)
        self.combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.combo.setToolTip("Selecione a câmera USB externa")
        self.open_button = QPushButton("Abrir câmera")
        self.open_button.setObjectName("open")
        self.open_button.setEnabled(False)
        self.combo.currentIndexChanged.connect(self._selection_changed)
        self.open_button.clicked.connect(self._open_selected)
        refresh = QPushButton("Atualizar câmeras")
        refresh.clicked.connect(self.refresh)
        exit_button = QPushButton("Sair")
        exit_button.clicked.connect(self.close)
        for widget in (self.combo, self.open_button, refresh, exit_button):
            header.addWidget(widget)
        layout.addLayout(header)

        tools = QHBoxLayout()
        self.config_button = QPushButton("Configurações da câmera")
        self.config_button.clicked.connect(self._configure)
        self.rotate_left = QPushButton("Girar −90°")
        self.rotate_left.clicked.connect(lambda: self._rotate(-90))
        self.rotate_right = QPushButton("Girar +90°")
        self.rotate_right.clicked.connect(lambda: self._rotate(90))
        self.roi_button = QPushButton("Selecionar recorte")
        self.roi_button.clicked.connect(self._select_roi)
        self.reset_button = QPushButton("Imagem inteira")
        self.reset_button.clicked.connect(self._reset_roi)
        self.photo_button = QPushButton("Tirar foto")
        self.photo_button.setObjectName("open")
        self.photo_button.clicked.connect(self._take_photo)
        self._camera_buttons = (self.config_button, self.rotate_left, self.rotate_right,
                                self.roi_button, self.reset_button, self.photo_button)
        for button in self._camera_buttons:
            button.setEnabled(False)
            tools.addWidget(button)
        self.annotation_button = QPushButton("Treinamento de segmentos")
        self.annotation_button.clicked.connect(self._open_annotations)
        tools.addWidget(self.annotation_button)
        tools.addStretch()
        layout.addLayout(tools)

        viewport = QWidget()
        self.stack = QStackedLayout(viewport)
        self.stack.setContentsMargins(0, 0, 0, 0)
        self.video = LivePreview()
        self.video.roi_selected.connect(self._apply_roi)
        self.video.selection_cancelled.connect(self._cancel_roi)
        self.video.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.placeholder = QLabel("PROCURANDO CÂMERA USB…")
        self.placeholder.setObjectName("placeholder")
        self.placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.placeholder.setWordWrap(True)
        self.stack.addWidget(self.video)
        self.stack.addWidget(self.placeholder)
        self.stack.setCurrentWidget(self.placeholder)
        self.camera_heading = QLabel("CÂMERA AO VIVO")
        self.camera_heading.setStyleSheet("font-weight:700;color:#cbd5e1")
        camera_panel = QVBoxLayout()
        camera_panel.addWidget(self.camera_heading)
        camera_panel.addWidget(viewport, 1)
        self.defect_detail_label = QLabel()
        self.defect_detail_label.setWordWrap(True)
        self.defect_detail_label.hide()
        camera_panel.addWidget(self.defect_detail_label)
        self.segment_view=SegmentViewPanel()
        camera_panel.addWidget(self.segment_view)
        self.neural_panel = NeuralResultPanel(self.experts.initial_check)
        self.neural_panel.setMinimumWidth(300)
        self.neural_panel.clear_reading("AGUARDANDO CÂMERA")
        workspace = QHBoxLayout()
        workspace.setSpacing(16)
        workspace.addLayout(camera_panel, 3)
        workspace.addWidget(self.neural_panel, 2)
        layout.addLayout(workspace, 1)

        footer = QHBoxLayout()
        self.status = QLabel("Inicializando…")
        self.status.setObjectName("status")
        self.details = QLabel("ESC / F11 — tela cheia")
        self.details.setObjectName("details")
        footer.addWidget(self.status, 1)
        footer.addWidget(self.details)
        layout.addLayout(footer)

        self.camera = CameraSession(self)
        self.video.camera = self.camera
        self.neural_live = NeuralLiveController(self.experts, self._neural_snapshot,
                                                self.neural_panel, self)
        self.defect_detail = DefectDetailController(self)
        self.defect_detail.ready.connect(self._show_defect_detail)
        self.neural_live.frozen_frame_changed.connect(self._set_frozen_frame)
        self.neural_live.segment_view_changed.connect(self.segment_view.set_reading)
        self.camera.frame_changed.connect(self.video.update)
        self.camera.devices_changed.connect(self.refresh)
        self.camera.status_changed.connect(self._show_status)
        self.camera.frame_ready.connect(self._show_frame)
        self._timeout = QTimer(self)
        self._timeout.setSingleShot(True)
        self._timeout.setInterval(10000)
        self._timeout.timeout.connect(self._no_frame)
        self._shortcuts = []
        for key in ("Esc", "F11"):
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.activated.connect(self._toggle_fullscreen)
            self._shortcuts.append(shortcut)
        restart = QShortcut(QKeySequence("F2"), self)
        restart.activated.connect(self._resume_neural)
        self._shortcuts.append(restart)
        QTimer.singleShot(0, self.refresh)

    def _open_annotations(self):
        root = Path(__file__).resolve().parents[1]
        started, _ = QProcess.startDetached(sys.executable,
            ["-m", "odin_display.segment_annotation_dialog"], str(root))
        if not started:
            QMessageBox.warning(self,"Treinamento de segmentos",
                                "Não foi possível abrir a interface offline.")

    def refresh(self):
        if self._closing:
            return
        devices = self.camera.devices()
        self._listed = candidates(devices)
        active = self.camera.active_id
        if active and not any(d.id == active for d in self._listed):
            self.neural_live.pause("AGUARDANDO CÂMERA")
            self.camera.close()
            self._timeout.stop()
            active = None
            self._cancel_roi()
        saved = str(self._settings.value("camera/preferred_id", "") or "")
        target = None
        if not active:
            target = choose(devices, saved, self._desktop)
        selection = active or (target.id if target else None)
        self.combo.blockSignals(True)
        self.combo.clear()
        self.combo.addItem("Selecionar câmera USB", None)
        for device in self._listed:
            self.combo.addItem(f"{device.name} — {classify(device).value}", device.id)
        index = self.combo.findData(selection) if selection else 0
        self.combo.setCurrentIndex(max(0, index))
        self.combo.blockSignals(False)
        self._selection_changed()
        if active:
            return
        if target:
            self._start(target.id)
        elif self._listed:
            self._show_status("Selecione a câmera USB externa e clique em Abrir câmera.")
        else:
            self._show_status("Aguardando câmera USB externa. Conecte o dispositivo.")

    def _set_frozen_frame(self, image):
        self.video.set_frozen_frame(image)
        self.defect_detail.request(image)
        frozen = self.video.is_frozen
        self.camera_heading.setText("IMAGEM CONGELADA — NG" if frozen else "CÂMERA AO VIVO")
        for button in self._camera_buttons:
            button.setEnabled(not frozen and bool(self.camera.active_id))
        self._selection_changed()
        if frozen:
            self.stack.setCurrentWidget(self.video)

    def _show_defect_detail(self, detail):
        self.video.set_defect_detail(detail)
        if detail is None or not self.video.is_frozen:
            self.defect_detail_label.hide()
            return
        self.segment_view.apply_diagnostic(detail)
        text = detail.message
        if detail.reference_count:
            text += f"\nReferências OK utilizáveis: {detail.reference_count}"
        if detail.distance is not None:
            text += f" | Divergência de estados mínima: {detail.distance:.1%}"
        if detail.reference:
            text += f"\nReferência mais próxima: {detail.reference}"
        if detail.regions:
            missing = ", ".join(r.segment for r in detail.regions if r.kind == "missing")
            extra = ", ".join(r.segment for r in detail.regions if r.kind == "extra")
            if missing:
                text += "\nAMARELO — deveria estar aceso: " + missing
            if extra:
                text += "\nVERMELHO — deveria estar apagado: " + extra
        self.defect_detail_label.setText(text)
        self.defect_detail_label.show()

    def _selection_changed(self):
        device_id = self.combo.currentData()
        self.open_button.setEnabled(bool(device_id) and
            (not self.video.is_frozen or device_id == self._profile_id))

    def _open_selected(self):
        device_id = self.combo.currentData()
        if not device_id or not any(d.id == device_id for d in self._listed):
            return
        self._settings.setValue("camera/preferred_id", device_id)
        self._start(device_id)

    def _start(self, device_id):
        if self.video.is_frozen and device_id != self._profile_id:
            return
        if self.camera.active_id == device_id:
            return
        self.neural_live.pause("AGUARDANDO CÂMERA")
        self._load_profile(device_id)
        self._timeout.start()
        if not self.camera.open(device_id, self._format, self._focus, self._focus_target()):
            self._timeout.stop()

    def _show_status(self, message):
        self._cancel_roi()
        for button in self._camera_buttons:
            button.setEnabled(False)
        self.neural_live.pause("AGUARDANDO CÂMERA")
        self.status.setText(message)
        self.placeholder.setText(message)
        self.stack.setCurrentWidget(self.video if self.video.is_frozen else self.placeholder)
        self.details.setText("ESC / F11 — tela cheia")
        if not self.camera.active_id:
            self._timeout.stop()

    def _show_frame(self, width, height, elapsed):
        self._timeout.stop()
        previous_size = self._roi_size
        self._roi_size = (width, height)
        if previous_size is not None and previous_size != self._roi_size:
            self._update_focus_target()
        self._format = self.camera.requested_format
        self._save_profile()
        for button in self._camera_buttons:
            button.setEnabled(not self.video.is_frozen)
        if self.video.selecting:
            self.photo_button.setEnabled(False)
            self.neural_live.pause("AJUSTANDO RECORTE")
        elif not self._camera_dialog_open:
            self.neural_live.start()
        self.stack.setCurrentWidget(self.video)
        current = next((d for d in self._listed if d.id == self.camera.active_id), None)
        self.status.setText("CÂMERA ATIVA  •  " + (current.name if current else ""))
        timing = f"  |  abertura: {elapsed:.0f} ms" if elapsed >= 0 else ""
        self.details.setText(f"{width} × {height}{timing}  |  {self.camera.focus_description}  |  ESC / F11")

    def _no_frame(self):
        self.camera.close()
        self._show_status("Sem imagem da câmera. Verifique a conexão e tente abrir novamente.")

    def _toggle_fullscreen(self):
        if self.video.selecting:
            self._cancel_roi()
            return
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    def closeEvent(self, event):
        self._closing = True
        self.neural_live.close()
        self.defect_detail.close()
        self._timeout.stop()
        self.camera.close()
        super().closeEvent(event)

    def _profile_key(self):
        return "camera/profiles/" + hashlib.sha256(self._profile_id.encode("utf-8")).hexdigest()

    def _load_profile(self, device_id):
        self._profile_id = device_id
        self.video.end_selection()
        try:
            values = json.loads(str(self._settings.value(self._profile_key(), "{}")))
            rotation = int(values.get("rotation", 0))
            self.video.rotation = rotation if rotation in (0, 90, 180, 270) else 0
            self.video.roi = normalize_roi(values.get("roi", FULL_ROI))
            size = values.get("size")
            self._roi_size = tuple(size) if isinstance(size, list) and len(size) == 2 else None
            self._format = str(values.get("format", ""))
            self._focus = normalize_focus(values.get("focus"))
        except (ValueError, TypeError, AttributeError):
            self.video.rotation, self.video.roi = 0, FULL_ROI
            self._roi_size, self._format = None, ""
            self._focus = normalize_focus(None)

    def _save_profile(self):
        if self._profile_id:
            self._settings.setValue(self._profile_key(), json.dumps({
                "rotation": self.video.rotation, "roi": self.video.roi,
                "size": self._roi_size, "format": self._format, "focus": self._focus,
            }))

    def _focus_target(self):
        return focus_target(self.video.roi, self.video.rotation)

    def _update_focus_target(self):
        self.camera.set_focus_target(self._focus_target())
        if self.camera.active_id and self._roi_size:
            width,height = self._roi_size
            self.details.setText(f"{width} × {height}  |  {self.camera.focus_description}  |  ESC / F11")

    def _rotate(self, degrees):
        if self.video.is_frozen:
            return
        self._cancel_roi()
        self.video.rotation = (self.video.rotation + degrees) % 360
        self.video.roi = FULL_ROI
        self._update_focus_target()
        self._save_profile()
        self.video.update()
        self._resume_neural()
        self.status.setText(f"Rotação {self.video.rotation}° | Recorte redefinido")

    def _select_roi(self):
        if self.video.is_frozen:
            return
        if self.video.selecting:
            self._cancel_roi()
            return
        self.video.begin_selection()
        self.roi_button.setText("Cancelar recorte")
        self.photo_button.setEnabled(False)
        self.neural_live.pause("AJUSTANDO RECORTE")
        self.status.setText("Arraste o retângulo na imagem inteira. ESC ou botão direito cancela.")

    def _cancel_roi(self):
        if self.video.selecting:
            self.video.end_selection()
            self.roi_button.setText("Selecionar recorte")
            active = bool(self.camera.active_id)
            self.photo_button.setEnabled(active)
            self._resume_neural()
            self.status.setText("Seleção de recorte encerrada")

    def _apply_roi(self, roi):
        self.video.roi = normalize_roi(roi)
        self._update_focus_target()
        self._cancel_roi()
        self._save_profile()
        self._resume_neural()
        self.status.setText("Recorte salvo | Exibindo área de análise")

    def _reset_roi(self):
        if self.video.is_frozen:
            return
        self._cancel_roi()
        self.video.roi = FULL_ROI
        self._update_focus_target()
        self._save_profile()
        self.video.update()
        self._resume_neural()

    def _resume_neural(self):
        if self._capture_geometry() is not None and not self._camera_dialog_open:
            self.neural_live.start(after_token=self.camera.frame_id)
        else:
            self.neural_live.pause("AGUARDANDO CÂMERA")

    def _configure(self):
        if self.video.is_frozen or not self.camera.active_id:
            return
        device_id = self.camera.active_id
        pending = []
        self._camera_dialog_open = True
        self.neural_live.pause("AJUSTANDO CÂMERA")
        dialog = None
        try:
            dialog = CameraSettingsDialog(self.camera, pending.append, self._focus,
                                          self.video.rotation, self.video.roi, self)
            dialog.exec()
            if self.camera.active_id != device_id:
                return
            if dialog.changed:
                self._focus = dialog.focus
                self._save_profile()
                self._update_focus_target()
            if pending:
                self._apply_format(pending[-1])
        finally:
            if dialog is not None:
                dialog.deleteLater()
            self._camera_dialog_open = False
            self._resume_neural()

    def _apply_format(self, key):
        device_id = self.camera.active_id
        if not device_id or key == self.camera.requested_format:
            return
        self._format = key
        self._roi_size = None
        self._cancel_roi()
        self.neural_live.pause("AGUARDANDO NOVO FORMATO")
        self.camera.close()
        self._timeout.start()
        if not self.camera.open(device_id, key, self._focus, self._focus_target()):
            self._timeout.stop()

    def _take_photo(self):
        if self.video.selecting or self.video.is_frozen:
            return
        original = self.camera.latest_image(max_age=1.0)
        if original is None:
            QMessageBox.warning(self, "Captura", "Não há frame recente da câmera.")
            return
        # Freeze both images from precisely the same frame before any dialog.
        cropped = judgment_image(original, self.video.rotation, self.video.roi)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        default = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.PicturesLocation)
        self._camera_dialog_open = True
        self.neural_live.pause("SALVANDO FOTOGRAFIA")
        try:
            folder = QFileDialog.getExistingDirectory(self, "Salvar fotografia e original", default)
        finally:
            self._camera_dialog_open = False
            self._resume_neural()
        if not folder:
            return
        base = Path(folder) / ("ODIN_" + stamp)
        full_path = base.with_name(base.name + "_ORIGINAL.png")
        roi_path = base.with_name(base.name + "_RECORTE.png")
        if not original.save(str(full_path), "PNG"):
            QMessageBox.warning(self, "Captura", "Falha ao salvar a imagem original.")
            return
        if not cropped.save(str(roi_path), "PNG"):
            QMessageBox.warning(self, "Captura", f"Original salvo em {full_path}; falha ao salvar o recorte.")
            return
        self.status.setText(f"Foto salva: {roi_path.name} + original")

    def _capture_geometry(self):
        """Camera-only identity; no calibration or recipe lookup."""
        if self._closing or self._camera_dialog_open or not self.camera.active_id or self._roi_size is None or self.video.selecting:
            return None
        return (self.camera.active_id, self._roi_size, self.camera.requested_format,
                self.video.rotation, tuple(self.video.roi))

    def _neural_snapshot(self):
        if self._capture_geometry() is None:
            return None
        image = self.camera.latest_image(max_age=.5)
        if image is None:
            return None
        return (self.camera.frame_id, judgment_image(image, self.video.rotation, self.video.roi),
                self.camera.frame_received_at)
