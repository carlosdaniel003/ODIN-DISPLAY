"""Single native camera session with one latest-frame slot."""
import ctypes
import sys
import time

from PyQt6.QtCore import QObject, QPointF, pyqtSignal
from PyQt6.QtMultimedia import QCamera, QCameraDevice, QMediaCaptureSession, QMediaDevices, QVideoSink, QVideoFrame

from .camera_policy import Device
from .focus_policy import choose_focus, normalize_focus, has_feature
from .windows_focus import WindowsFocus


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
        self._focus_preference = {"mode": "auto"}
        self._focus_target = (.5, .5)
        self._focus_initialized = False
        self._focus_description = "Foco: driver"
        self._native_focus = None
        self._native_focus_error = None
        self._native_path = None

    @property
    def frame_id(self):
        return self._frame_id

    @property
    def frame_received_at(self):
        """Monotonic receipt time of the latest frame, not hardware timestamp."""
        return self._received_at

    @property
    def active_id(self):
        return self._active_id

    def devices(self) -> list[Device]:
        return [describe(d) for d in QMediaDevices.videoInputs()]

    def open(self, device_id: str, format_key: str = "", focus=None, target=(.5,.5)) -> bool:
        if self._active_id == device_id and self._camera is not None and self._format_key == format_key:
            return True
        self.close()
        native = next((d for d in QMediaDevices.videoInputs() if describe(d).id == device_id), None)
        if native is None:
            self.status_changed.emit("Câmera não encontrada.")
            return False
        camera = QCamera(native, self)
        self._camera = camera
        self._native_path = bytes(native.id()).decode("utf-8", errors="replace")
        self._focus_preference = normalize_focus(focus)
        self._focus_target = target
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
        if not self._focus_initialized:
            self._focus_initialized = True
            self._probe_native_focus()
            self.apply_focus(self._focus_preference, self._focus_target)
            return  # Discard frame captured before focus request.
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
        self._focus_initialized = False
        self._focus_description = "Foco: driver"
        self._native_focus = None
        self._native_focus_error = None
        self._native_path = None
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

    def _qt_controls(self):
        camera = self._camera
        if camera is None:
            return None
        features = camera.supportedFeatures()
        manual = (camera.isFocusModeSupported(QCamera.FocusMode.FocusModeManual)
                  and has_feature(features, QCamera.Feature.FocusDistance))
        auto = camera.isFocusModeSupported(QCamera.FocusMode.FocusModeAuto)
        exposure = has_feature(features, QCamera.Feature.ExposureCompensation)
        return {
            "auto_focus": auto, "manual_focus": manual,
            "focus_auto": camera.focusMode() == QCamera.FocusMode.FocusModeAuto,
            "focus_distance": camera.focusDistance(),
            "focus_target_supported": has_feature(features, QCamera.Feature.CustomFocusPoint),
            "exposure_supported": exposure,
            "exposure": camera.exposureCompensation(),
            "focus_backend": "Qt Multimedia",
        }

    def _probe_native_focus(self):
        if sys.platform != "win32" or not self._native_path:
            return
        qt = self._qt_controls() or {}
        if qt.get("auto_focus") and qt.get("manual_focus"):
            return
        try:
            native = WindowsFocus(self._native_path).probe()
            # Use one focus backend for the session. Do not replace a better
            # supported Qt control path with a weaker one.
            if ((native.auto or native.manual)
                    and (not qt.get("auto_focus") or native.auto)
                    and (not qt.get("manual_focus") or native.manual)):
                self._native_focus = native
            else:
                self._native_focus_error = "KS não oferece controles adicionais compatíveis"
        except (OSError, ValueError, AttributeError) as exc:
            self._native_focus_error = f"KS indisponível ({type(exc).__name__}, código {getattr(exc, 'winerror', None)})"

    def controls(self):
        values = self._qt_controls()
        if values is None:
            return None
        if self._native_focus is not None:
            values.update(self._native_focus.controls())
        values["focus_native_error"] = self._native_focus_error
        return values

    def set_exposure(self, value):
        camera = self._camera
        if camera is not None and has_feature(camera.supportedFeatures(), QCamera.Feature.ExposureCompensation):
            camera.setExposureCompensation(float(value))

    @property
    def focus_description(self):
        return self._focus_description

    def focus_context(self):
        return {"requested": self._focus_preference, "target": self._focus_target,
                "description": self._focus_description, "driver_controls": self.controls() or {}}

    def apply_focus(self, preference, target=None):
        if target is not None:
            self._focus_target = target
        self._focus_preference = normalize_focus(preference)
        camera = self._camera
        if camera is None:
            return
        controls = self.controls()
        mode = choose_focus(self._focus_preference, controls["auto_focus"], controls["manual_focus"])
        if self._native_focus is not None and mode["mode"] in ("manual", "auto"):
            try:
                state = self._native_focus.apply(mode["mode"],mode.get("distance"),mode.get("raw"))
                self._native_focus_error = None
                if mode["mode"] == "manual":
                    self._focus_preference = {"mode":"manual","raw":state.value}
                self._focus_description = ("Foco automático: Windows KS (modo confirmado)"
                                           if mode["mode"] == "auto" else
                                           f"Foco manual: Windows KS | valor {state.value}")
            except (OSError, ValueError) as exc:
                self._native_focus_error = f"KS falhou ({type(exc).__name__}, código {getattr(exc, 'winerror', None)})"
                self._focus_description = "Foco Windows KS: comando não confirmado"
        elif mode["mode"] == "manual":
            camera.setFocusMode(QCamera.FocusMode.FocusModeManual)
            distance = mode.get("distance", controls["focus_distance"])
            camera.setFocusDistance(distance)
            if camera.focusMode() == QCamera.FocusMode.FocusModeManual and abs(camera.focusDistance()-distance) <= .02:
                self._focus_preference = {"mode":"manual","distance":camera.focusDistance()}
                self._focus_description = f"Foco manual: {camera.focusDistance():.3f}"
            else:
                self._focus_description = "Foco manual não confirmado pelo driver"
        elif mode["mode"] == "auto":
            camera.setFocusMode(QCamera.FocusMode.FocusModeAuto)
            if controls["focus_target_supported"]:
                camera.setCustomFocusPoint(QPointF(*self._focus_target))
            if camera.focusMode() != QCamera.FocusMode.FocusModeAuto:
                self._focus_description = "Foco automático não confirmado pelo driver"
            elif controls["focus_target_supported"]:
                self._focus_description = "Foco automático: centro do recorte solicitado"
            else:
                self._focus_description = "Foco automático: área definida pelo driver"
        else:
            self._focus_description = ("Foco: controle eletrônico indisponível no Qt/KS" if self._native_focus_error
                                       else "Foco: controle pelo driver/ajuste físico")
        self._latest = None
        self._received_at = 0.0
        self.frame_changed.emit()

    def set_focus_target(self, target):
        if target == self._focus_target:
            return
        self._focus_target = target
        if (self._focus_preference["mode"] == "auto" and self._focus_initialized
                and (self.controls() or {}).get("focus_target_supported")):
            self.apply_focus(self._focus_preference, target)
