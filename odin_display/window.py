"""Full-screen operator interface; no inspection logic."""
from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import (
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

        viewport = QWidget()
        self.stack = QStackedLayout(viewport)
        self.stack.setContentsMargins(0, 0, 0, 0)
        self.video = QVideoWidget()
        self.video.setAspectRatioMode(Qt.AspectRatioMode.KeepAspectRatio)
        self.video.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.placeholder = QLabel("PROCURANDO CÂMERA USB…")
        self.placeholder.setObjectName("placeholder")
        self.placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.placeholder.setWordWrap(True)
        self.stack.addWidget(self.video)
        self.stack.addWidget(self.placeholder)
        self.stack.setCurrentWidget(self.placeholder)
        layout.addWidget(viewport, 1)

        footer = QHBoxLayout()
        self.status = QLabel("Inicializando…")
        self.status.setObjectName("status")
        self.details = QLabel("ESC / F11 — tela cheia")
        self.details.setObjectName("details")
        footer.addWidget(self.status, 1)
        footer.addWidget(self.details)
        layout.addLayout(footer)

        self.camera = CameraSession(self.video, self)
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
            self.camera.close()
            self._timeout.stop()
            active = None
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
        self.open_button.setEnabled(bool(self.combo.currentData()))

    def _open_selected(self):
        device_id = self.combo.currentData()
        if not device_id or not any(d.id == device_id for d in self._listed):
            return
        self._settings.setValue("camera/preferred_id", device_id)
        self._start(device_id)

    def _start(self, device_id):
        if self.camera.active_id == device_id:
            return
        self._timeout.start()
        if not self.camera.open(device_id):
            self._timeout.stop()

    def _show_status(self, message):
        self.status.setText(message)
        self.placeholder.setText(message)
        self.stack.setCurrentWidget(self.placeholder)
        self.details.setText("ESC / F11 — tela cheia")
        if not self.camera.active_id:
            self._timeout.stop()

    def _show_frame(self, width, height, elapsed):
        self._timeout.stop()
        self.stack.setCurrentWidget(self.video)
        current = next((d for d in self._listed if d.id == self.camera.active_id), None)
        self.status.setText("CÂMERA ATIVA  •  " + (current.name if current else ""))
        timing = f"  |  abertura: {elapsed:.0f} ms" if elapsed >= 0 else ""
        self.details.setText(f"{width} × {height}{timing}  |  ESC / F11")

    def _no_frame(self):
        self.camera.close()
        self._show_status("Sem imagem da câmera. Verifique a conexão e tente abrir novamente.")

    def _toggle_fullscreen(self):
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    def closeEvent(self, event):
        self._closing = True
        self._timeout.stop()
        self.camera.close()
        super().closeEvent(event)
