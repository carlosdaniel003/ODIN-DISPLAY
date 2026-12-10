"""Real startup milestones, including the first live neural reading."""
from PyQt6.QtCore import QObject, QThread, QTimer, Qt, pyqtSignal
from PyQt6.QtWidgets import QMessageBox

from .boot_splash import BootSplash
from .ui_identity import WINDOW_TITLE


def prepare_startup(progress):
    # These dependencies were already imported by the main window.
    progress(0, "CARREGANDO BIBLIOTECAS DE VISÃO")
    import numpy
    import cv2

    progress(30, "PREPARANDO CHECKS HI · BT · USB · FM · AUX")
    from .expert_registry import ExpertRegistry
    registry = ExpertRegistry()
    for check in registry.available_checks:
        registry.spec(check)

    progress(50, "PREPARANDO MÓDULOS DE SEGMENTOS")
    from .check_segment_guard import CheckSegmentGuard
    from .segment_defect_detail import SegmentDefectDetail
    # Model preparation occurs later in the existing inference worker.
    progress(80, "PREPARANDO INTERFACE")


class StartupWorker(QThread):
    progress = pyqtSignal(int, str)

    def __init__(self, prepare, parent=None):
        super().__init__(parent)
        self.prepare = prepare
        self.error = None

    def run(self):
        try:
            self.prepare(self.progress.emit)
        except Exception as exc:
            self.error = f"{type(exc).__name__}: {exc}"


class StartupSequence(QObject):
    def __init__(self, app, window_factory, *, prepare=prepare_startup):
        super().__init__(app)
        self.app = app
        self.window_factory = window_factory
        self.splash = BootSplash()
        self.worker = StartupWorker(prepare, self)
        self.worker.progress.connect(self.splash.set_progress)
        self.worker.finished.connect(self._prepare_window)
        self.timer = QTimer(self)
        self.timer.setInterval(50)
        self.timer.timeout.connect(self.splash.animate_radar)
        self.app.aboutToQuit.connect(self._wait_for_worker)
        self.window = None
        self.started = False
        self._camera_wait = QTimer(self)
        self._camera_wait.setSingleShot(True)
        self._camera_wait.setInterval(10000)
        self._camera_wait.timeout.connect(self._camera_deadline)
        self._finished = False
        self._camera_prepared = False

    def start(self):
        if self.started:
            return
        self.started = True
        self.splash.center_on_screen()
        self.splash.show()
        self.splash.repaint()
        self.timer.start()
        QTimer.singleShot(0, self.worker.start)

    def _wait_for_worker(self):
        self.timer.stop()
        self._camera_wait.stop()
        if self.worker.isRunning():
            self.worker.wait()

    def _fatal(self, error):
        self._finished = True
        self.timer.stop()
        self._camera_wait.stop()
        if self.window is not None:
            self.window.close()
        QMessageBox.critical(self.splash, WINDOW_TITLE,
                             f"Não foi possível iniciar o ODIN DISPLAY:\n{error}")
        self.splash.hide()
        self.app.exit(1)

    def _prepare_window(self):
        if self.worker.error is not None:
            self._fatal(self.worker.error)
            return
        self.splash.set_progress(80, "PREPARANDO INTERFACE")
        self.splash.repaint()
        try:
            self.window = self.window_factory()
        except Exception as exc:
            self._fatal(f"{type(exc).__name__}: {exc}")
            return
        self.splash.set_progress(90, "INICIALIZANDO CÂMERA USB")
        self.splash.repaint()
        self.window.startup_camera_ready.connect(
            self._camera_result, Qt.ConnectionType.QueuedConnection)
        self.window.startup_reading_ready.connect(
            self._reading_result, Qt.ConnectionType.QueuedConnection)
        self._camera_wait.start()
        try:
            self.window.begin_startup_camera()
        except Exception as exc:
            self._fatal(f"{type(exc).__name__}: {exc}")

    def _camera_result(self, camera_ready):
        if self._finished or self._camera_prepared:
            return
        if not camera_ready:
            self._show_window(False, False)
            return
        self._camera_prepared = True
        self.splash.camera_ready = True
        self.splash.set_progress(95, "CARREGANDO HI V3 E SEGMENTOS · PRIMEIRA LEITURA")
        self.splash.repaint()
        self._camera_wait.start(15000)
        try:
            self.window.begin_startup_reading()
        except Exception as exc:
            self._fatal(f"{type(exc).__name__}: {exc}")

    def _reading_result(self, ready):
        self._show_window(self._camera_prepared, ready)

    def _camera_deadline(self):
        # A slow/missing camera or model must not trap the operator in the HUD.
        self._show_window(self._camera_prepared, False)

    def _show_window(self, camera_ready, reading_ready):
        if self._finished:
            return
        self._finished = True
        self._camera_wait.stop()
        self.timer.stop()
        message = ("CÂMERA E LEITURA PRONTAS" if reading_ready else
                   "INTERFACE PRONTA · VERIFIQUE A ANÁLISE" if camera_ready else
                   "INTERFACE PRONTA · VERIFIQUE A CÂMERA")
        self.splash.camera_ready = camera_ready
        self.splash.reading_ready = reading_ready
        self.splash.set_progress(100, message)
        self.splash.repaint()
        self.window.showFullScreen()
        self.splash.hide()
        self.window.finish_startup_camera()
