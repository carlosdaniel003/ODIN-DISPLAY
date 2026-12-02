"""Single native camera session with one latest-frame slot."""
import ctypes
import sys
import time

from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtMultimedia import QCamera, QCameraDevice, QMediaCaptureSession, QMediaDevices, QVideoSink, QVideoFrame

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
    frame_changed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._devices = QMediaDevices(self)
        self._devices.videoInputsChanged.connect(self.devices_changed.emit)
        self._session = QMediaCaptureSession(self)
        self._sink = None
        self._camera = None
        self._active_id = None
        self._started_at = 0.0
        self._last_size = None
        self._latest = None
        self._received_at = 0.0
        self._format_key = ""
        self._frame_id = 0

    @property
    def frame_id(self):
        return self._frame_id

    @property
    def active_id(self):
        return self._active_id

    def devices(self) -> list[Device]:
        return [describe(d) for d in QMediaDevices.videoInputs()]

    def open(self, device_id: str, format_key: str = "") -> bool:
        if self._active_id == device_id and self._camera is not None and self._format_key == format_key:
            return True
        self.close()
        native = next((d for d in QMediaDevices.videoInputs() if describe(d).id == device_id), None)
        if native is None:
            self.status_changed.emit("Câmera não encontrada.")
            return False
        camera = QCamera(native, self)
        self._camera = camera
        self._format_key = format_key
        if format_key:
            selected = next((fmt for fmt in native.videoFormats() if self.format_key(fmt) == format_key), None)
            if selected is not None:
                camera.setCameraFormat(selected)
            else:
                self._format_key = ""
        self._active_id = device_id
        self._last_size = None
        self._started_at = time.perf_counter()
        camera.errorOccurred.connect(self._on_error)
        self._sink = QVideoSink(self)
        self._sink.videoFrameChanged.connect(self._on_frame)
        self._session.setVideoSink(self._sink)
        self._session.setCamera(camera)
        self.status_changed.emit("Abrindo " + native.description() + "…")
        camera.start()
        return self._camera is camera

    def _on_frame(self, frame):
        if self._camera is None or self.sender() is not self._sink or not frame.isValid():
            return
        self._latest = QVideoFrame(frame)
        self._frame_id += 1
        self._received_at = time.monotonic()
        size = (frame.width(), frame.height())
        if size != self._last_size:
            first = self._last_size is None
            self._last_size = size
            elapsed = (time.perf_counter() - self._started_at) * 1000 if first else -1.0
            self.frame_ready.emit(*size, elapsed)
        self.frame_changed.emit()

    def _on_error(self, error, message):
        if self.sender() is not self._camera:
            return
        if error == QCamera.Error.NoError:
            return
        self.close()
        self.status_changed.emit("Falha da câmera: " + (message or "erro do dispositivo"))

    def close(self):
        camera = self._camera
        sink = self._sink
        self._sink = None
        self._camera = None
        self._active_id = None
        self._last_size = None
        self._latest = None
        self._received_at = 0.0
        self._format_key = ""
        if sink is not None:
            sink.videoFrameChanged.disconnect(self._on_frame)
            self._session.setVideoSink(None)
            sink.deleteLater()
        if camera is not None:
            camera.errorOccurred.disconnect(self._on_error)
            camera.stop()
            self._session.setCamera(None)
            camera.deleteLater()
        self.frame_changed.emit()

    @staticmethod
    def format_key(fmt):
        size = fmt.resolution()
        return f"{size.width()}x{size.height()}:{fmt.minFrameRate():.3f}:{fmt.maxFrameRate():.3f}:{fmt.pixelFormat().name}"

    def formats(self):
        if self._camera is None:
            return []
        return sorted(
            [(self.format_key(fmt),
              f"{fmt.resolution().width()} × {fmt.resolution().height()} | {fmt.minFrameRate():g}–{fmt.maxFrameRate():g} FPS | {fmt.pixelFormat().name}")
             for fmt in self._camera.cameraDevice().videoFormats()],
            key=lambda item: item[1],
        )

    @property
    def requested_format(self):
        return self._format_key

    def latest_image(self, max_age=None):
        if self._latest is None or self._camera is None:
            return None
        if max_age is not None and time.monotonic() - self._received_at > max_age:
            return None
        image = self._latest.toImage()
        return None if image.isNull() else image

    def controls(self):
        camera = self._camera
        if camera is None:
            return None
        features = camera.supportedFeatures()
        manual = (camera.isFocusModeSupported(QCamera.FocusMode.FocusModeManual)
                  and bool(features & QCamera.Feature.FocusDistance))
        auto = camera.isFocusModeSupported(QCamera.FocusMode.FocusModeAuto)
        exposure = bool(features & QCamera.Feature.ExposureCompensation)
        return {
            "auto_focus": auto, "manual_focus": manual,
            "focus_auto": camera.focusMode() == QCamera.FocusMode.FocusModeAuto,
            "focus_distance": camera.focusDistance(),
            "exposure_supported": exposure,
            "exposure": camera.exposureCompensation(),
        }

    def set_exposure(self, value):
        camera = self._camera
        if camera is not None and camera.supportedFeatures() & QCamera.Feature.ExposureCompensation:
            camera.setExposureCompensation(float(value))

    def set_focus(self, automatic, distance):
        camera = self._camera
        if camera is None:
            return
        mode = QCamera.FocusMode.FocusModeAuto if automatic else QCamera.FocusMode.FocusModeManual
        if camera.isFocusModeSupported(mode):
            camera.setFocusMode(mode)
            if not automatic and camera.supportedFeatures() & QCamera.Feature.FocusDistance:
                camera.setFocusDistance(float(distance))
