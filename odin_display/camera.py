"""Single camera session; Qt owns the native capture and video presentation."""
import ctypes
import sys
import time

from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtMultimedia import QCamera, QCameraDevice, QMediaCaptureSession, QMediaDevices

from .camera_policy import Device


def desktop_hint() -> bool:
    """No-battery Windows host is a hint, never absolute hardware proof."""
    if sys.platform != "win32":
        return False

    class PowerStatus(ctypes.Structure):
        _fields_ = [
            ("ac", ctypes.c_ubyte), ("battery", ctypes.c_ubyte),
            ("percent", ctypes.c_ubyte), ("reserved", ctypes.c_ubyte),
            ("life", ctypes.c_uint32), ("full_life", ctypes.c_uint32),
        ]

    status = PowerStatus()
    try:
        success = ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status))
        return bool(success and status.battery == 128)
    except (AttributeError, OSError):
        return False


def describe(device: QCameraDevice) -> Device:
    position = {
        QCameraDevice.Position.FrontFace: "front",
        QCameraDevice.Position.BackFace: "back",
    }.get(device.position(), "unknown")
    return Device(bytes(device.id()).hex() + ":" + bytes(device.id()).decode("utf-8", errors="replace"), device.description(), position)


class CameraSession(QObject):
    devices_changed = pyqtSignal()
    status_changed = pyqtSignal(str)
    frame_ready = pyqtSignal(int, int, float)

    def __init__(self, video_widget, parent=None):
        super().__init__(parent)
        self._devices = QMediaDevices(self)
        self._devices.videoInputsChanged.connect(self.devices_changed.emit)
        self._session = QMediaCaptureSession(self)
        self._session.setVideoOutput(video_widget)
        self._sink = video_widget.videoSink()
        self._sink.videoFrameChanged.connect(self._on_frame)
        self._camera = None
        self._active_id = None
        self._started_at = 0.0
        self._last_size = None

    @property
    def active_id(self):
        return self._active_id

    def devices(self) -> list[Device]:
        return [describe(d) for d in QMediaDevices.videoInputs()]

    def open(self, device_id: str) -> bool:
        if self._active_id == device_id and self._camera is not None:
            return True
        self.close()
        native = next((d for d in QMediaDevices.videoInputs() if describe(d).id == device_id), None)
        if native is None:
            self.status_changed.emit("Câmera não encontrada.")
            return False
        camera = QCamera(native, self)
        self._camera = camera
        self._active_id = device_id
        self._last_size = None
        self._started_at = time.perf_counter()
        camera.errorOccurred.connect(self._on_error)
        self._session.setCamera(camera)
        self.status_changed.emit("Abrindo " + native.description() + "…")
        camera.start()
        return self._camera is camera

    def _on_frame(self, frame):
        if self._camera is None or not frame.isValid():
            return
        size = (frame.width(), frame.height())
        if size != self._last_size:
            first = self._last_size is None
            self._last_size = size
            elapsed = (time.perf_counter() - self._started_at) * 1000 if first else -1.0
            self.frame_ready.emit(*size, elapsed)

    def _on_error(self, error, message):
        if self.sender() is not self._camera:
            return
        if error == QCamera.Error.NoError:
            return
        self.close()
        self.status_changed.emit("Falha da câmera: " + (message or "erro do dispositivo"))

    def close(self):
        camera = self._camera
        self._camera = None
        self._active_id = None
        self._last_size = None
        if camera is not None:
            camera.errorOccurred.disconnect(self._on_error)
            camera.stop()
            self._session.setCamera(None)
            camera.deleteLater()
