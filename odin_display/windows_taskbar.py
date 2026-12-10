"""Propriedades nativas da barra de tarefas (Windows), sem dependências extras."""
from __future__ import annotations

import ctypes
import logging
import subprocess
import sys
from pathlib import Path
from uuid import UUID

from PyQt6.QtCore import QEvent, QObject
from PyQt6.QtGui import QPlatformSurfaceEvent

from .ui_identity import WINDOWS_APP_ID, WINDOW_TITLE

_LOG = logging.getLogger(__name__)
_APP_MODEL_FORMAT = UUID("9f4c2855-9f79-4b39-a8d0-e1d42de1d5f3")
_PROPERTY_STORE_IID = UUID("886d8eeb-8cf2-4446-8d02-cdba1dbdcf99")
# IDs de propkey.h; AppUserModel.ID deve ser definido por último.
_RELAUNCH_COMMAND, _RELAUNCH_ICON, _RELAUNCH_NAME, _APP_ID = 2, 3, 4, 5


class _Guid(ctypes.Structure):
    _fields_ = [("data1", ctypes.c_uint32), ("data2", ctypes.c_uint16),
                ("data3", ctypes.c_uint16), ("data4", ctypes.c_ubyte * 8)]


class _PropertyKey(ctypes.Structure):
    _fields_ = [("fmtid", _Guid), ("pid", ctypes.c_uint32)]


class _Value(ctypes.Union):
    # Inclui o tamanho/alinhamento de CA* do PROPVARIANT em x86/x64.
    _fields_ = [("string", ctypes.c_void_p), ("storage", ctypes.c_void_p * 2)]


class _PropVariant(ctypes.Structure):
    _fields_ = [("vt", ctypes.c_uint16), ("reserved1", ctypes.c_uint16),
                ("reserved2", ctypes.c_uint16), ("reserved3", ctypes.c_uint16),
                ("value", _Value)]


def _check(result):
    if result < 0:
        raise OSError(f"HRESULT 0x{result & 0xffffffff:08X}")


def _write_properties(hwnd: int, properties) -> None:
    """IPropertyStore da janela. SetValue copia a string durante a chamada."""
    shell = ctypes.WinDLL("shell32")
    ole = ctypes.WinDLL("ole32")
    init = ole.CoInitializeEx
    init.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    init.restype = ctypes.c_int32
    uninit = ole.CoUninitialize
    uninit.argtypes = []
    uninit.restype = None
    hr = init(None, 2)  # COINIT_APARTMENTTHREADED
    if hr != -2147417850:  # RPC_E_CHANGED_MODE: já inicializado em outro modo
        _check(hr)
    try:
        get_store = shell.SHGetPropertyStoreForWindow
        get_store.argtypes = [ctypes.c_void_p, ctypes.POINTER(_Guid),
                              ctypes.POINTER(ctypes.c_void_p)]
        get_store.restype = ctypes.c_int32
        store = ctypes.c_void_p()
        iid = _Guid.from_buffer_copy(_PROPERTY_STORE_IID.bytes_le)
        _check(get_store(hwnd, ctypes.byref(iid), ctypes.byref(store)))
        if not store.value:
            raise OSError("IPropertyStore não retornado")
        vtable = ctypes.cast(store, ctypes.POINTER(
            ctypes.POINTER(ctypes.c_void_p))).contents
        release = ctypes.WINFUNCTYPE(ctypes.c_uint32, ctypes.c_void_p)(vtable[2])
        set_value = ctypes.WINFUNCTYPE(
            ctypes.c_int32, ctypes.c_void_p, ctypes.POINTER(_PropertyKey),
            ctypes.POINTER(_PropVariant),
        )(vtable[6])
        try:
            for pid, text in properties:
                key = _PropertyKey(_Guid.from_buffer_copy(_APP_MODEL_FORMAT.bytes_le), pid)
                variant = _PropVariant()
                buffer = None
                if text is not None:
                    # VT_LPWSTR; memória emprestada, mantida até SetValue retornar.
                    buffer = ctypes.create_unicode_buffer(text)
                    variant.vt = 31
                    variant.value.string = ctypes.cast(buffer, ctypes.c_void_p).value
                _check(set_value(store, ctypes.byref(key), ctypes.byref(variant)))
        finally:
            release(store)
    finally:
        if hr >= 0:
            uninit()


def taskbar_properties(icon_path: Path, executable: Path, script: Path):
    """O relançamento aponta para o ambiente e o script existentes."""
    pythonw = executable.with_name("pythonw.exe")
    if pythonw.is_file():
        executable = pythonw
    return (
        (_RELAUNCH_COMMAND, subprocess.list2cmdline([str(executable), str(script)])),
        (_RELAUNCH_ICON, f"{icon_path},0"),
        (_RELAUNCH_NAME, WINDOW_TITLE),
        (_APP_ID, WINDOWS_APP_ID),
    )


class _WindowIdentity(QObject):
    """Aplica as propriedades antes de mostrar e as limpa no fim da superfície."""

    def __init__(self, window, properties):
        super().__init__(window)
        self.properties = properties
        self.hwnd = int(window.winId())
        self.native = window.windowHandle()
        self.native.installEventFilter(self)
        self._apply()

    def _apply(self):
        try:
            _write_properties(self.hwnd, self.properties)
        except (OSError, AttributeError) as exc:
            _LOG.warning("Não foi possível definir o ícone da barra de tarefas: %s", exc)

    def _clear(self):
        if not self.hwnd:
            return
        try:
            _write_properties(self.hwnd, tuple((pid, None) for pid, _ in reversed(self.properties)))
        except (OSError, AttributeError) as exc:
            _LOG.warning("Não foi possível limpar a identidade da janela: %s", exc)
        finally:
            self.hwnd = 0

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.PlatformSurface:
            if event.surfaceEventType() == QPlatformSurfaceEvent.SurfaceEventType.SurfaceAboutToBeDestroyed:
                self._clear()
            elif event.surfaceEventType() == QPlatformSurfaceEvent.SurfaceEventType.SurfaceCreated:
                self.hwnd = int(watched.winId())
                self._apply()
        return False


def attach_taskbar_identity(window, icon_path: Path):
    """Sem registro global, instalação, edição de atalho ou acesso de administrador."""
    if sys.platform != "win32" or not icon_path.is_file():
        return None
    script = Path(__file__).resolve().parents[1] / "main.py"
    properties = taskbar_properties(icon_path.resolve(), Path(sys.executable), script)
    return _WindowIdentity(window, properties)
