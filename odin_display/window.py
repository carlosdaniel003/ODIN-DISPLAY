"""Full-screen operator interface and composition."""
from PyQt6.QtCore import QSettings, Qt, QTimer, QSize
from PyQt6.QtGui import QKeySequence, QShortcut
from datetime import datetime
from pathlib import Path
import hashlib
import json

from PyQt6.QtCore import QStandardPaths
from PyQt6.QtWidgets import QFileDialog, QMessageBox, QInputDialog
from .preview import LivePreview
from .display_diagram import DisplayDiagram
from .camera_settings import CameraSettingsDialog
from .focus_policy import normalize_focus, focus_target
from .view_geometry import FULL_ROI, normalize_roi, judgment_image, pixel_roi
from .checks import new_plan
from .check_editor import CheckEditor
from .recipe_store import RecipeStore, structure_signature
from .inspection_panel import InspectionPanel
from .fixture_dialog import FixtureDialog
from .fixture_model import FixtureModel,presence_config
from .fixture_reader import split_fixture_frame
from .fixture_store import FixtureStore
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
        self.fixture_button = QPushButton("Configurar suporte")
        self.fixture_button.clicked.connect(self._configure_fixture)
        self.fixture_button.setEnabled(False)
        tools.addWidget(self.fixture_button)
        self._camera_buttons += (self.fixture_button,)
        tools.addStretch()
        layout.addLayout(tools)
        neural_tools = QHBoxLayout()
        self.neural_button = QPushButton("Teste neural HI")
        self.neural_button.setToolTip("Teste experimental independente do julgamento")
        self.neural_button.clicked.connect(self._open_neural_test)
        self.neural_button.setEnabled(False)
        self._camera_buttons += (self.neural_button,)
        neural_tools.addWidget(self.neural_button)
        neural_tools.addStretch()
        layout.addLayout(neural_tools)

        self.inspection_banner = QLabel()
        self.inspection_banner.setTextFormat(Qt.TextFormat.PlainText)
        self.inspection_banner.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.inspection_banner.setWordWrap(True)
        self.inspection_banner.hide()
        layout.addWidget(self.inspection_banner)
        self.inspection_caption = QLabel()
        self.inspection_caption.setTextFormat(Qt.TextFormat.PlainText)
        self.inspection_caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.inspection_caption.setWordWrap(True)
        self.inspection_caption.setStyleSheet("color:#cbd5e1;font-size:13px;")
        self.inspection_caption.hide()
        layout.addWidget(self.inspection_caption)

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
        comparison = QHBoxLayout()
        comparison.setSpacing(12)
        camera_panel = QVBoxLayout()
        self.camera_heading = QLabel("CÂMERA AO VIVO")
        self.camera_heading.setStyleSheet("font-weight:700;color:#cbd5e1")
        camera_panel.addWidget(self.camera_heading)
        camera_panel.addWidget(viewport,1)
        comparison.addLayout(camera_panel,1)
        digital_panel = QVBoxLayout()
        digital_heading = QLabel("DISPLAY DIGITAL | SEGMENTOS ANALISADOS")
        digital_heading.setStyleSheet("font-weight:700;color:#cbd5e1")
        digital_panel.addWidget(digital_heading)
        self.display_diagram = DisplayDiagram()
        digital_panel.addWidget(self.display_diagram,1)
        legend = QLabel('<span style="color:#22c55e">ACESO</span> &nbsp; '
                        '<span style="color:#ef4444">APAGADO</span> &nbsp; '
                        '<span style="color:#fb923c">INCERTO / DIVERGENTE</span> &nbsp; '
                        '<span style="color:#ff1744">NG (contorno branco)</span> &nbsp; <span style="color:#94a3b8">SEM LEITURA</span>')
        legend.setWordWrap(True)
        legend.setAlignment(Qt.AlignmentFlag.AlignCenter)
        digital_panel.addWidget(legend)
        comparison.addLayout(digital_panel,1)
        layout.addLayout(comparison,1)
        self.inspection = InspectionPanel(self._load_inspection_data, self._inspection_snapshot, self._inspection_key,
                                          debug_context=self._debug_context)
        self.inspection.running_changed.connect(self._inspection_lock)
        self.inspection.fixture_mode_changed.connect(self._fixture_mode_changed)
        self.inspection.visual_changed.connect(self._show_inspection_visual)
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
        self.open_button.setEnabled(bool(self.combo.currentData()) and not (hasattr(self, "inspection") and self.inspection.busy))

    def _open_selected(self):
        if self.inspection.busy:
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
        self.display_diagram.set_layout((),message="Aguardando câmera.")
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
        self.display_diagram.set_layout((),message="Aguardando câmera.")
        self.details.setText("ESC / F11 — tela cheia")
        if not self.camera.active_id:
            self._timeout.stop()

    def _show_frame(self, width, height, elapsed):
        self._timeout.stop()
        previous_size = self._roi_size
        self._roi_size = (width, height)
        if previous_size is not None and previous_size != self._roi_size:
            self.inspection.cancel()
            self.inspection.clear_result()
            self._update_focus_target()
        self._format = self.camera.requested_format
        self._save_profile()
        for button in self._camera_buttons:
            button.setEnabled(not self.inspection.busy)
        self.check_button.setEnabled(not self.inspection.busy)
        self.inspection.set_available(True)
        if not self.inspection.busy:
            self._load_fixture()
        self.stack.setCurrentWidget(self.video)
        if not self.inspection.running and self.inspection.sequence is None:
            self._refresh_display_layout()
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
        self.inspection.set_available(False)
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
        self._refresh_display_layout()
        self.status.setText(f"Rotação {self.video.rotation}° | Recorte redefinido")

    def _select_roi(self):
        if self.video.selecting:
            self._cancel_roi()
            return
        self.video.begin_selection()
        self.display_diagram.set_layout((),message="Ajustando recorte.")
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
            self._refresh_display_layout()
            self.status.setText("Seleção de recorte encerrada")

    def _apply_roi(self, roi):
        self.inspection.clear_result()
        self.video.roi = normalize_roi(roi)
        self._update_focus_target()
        self._cancel_roi()
        self._save_profile()
        self._refresh_display_layout()
        self.status.setText("Recorte salvo | Exibindo área de julgamento")

    def _reset_roi(self):
        self.inspection.clear_result()
        self._cancel_roi()
        self.video.roi = FULL_ROI
        self._update_focus_target()
        self._save_profile()
        self.video.update()
        self._refresh_display_layout()

    def _configure(self):
        if not self.camera.active_id or self.inspection.busy:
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
            try:
                key=self._inspection_key()
                if key:
                    self._fixture_store(key).invalidate()
            except (OSError,ValueError,TypeError,KeyError) as exc:
                QMessageBox.warning(self,"Suporte",f"Falha ao invalidar suporte: {exc}. Não use ciclo automático até recalibrar.")
            self.inspection.configure_fixture(None,None,None,self._settings.value("fixture/enabled",False,type=bool),error="Foco/exposição alterados; recalibre o suporte.")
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
        self.inspection.clear_result()
        self.display_diagram.set_layout((),message="Aguardando novo formato.")
        self.camera.close()
        self._timeout.start()
        if not self.camera.open(device_id, key, self._focus, self._focus_target()):
            self._timeout.stop()

    def _open_neural_test(self):
        if self.inspection.busy or self.video.selecting or not self.camera.active_id:
            return
        # Lazy import: optional PyTorch is not required for ordinary startup.
        try:
            from .neural_inference import HiPredictor
            from .neural_test_dialog import NeuralTestDialog
            predictor = HiPredictor()
        except Exception as exc:
            QMessageBox.warning(self, "Teste neural HI", str(exc))
            return
        geometry = (self.camera.active_id, self.video.rotation, tuple(self.video.roi))

        def snapshot():
            if (self._closing or self.inspection.busy or self.video.selecting
                    or geometry != (self.camera.active_id, self.video.rotation, tuple(self.video.roi))):
                return None
            return self._inspection_snapshot()

        dialog = NeuralTestDialog(snapshot, predictor, self)
        try:
            dialog.exec()
        finally:
            dialog.timer.stop()
            dialog.deleteLater()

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

    def _recipe_store(self):
        root = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
        if not root:
            raise OSError("Diretório local da aplicação indisponível.")
        return RecipeStore(Path(root))

    def _recipe_geometry(self):
        return {"size": self._roi_size, "rotation": self.video.rotation,
                "roi": list(self.video.roi), "format": self.camera.requested_format}

    def _legacy_recipes(self, store):
        keys = [k for k in self._settings.allKeys() if k.startswith("inspection/")]
        return store.legacy_candidates({k:self._settings.value(k) for k in keys})

    def _load_check_data(self, include_images=False, interactive=False):
        key = self._inspection_key()
        if not key:
            raise ValueError("Aguarde a geometria da câmera.")
        store = self._recipe_store()
        plan,images,mismatch = store.load(key,include_images)
        if plan is not None:
            return plan,images,mismatch
        candidates,errors = self._legacy_recipes(store)
        if candidates:
            signatures = {structure_signature(c[1]) for c in candidates}
            if len(signatures) == 1:
                chosen = next((c for c in candidates if c[0] == key),candidates[0])
            elif not interactive:
                raise ValueError("Há receitas antigas diferentes. Abra Configurar CHECKS para recuperar uma.")
            else:
                labels = [f"{i+1} | {len(c[1]['masks'])} máscaras | "
                          + ", ".join(x["name"] for x in c[1]["checks"])
                          + (" | geometria atual" if c[0] == key else " | outro perfil")
                          for i,c in enumerate(candidates)]
                label,ok = QInputDialog.getItem(self,"Recuperar configuração",
                    "Escolha a receita anterior. Os outros arquivos serão preservados.",labels,0,False)
                if not ok:
                    return None,{},False
                chosen = candidates[labels.index(label)]
            store.migrate(chosen,key,self._recipe_geometry())
            return store.load(key,include_images)
        if errors:
            raise ValueError("Arquivos anteriores ilegíveis; recuperação manual necessária.")
        return new_plan(),{},False

    def _load_inspection_data(self):
        plan,images,mismatch = self._load_check_data(include_images=True)
        if mismatch:
            raise ValueError("Geometria alterada. Abra Configurar CHECKS, confira o alinhamento e recapture referências.")
        return plan,images

    def _fixture_mode_changed(self,enabled):
        self._settings.setValue("fixture/enabled",bool(enabled))
        self._settings.sync()
        self._inspection_lock(self.inspection.busy)

    def _fixture_store(self,key):
        root=QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
        if not root:
            raise OSError("Diretório local do suporte indisponível.")
        return FixtureStore(Path(root),key)

    def _fixture_snapshot(self):
        image=self.camera.latest_image(max_age=.5)
        if image is None or self._inspection_key() is None:
            return None
        token=self.camera.frame_id
        full,crop=split_fixture_frame(image,self.video.rotation,self.video.roi)
        return token,full,crop

    def _load_fixture(self):
        key=self._inspection_key()
        error=""
        try:
            record=self._fixture_store(key).load()
            config=presence_config(record.get("active"),self.video.roi)
            model=FixtureModel(config)
        except (OSError,ValueError,TypeError,KeyError) as exc:
            model=None
            error=str(exc)
        enabled=self._settings.value("fixture/enabled",False,type=bool)
        self.inspection.configure_fixture(model,key,self._fixture_snapshot,enabled,error=error)

    def _configure_fixture(self):
        if self.inspection.busy:
            return
        key=self._inspection_key()
        frame=self._fixture_snapshot()
        if key is None or frame is None:
            QMessageBox.warning(self,"Suporte","Aguarde um frame recente.")
            return
        roi=tuple(self.video.roi)
        try:
            store=self._fixture_store(key)
            record=store.load()
        except (OSError,ValueError,TypeError,KeyError) as exc:
            QMessageBox.warning(self,"Suporte",str(exc))
            return
        def snapshot():
            current=self._fixture_snapshot() if key==self._inspection_key() else None
            return current[1] if current else None
        def save_draft(config):
            if key!=self._inspection_key():
                raise ValueError("Geometria mudou; referência não salva.")
            store.save_draft(config)
        dialog=FixtureDialog(snapshot,frame[1],roi,record.get("draft") or record.get("active"),self,save_draft=save_draft)
        if dialog.exec()!=dialog.DialogCode.Accepted:
            return
        if key!=self._inspection_key():
            QMessageBox.warning(self,"Suporte","Geometria alterada. Calibração não ativada.")
            return
        try:
            model=FixtureModel(dialog.config)
            store.commit(dialog.config)
        except (OSError,ValueError,TypeError,KeyError) as exc:
            QMessageBox.warning(self,"Suporte",f"Não foi possível salvar a calibração ativa: {exc}")
            return
        self._settings.setValue("fixture/enabled",False)
        self._settings.sync()
        self.inspection.configure_fixture(model,key,self._fixture_snapshot,False)
        self.status.setText("SUPORTE CONFIGURADO E SALVO — marque Ciclo automático.")

    def _inspection_snapshot(self):
        image = self.camera.latest_image(max_age=.5)
        if image is None or self._inspection_key() is None:
            return None
        return self.camera.frame_id, judgment_image(image,self.video.rotation,self.video.roi)

    def _configure_checks(self):
        if self.inspection.busy:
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
            plan, images, mismatch = self._load_check_data(include_images=True,interactive=True)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            answer = QMessageBox.question(self,"Recuperação de CHECKS",
                f"Não foi possível carregar a receita: {exc}. Os arquivos existentes estão preservados. "
                "Deseja abrir um editor de recuperação para importar um debug anterior?")
            if answer != QMessageBox.StandardButton.Yes:
                return
            plan,images,mismatch = new_plan(),{},True
            recovering = True
        else:
            recovering = False
        if plan is None:
            return
        if mismatch and not recovering:
            answer = QMessageBox.question(self,"Geometria diferente",
                "A receita permanente foi recuperada. As máscaras e estados foram preservados. "
                "Confira o alinhamento na prévia antes de recapturar as referências. "
                "Se o recorte estiver diferente, feche e restaure o enquadramento primeiro. Abrir editor?")
            if answer != QMessageBox.StandardButton.Yes:
                return
        editor = CheckEditor(plan,snapshot,frame[1],self,images=images,debug_context=self._debug_context(),geometry_changed=mismatch)
        if editor.exec() == editor.DialogCode.Accepted:
            if recovering and not editor.imported_recipe:
                QMessageBox.warning(self,"Recuperação","Importe um debug válido antes de substituir uma receita ilegível. Arquivos preservados.")
                return
            if key != self._inspection_key():
                QMessageBox.warning(self,"CHECKS","Geometria alterada; configuração não salva.")
                return
            try:
                if mismatch or editor.imported_recipe:
                    answer = QMessageBox.question(self,"Confirmar alinhamento",
                        "Confirma que as máscaras estão corretamente posicionadas sobre os segmentos no recorte atual? "
                        "A receita anterior será mantida em backup.")
                    if answer != QMessageBox.StandardButton.Yes:
                        return
                self._recipe_store().save(editor.plan, editor.images,key,self._recipe_geometry())
            except (OSError, ValueError, KeyError, TypeError) as exc:
                QMessageBox.warning(self, "CHECKS", f"Falha ao salvar ({type(exc).__name__}); configuração anterior preservada.")
                return
            self.inspection.clear_result()
            self._load_fixture()
            self._refresh_display_layout()
            self.status.setText("Configuração CHECKS salva localmente.")

    def _invalidate_calibration(self):
        key = self._inspection_key()
        if key is None:
            return
        try:
            # Migrate first if necessary. Never erase permanent structure.
            plan,_,mismatch = self._load_check_data(include_images=False)
            if plan is not None and (plan["masks"] or plan["checks"]):
                self._recipe_store().invalidate(key)
                self.inspection.clear_result()
                self.inspection.refresh_recipe_status()
                self.status.setText("Foco/exposição alterados; máscaras e CHECKS preservados. Recalibre as referências.")
        except (OSError, ValueError, KeyError, TypeError) as exc:
            self.inspection.set_available(False)
            QMessageBox.warning(self, "CHECKS", f"Falha ao invalidar calibração: {exc}. Dados preservados. Não inicie inspeção.")

    def _diagram_size(self):
        if not self._roi_size:
            return None
        width,height = self._roi_size
        if self.video.rotation in (90,270):
            width,height = height,width
        return pixel_roi(QSize(width,height),self.video.roi).size()

    def _refresh_display_layout(self):
        """Read the stored structure only on configuration/geometry events."""
        key = self._inspection_key()
        self.inspection.refresh_recipe_status()
        if not self.inspection.busy and self.inspection.fixture_key != key:
            if key:
                self._load_fixture()
            else:
                self.inspection.configure_fixture(None,None,None,self._settings.value("fixture/enabled",False,type=bool))
        if not key:
            self.display_diagram.set_layout((),message="Aguardando geometria da câmera.")
            return
        try:
            plan,_,mismatch = self._recipe_store().load(key,False)
            message = ("Geometria alterada — confira as máscaras no editor."
                       if mismatch else "")
            self.display_diagram.set_layout((plan or {}).get("masks",()),self._diagram_size(),message)
        except (OSError, ValueError, KeyError, TypeError):
            self.display_diagram.set_layout((),message="Abra Configurar CHECKS para recuperar a receita.")

    def _show_inspection_visual(self,view,image):
        # Live camera remains clean and independent of the sampled schematic.
        # Retain the explicitly frozen final evidence only after a verdict.
        frozen = bool(view is not None and image is not None
                      and self.inspection.sequence is not None
                      and self.inspection.sequence.status in ("OK","NG"))
        failures = tuple(m for m in view.masks if m.failed) if frozen else ()
        self.video.set_review_frame(image if frozen else None,failures)
        self.camera_heading.setText("CÂMERA | ÚLTIMO FRAME JULGADO" if frozen else "CÂMERA AO VIVO")
        self.display_diagram.set_readings(view.masks if view else (),image.size() if image is not None else None)
        self.inspection_banner.setVisible(view is not None)
        self.inspection_caption.setVisible(view is not None)
        if view is None:
            self.inspection_banner.clear()
            self.inspection_caption.clear()
            return
        colors = {"ok":("#123526","#86efac"),"ng":("#401d25","#fda4af"),
                  "active":("#10334a","#7dd3fc"),"neutral":("#17263a","#fbbf24")}
        bg,fg = colors[view.tone]
        style = f"background:{bg};color:{fg};font-size:21px;font-weight:700;padding:6px;border-radius:6px;"
        if self.inspection_banner.styleSheet() != style:
            self.inspection_banner.setStyleSheet(style)
        self.inspection_banner.setText(view.headline)
        self.inspection_caption.setText(view.caption)

    def _inspection_lock(self, running):
        running = self.inspection.busy
        active = bool(self.camera.active_id) and not self.video.selecting
        for button in self._camera_buttons:
            button.setEnabled(active and not running)
        self.check_button.setEnabled(active and not running)
        self.combo.setEnabled(not running)
        self._selection_changed()
