"""Full-screen operator interface and composition."""
from PyQt6.QtCore import QSettings, Qt, QTimer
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
from .checks import new_plan
from .check_editor import CheckEditor
from .reference_store import ReferenceStore
from .inspection_panel import InspectionPanel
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
        self._profile_id = None
        self._roi_size = None
        self._format = ""
        self._focus = normalize_focus(None)

        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(24, 18, 24, 16)
        layout.setSpacing(12)

        header = QHBoxLayout()
        brand_box = QVBoxLayout()
        brand = QLabel("ODIN  |  DISPLAY")
        brand.setObjectName("brand")
        subtitle = QLabel("VISÃO COMPUTACIONAL  /  CÂMERA AO VIVO")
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
        refresh = QPushButton("Atualizar")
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
        self.check_button = QPushButton("Configurar CHECKS")
        self.check_button.clicked.connect(self._configure_checks)
        self.check_button.setEnabled(False)
        tools.addWidget(self.check_button)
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
        layout.addWidget(viewport, 1)
        self.inspection = InspectionPanel(self._load_inspection_data, self._inspection_snapshot, self._inspection_key,
                                          debug_context=self._debug_context)
        self.inspection.running_changed.connect(self._inspection_lock)
        layout.addWidget(self.inspection)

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
        QTimer.singleShot(0, self.refresh)

    def refresh(self):
        if self._closing:
            return
        devices = self.camera.devices()
        self._listed = candidates(devices)
        active = self.camera.active_id
        if active and not any(d.id == active for d in self._listed):
            self.inspection.set_available(False)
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

    def _selection_changed(self):
        self.open_button.setEnabled(bool(self.combo.currentData()) and not (hasattr(self, "inspection") and self.inspection.running))

    def _open_selected(self):
        if self.inspection.running:
            return
        device_id = self.combo.currentData()
        if not device_id or not any(d.id == device_id for d in self._listed):
            return
        self._settings.setValue("camera/preferred_id", device_id)
        self._start(device_id)

    def _start(self, device_id):
        if self.camera.active_id == device_id:
            return
        self.inspection.clear_result()
        self._load_profile(device_id)
        self._timeout.start()
        if not self.camera.open(device_id, self._format, self._focus, self._focus_target()):
            self._timeout.stop()

    def _show_status(self, message):
        self._cancel_roi()
        self.inspection.set_available(False)
        self.check_button.setEnabled(False)
        for button in self._camera_buttons:
            button.setEnabled(False)
        self.status.setText(message)
        self.placeholder.setText(message)
        self.stack.setCurrentWidget(self.placeholder)
        self.details.setText("ESC / F11 — tela cheia")
        if not self.camera.active_id:
            self._timeout.stop()

    def _show_frame(self, width, height, elapsed):
        self._timeout.stop()
        previous_size = self._roi_size
        self._roi_size = (width, height)
        if previous_size is not None and previous_size != self._roi_size:
            self.inspection.cancel()
            self._reset_roi()
        self._format = self.camera.requested_format
        self._save_profile()
        for button in self._camera_buttons:
            button.setEnabled(not self.inspection.running)
        self.check_button.setEnabled(not self.inspection.running)
        self.inspection.set_available(True)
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
        self.inspection.cancel()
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
        self._cancel_roi()
        self.inspection.clear_result()
        self.video.rotation = (self.video.rotation + degrees) % 360
        self.video.roi = FULL_ROI
        self._update_focus_target()
        self._save_profile()
        self.video.update()
        self.status.setText(f"Rotação {self.video.rotation}° | Recorte redefinido")

    def _select_roi(self):
        if self.video.selecting:
            self._cancel_roi()
            return
        self.video.begin_selection()
        self.check_button.setEnabled(False)
        self.inspection.set_available(False)
        self.roi_button.setText("Cancelar recorte")
        self.photo_button.setEnabled(False)
        self.status.setText("Arraste o retângulo na imagem inteira. ESC ou botão direito cancela.")

    def _cancel_roi(self):
        if self.video.selecting:
            self.video.end_selection()
            self.roi_button.setText("Selecionar recorte")
            self.photo_button.setEnabled(bool(self.camera.active_id))
            self.check_button.setEnabled(bool(self.camera.active_id))
            self.inspection.set_available(bool(self.camera.active_id))
            self.status.setText("Seleção de recorte encerrada")

    def _apply_roi(self, roi):
        self.inspection.clear_result()
        self.video.roi = normalize_roi(roi)
        self._update_focus_target()
        self._cancel_roi()
        self._save_profile()
        self.status.setText("Recorte salvo | Exibindo área de julgamento")

    def _reset_roi(self):
        self.inspection.clear_result()
        self._cancel_roi()
        self.video.roi = FULL_ROI
        self._update_focus_target()
        self._save_profile()
        self.video.update()

    def _configure(self):
        if not self.camera.active_id or self.inspection.running:
            return
        device_id = self.camera.active_id
        pending = []
        dialog = CameraSettingsDialog(self.camera, pending.append, self._focus,
                                      self.video.rotation, self.video.roi, self)
        dialog.exec()
        if self.camera.active_id != device_id:
            dialog.deleteLater()
            return
        if dialog.changed:
            self._focus = dialog.focus
            self._save_profile()
            self._invalidate_calibration()
            self._update_focus_target()
        dialog.deleteLater()
        if pending:
            self._apply_format(pending[-1])

    def _apply_format(self, key):
        device_id = self.camera.active_id
        if not device_id or key == self.camera.requested_format:
            return
        self._format = key
        self._roi_size = None
        self._reset_roi()
        self.camera.close()
        self._timeout.start()
        if not self.camera.open(device_id, key, self._focus, self._focus_target()):
            self._timeout.stop()

    def _take_photo(self):
        if self.video.selecting:
            return
        original = self.camera.latest_image(max_age=1.0)
        if original is None:
            QMessageBox.warning(self, "Captura", "Não há frame recente da câmera.")
            return
        # Freeze both images from precisely the same frame before any dialog.
        cropped = judgment_image(original, self.video.rotation, self.video.roi)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        default = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.PicturesLocation)
        folder = QFileDialog.getExistingDirectory(self, "Salvar fotografia e original", default)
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

    def _inspection_key(self):
        if not self.camera.active_id or self._roi_size is None or self.video.selecting:
            return None
        data = [self.camera.active_id, self._roi_size, self.camera.requested_format,
                self.video.rotation, list(self.video.roi)]
        return "inspection/" + hashlib.sha256(json.dumps(data).encode("utf-8")).hexdigest()

    def _debug_context(self):
        return {"camera_resolution": self._roi_size, "rotation": self.video.rotation,
                "roi": list(self.video.roi), "format": self.camera.requested_format,
                "focus": self.camera.focus_context()}

    def _reference_store(self, key):
        root = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
        if not root:
            raise OSError("Diretório local da aplicação indisponível.")
        return ReferenceStore(Path(root) / "checks" / (key.split("/")[-1] + ".zip"))

    def _load_check_data(self, include_images=False):
        key = self._inspection_key()
        if not key:
            return new_plan(), {}
        plan, images = self._reference_store(key).load(include_images)
        if plan is None:
            # Migrate without deleting old QSettings or inventing historical photos.
            raw = self._settings.value(key, "")
            plan = json.loads(str(raw)) if raw else new_plan()
        if not isinstance(plan,dict) or plan.get("version") != 1 or not isinstance(plan.get("masks"),list) or not isinstance(plan.get("checks"),list):
            raise ValueError("Configuração inválida.")
        return plan, images

    def _load_inspection_data(self):
        return self._load_check_data(include_images=True)

    def _inspection_snapshot(self):
        image = self.camera.latest_image(max_age=.5)
        if image is None or self._inspection_key() is None:
            return None
        return self.camera.frame_id, judgment_image(image,self.video.rotation,self.video.roi)

    def _configure_checks(self):
        if self.inspection.running:
            return
        key = self._inspection_key()
        frame = self._inspection_snapshot()
        if key is None or frame is None:
            QMessageBox.warning(self,"CHECKS","Aguarde um frame recente.")
            return
        def snapshot():
            value = self._inspection_snapshot() if key == self._inspection_key() else None
            return value[1] if value is not None else None
        try:
            plan, images = self._load_check_data(include_images=True)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            QMessageBox.warning(self, "CHECKS", f"Falha ao carregar referências ({type(exc).__name__}). Dados preservados.")
            return
        editor = CheckEditor(plan,snapshot,frame[1],self,images=images,debug_context=self._debug_context())
        if editor.exec() == editor.DialogCode.Accepted:
            if key != self._inspection_key():
                QMessageBox.warning(self,"CHECKS","Geometria alterada; configuração não salva.")
                return
            try:
                self._reference_store(key).save(editor.plan, editor.images)
            except (OSError, ValueError, KeyError, TypeError) as exc:
                QMessageBox.warning(self, "CHECKS", f"Falha ao salvar ({type(exc).__name__}); configuração anterior preservada.")
                return
            self.inspection.clear_result()
            self.status.setText("Configuração CHECKS salva localmente.")

    def _invalidate_calibration(self):
        key = self._inspection_key()
        if key is None:
            return
        try:
            plan, images = self._load_check_data(include_images=True)
            for m in plan["masks"]:
                m["manual"] = {}
            for c in plan["checks"]:
                c["reference"] = {}
                c.pop("reference_image", None)
            plan.pop("board_off", None)
            plan.pop("board_off_image", None)
            if plan["masks"]:
                self._reference_store(key).save(plan, images)
                self.inspection.clear_result()
                self.status.setText("Configurações de câmera revisadas; recalibre os CHECKS.")
        except (OSError, ValueError, KeyError, TypeError):
            self.inspection.set_available(False)
            QMessageBox.warning(self, "CHECKS", "Falha ao invalidar calibração após ajuste de câmera. Não inicie inspeção; corrija o arquivo local.")

    def _inspection_lock(self, running):
        active = bool(self.camera.active_id) and not self.video.selecting
        for button in self._camera_buttons:
            button.setEnabled(active and not running)
        self.check_button.setEnabled(active and not running)
        self.combo.setEnabled(not running)
        self._selection_changed()
