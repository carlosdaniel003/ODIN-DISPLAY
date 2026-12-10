"""Full-screen operator interface and composition."""
from PyQt6.QtCore import QSettings, Qt, QTimer, QPointF, pyqtSignal
from PyQt6.QtGui import QColor, QIcon, QKeySequence, QPainter, QPen, QPixmap, QPolygonF, QShortcut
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
    QBoxLayout, QFrame, QHBoxLayout, QInputDialog, QLabel, QMainWindow, QPushButton,
    QScrollArea, QSizePolicy, QStackedLayout, QVBoxLayout, QWidget,
)

from .camera import CameraSession, desktop_hint
from .camera_policy import candidates, choose, classify


from .ui_theme import STYLE, CYAN, INK, PREVIEW
from .ui_header import OdinMark, CircuitTrace


def rotation_icon():
    pixmap = QPixmap(24, 24)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(QColor(INK), 2, Qt.PenStyle.SolidLine,
                        Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    painter.drawArc(4, 4, 16, 16, 30 * 16, 290 * 16)
    painter.drawPolyline(QPolygonF([QPointF(20, 3), QPointF(20, 8), QPointF(15, 8)]))
    painter.end()
    return QIcon(pixmap)


class MainWindow(QMainWindow):
    startup_camera_ready = pyqtSignal(bool)
    startup_reading_ready = pyqtSignal(bool)

    def __init__(self, *, prepare_camera=False):
        super().__init__()
        self.setWindowTitle("ODIN DISPLAY")
        self.setStyleSheet(STYLE)
        self.resize(1100, 720)
        self._fullscreen_restore_maximized = True
        self._fullscreen_geometry = None
        self._layout_mode = None
        self._settings = QSettings()
        self._desktop = desktop_hint()
        self._listed = []
        self._closing = False
        self._startup_pending = prepare_camera
        self._startup_started = False
        self._startup_reported = False
        self._startup_reading = False
        self._camera_dialog_open = False
        self._profile_id = None
        self._roi_size = None
        self._format = ""
        self._focus = normalize_focus(None)
        self.experts = ExpertRegistry()

        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(8)
        self._root_layout = layout

        header_frame = QFrame()
        header_frame.setObjectName("header")
        header = QHBoxLayout(header_frame)
        header.setContentsMargins(8, 4, 8, 5)
        header.setSpacing(10)
        header.addWidget(OdinMark())
        identity = QVBoxLayout()
        identity.setSpacing(0)
        brand = QLabel(f'ODIN - <span style="color:{CYAN}">DISPLAY</span>')
        brand.setObjectName("brand")
        subtitle = QLabel("OBSERVADOR DIGITAL INTELIGENTE")
        subtitle.setObjectName("subtitle")
        identity.addWidget(brand)
        identity.addWidget(subtitle)
        header.addLayout(identity)
        header.addWidget(CircuitTrace(), 1)
        self.header_mode = QLabel("INSPEÇÃO NEURAL EXPERIMENTAL")
        self.header_mode.setObjectName("subtitle")
        self.header_mode.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.header_mode.setWordWrap(True)
        header.addWidget(self.header_mode)
        layout.addWidget(header_frame)

        toolbar = QFrame()
        toolbar.setObjectName("toolbar")
        tools = QHBoxLayout(toolbar)
        tools.setContentsMargins(8, 5, 8, 5)
        tools.setSpacing(6)
        self.config_button = QPushButton("Configurações da câmera")
        self.config_button.clicked.connect(self._configure)
        self.rotate_button = QPushButton()
        self.rotate_button.setIcon(rotation_icon())
        self.rotate_button.setAccessibleName("Girar imagem 90°")
        self.rotate_button.setToolTip("Girar imagem 90° no sentido horário (redefine o recorte)")
        self.rotate_button.clicked.connect(lambda: self._rotate(90))
        self.photo_button = QPushButton("Tirar foto")
        self.photo_button.setObjectName("open")
        self.photo_button.clicked.connect(self._take_photo)
        self._camera_buttons = (self.rotate_button, self.photo_button)
        self.config_button.setEnabled(True)
        tools.addWidget(self.config_button)
        for button in self._camera_buttons:
            button.setEnabled(False)
            tools.addWidget(button)
        tools.addStretch()
        layout.addWidget(toolbar)

        viewport = QWidget()
        viewport.setMinimumHeight(140)
        viewport.setStyleSheet(f'background:{PREVIEW};')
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
        self.camera_heading.setObjectName("sectionTitle")
        self.camera_panel = QFrame()
        self.camera_panel.setObjectName("cameraPanel")
        camera_panel = QVBoxLayout(self.camera_panel)
        camera_panel.setContentsMargins(9, 7, 9, 8)
        camera_panel.setSpacing(6)
        camera_panel.addWidget(self.camera_heading)
        camera_panel.addWidget(viewport, 1)
        self.defect_detail_label = QLabel()
        self.defect_detail_label.setWordWrap(True)
        self.defect_detail_label.setStyleSheet('background:#14120e;border:1px solid #806924;border-left:3px solid #ffd84d;border-radius:5px;padding:5px;font-size:12px;')
        self.defect_detail_label.hide()
        camera_panel.addWidget(self.defect_detail_label)
        self.segment_view=SegmentViewPanel()
        camera_panel.addWidget(self.segment_view)
        self.neural_panel = NeuralResultPanel(self.experts.initial_check)
        self.neural_panel.setMinimumWidth(300)
        self.neural_panel.clear_reading("AGUARDANDO CÂMERA")
        self.workspace_scroll = QScrollArea()
        self.workspace_scroll.setObjectName("workspaceScroll")
        self.workspace_scroll.setWidgetResizable(True)
        self.workspace_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.workspace_widget = QWidget()
        self.workspace_widget.setObjectName("workspace")
        self.workspace = QBoxLayout(QBoxLayout.Direction.LeftToRight, self.workspace_widget)
        self.workspace.setContentsMargins(0, 0, 0, 0)
        self.workspace.setSpacing(8)
        self.workspace.addWidget(self.camera_panel, 3)
        self.workspace.addWidget(self.neural_panel, 2)
        self.workspace_scroll.setWidget(self.workspace_widget)
        layout.addWidget(self.workspace_scroll, 1)

        footer_frame = QFrame()
        footer_frame.setObjectName("footer")
        footer = QHBoxLayout(footer_frame)
        footer.setContentsMargins(8, 4, 8, 4)
        footer.setSpacing(8)
        self.status = QLabel("Inicializando…")
        self.status.setObjectName("status")
        self.details = QLabel("ESC / F11 — tela cheia")
        self.details.setObjectName("details")
        self.status.setWordWrap(True)
        self.details.setWordWrap(True)
        self.details.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        footer.addWidget(self.status, 2)
        footer.addWidget(self.details, 3)
        layout.addWidget(footer_frame)

        self.camera = CameraSession(self)
        self.video.camera = self.camera
        self.neural_live = NeuralLiveController(self.experts, self._neural_snapshot,
                                                self.neural_panel, self)
        self.neural_live.initial_reading_ready.connect(self.startup_reading_ready.emit)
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
            shortcut.setAutoRepeat(False)
            shortcut.activated.connect(self._toggle_fullscreen)
            self._shortcuts.append(shortcut)
        restart = QShortcut(QKeySequence("F2"), self)
        restart.activated.connect(self._resume_neural)
        self._shortcuts.append(restart)
        self._adapt_layout()
        if not prepare_camera:
            QTimer.singleShot(0, self.refresh)

    def begin_startup_camera(self):
        """Open the normal camera session while the startup HUD is visible."""
        if not self._startup_pending or self._startup_started:
            return
        self._startup_started = True
        self.refresh()

    def _report_startup_camera(self, ready):
        if self._startup_pending and not self._startup_reported:
            self._startup_reported = True
            self.startup_camera_ready.emit(ready)

    def begin_startup_reading(self):
        if not self._startup_pending or self._startup_reading:
            return
        self._startup_reading = True
        self.neural_live.prepare_initial_reading()

    def finish_startup_camera(self):
        """Keep the existing stream, prepared models and first reading."""
        if not self._startup_pending:
            return
        self._startup_pending = False
        ready = bool(self.camera.active_id and self._roi_size is not None and self.stack.currentWidget() is self.video)
        if self._startup_reading:
            self._startup_reading = False
            self.neural_live.finish_initial_reading(resume=ready)
        elif ready:
            self._resume_neural()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "workspace"):
            self._adapt_layout()

    def _adapt_layout(self):
        stacked = self.width() < 940
        compact = self.height() < 820
        mode = (stacked, compact)
        if mode == self._layout_mode:
            return
        self._layout_mode = mode
        direction = (QBoxLayout.Direction.TopToBottom if stacked
                     else QBoxLayout.Direction.LeftToRight)
        if self.workspace.direction() != direction:
            self.workspace.setDirection(direction)
        self._root_layout.setSpacing(6 if compact else 10)
        self.neural_panel.set_compact(compact)
        self.segment_view.set_compact(compact)

    def refresh(self):
        if self._closing or (self._startup_pending and not self._startup_started):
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
        if not active:
            self.config_button.setEnabled(True)
        if active:
            return
        if target:
            self._start(target.id)
        elif self._listed:
            self._show_status("Selecione a câmera USB externa em Configurações da câmera.")
        else:
            self._show_status("Aguardando câmera USB externa. Conecte o dispositivo.")

    def _set_frozen_frame(self, image):
        self.video.set_frozen_frame(image)
        self.defect_detail.request(image)
        frozen = self.video.is_frozen
        self.camera_heading.setText("IMAGEM CONGELADA — NG" if frozen else "CÂMERA AO VIVO")
        self.camera_panel.setStyleSheet("QFrame#cameraPanel {border-color:#aa7282;}" if frozen else "")
        for button in self._camera_buttons:
            button.setEnabled(not frozen and bool(self.camera.active_id))
        self.config_button.setEnabled(not frozen or not self.camera.active_id)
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

    def _choose_camera(self):
        eligible = [d for d in self._listed
                    if not self.video.is_frozen or d.id == self._profile_id]
        if not eligible:
            QMessageBox.information(self, "Configurações da câmera",
                                    "Nenhuma câmera elegível disponível.")
            return
        labels = [f"{i + 1}. {d.name} — {classify(d).value}"
                  for i, d in enumerate(eligible)]
        current = next((i for i, d in enumerate(eligible)
                        if d.id == self.camera.active_id), 0)
        label, accepted = QInputDialog.getItem(
            self, "Configurações da câmera", "Selecione a câmera USB externa:",
            labels, current, False)
        if not accepted:
            return
        device_id = eligible[labels.index(label)].id
        if not any(d.id == device_id for d in candidates(self.camera.devices())):
            self.refresh()
            return
        if self.video.is_frozen and device_id != self._profile_id:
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
            self._report_startup_camera(False)

    def _show_status(self, message):
        self._cancel_roi()
        for button in self._camera_buttons:
            button.setEnabled(False)
        self.config_button.setEnabled(not self.camera.active_id)
        self.neural_live.pause("AGUARDANDO CÂMERA")
        self.status.setText(message)
        self.placeholder.setText(message)
        self.stack.setCurrentWidget(self.video if self.video.is_frozen else self.placeholder)
        self.details.setText("ESC / F11 — tela cheia")
        if not self.camera.active_id:
            self._timeout.stop()
            self._report_startup_camera(False)
            if self._startup_reading:
                self.startup_reading_ready.emit(False)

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
        self.config_button.setEnabled(not self.video.is_frozen)
        if self.video.selecting:
            self.photo_button.setEnabled(False)
            self.neural_live.pause("AJUSTANDO RECORTE")
        elif not self._camera_dialog_open and not self._startup_pending:
            self.neural_live.start()
        self.stack.setCurrentWidget(self.video)
        current = next((d for d in self._listed if d.id == self.camera.active_id), None)
        self.status.setText("CÂMERA ATIVA  •  " + (current.name if current else ""))
        timing = f"  |  abertura: {elapsed:.0f} ms" if elapsed >= 0 else ""
        self.details.setText(f"{width} × {height}{timing}  |  {self.camera.focus_description}  |  ESC / F11")
        self._report_startup_camera(True)

    def _no_frame(self):
        self.camera.close()
        self._show_status("Sem imagem da câmera. Verifique a conexão e acesse Configurações da câmera.")

    def _toggle_fullscreen(self):
        if self.video.selecting:
            self._cancel_roi()
            return
        if self.isFullScreen():
            if self._fullscreen_restore_maximized:
                self.showMaximized()
            else:
                self.showNormal()
                if self._fullscreen_geometry is not None:
                    self.restoreGeometry(self._fullscreen_geometry)
        else:
            self._fullscreen_restore_maximized = self.isMaximized()
            self._fullscreen_geometry = None if self.isMaximized() else self.saveGeometry()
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
        self.photo_button.setEnabled(False)
        self.neural_live.pause("AJUSTANDO RECORTE")
        self.status.setText("Arraste o retângulo na imagem inteira. ESC ou botão direito cancela.")

    def _cancel_roi(self):
        if self.video.selecting:
            self.video.end_selection()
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
        if not self._startup_pending and self._capture_geometry() is not None and not self._camera_dialog_open:
            self.neural_live.start(after_token=self.camera.frame_id)
        else:
            self.neural_live.pause("AGUARDANDO CÂMERA")

    def _configure(self):
        if not self.camera.active_id:
            self._choose_camera()
            return
        if self.video.is_frozen:
            return
        device_id = self.camera.active_id
        pending = []
        self._camera_dialog_open = True
        self.neural_live.pause("AJUSTANDO CÂMERA")
        dialog = None
        action = None
        try:
            dialog = CameraSettingsDialog(self.camera, pending.append, self._focus,
                                          self.video.rotation, self.video.roi, self,
                                          selecting=self.video.selecting)
            dialog.exec()
            if self.camera.active_id != device_id:
                return
            if dialog.changed:
                self._focus = dialog.focus
                self._save_profile()
                self._update_focus_target()
            if pending:
                self._apply_format(pending[-1])
            action = dialog.action
        finally:
            if dialog is not None:
                dialog.deleteLater()
            self._camera_dialog_open = False
            self._resume_neural()
        if action == "select_roi":
            self._select_roi()
        elif action == "reset_roi":
            self._reset_roi()
        elif action == "choose_camera":
            self._choose_camera()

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
        if self._closing or (self._startup_pending and not self._startup_reading) or self._camera_dialog_open or not self.camera.active_id or self._roi_size is None or self.video.selecting:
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
