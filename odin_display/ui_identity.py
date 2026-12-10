"""Native identity and explicit Windows desktop shortcut installation."""
from __future__ import annotations

import ctypes
import logging
from pathlib import Path
import struct
import subprocess
import sys

from PyQt6.QtCore import QBuffer, QIODevice, QStandardPaths, Qt
from PyQt6.QtGui import QIcon, QImage, QPainter, QPixmap
from PyQt6.QtWidgets import QApplication

from .ui_header import paint_odin_mark
from .windows_shortcut import create_shortcut

WINDOWS_APP_ID = "ODIN.Display.Inspection"
WINDOW_TITLE = "ODIN - DISPLAY"
ROOT = Path(__file__).resolve().parents[1]
ICON_PATH = ROOT / ".odin-display" / "odin-display.ico"
ICON_SIZES = (16, 24, 32, 48, 64, 128, 256)
_LOG = logging.getLogger(__name__)


def _set_windows_app_id(app_id):
    setter = ctypes.WinDLL("shell32").SetCurrentProcessExplicitAppUserModelID
    setter.argtypes = [ctypes.c_wchar_p]
    setter.restype = ctypes.c_long
    return setter(app_id)


def configure_windows_identity():
    if sys.platform != "win32":
        return False
    try:
        result = _set_windows_app_id(WINDOWS_APP_ID)
        if result < 0:
            raise OSError(f"HRESULT 0x{result & 0xffffffff:08X}")
    except (OSError, AttributeError) as exc:
        _LOG.warning("Identidade Windows indisponível: %s", exc)
        return False
    return True


def mark_image(size):
    image = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    paint_odin_mark(painter, size)
    painter.end()
    return image


def application_icon():
    icon = QIcon()
    for size in ICON_SIZES:
        icon.addPixmap(QPixmap.fromImage(mark_image(size)))
    return icon


def export_icon(path=ICON_PATH):
    """Write a multi-resolution PNG-in-ICO with transparent background."""
    images = []
    for size in ICON_SIZES:
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        if not mark_image(size).save(buffer, "PNG"):
            raise RuntimeError(f"Falha ao gerar ícone de {size} pixels")
        images.append(bytes(buffer.data()))
        buffer.close()
    offset = 6 + 16 * len(images)
    entries = []
    for size, data in zip(ICON_SIZES, images):
        entries.append(struct.pack("<BBBBHHII", size % 256, size % 256,
                                   0, 0, 1, 32, len(data), offset))
        offset += len(data)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(struct.pack("<HHH", 0, 1, len(images)) +
                     b"".join(entries) + b"".join(images))
    return path


def desktop_icon():
    """Keep native Qt identity even if local ICO generation is unavailable."""
    icon = application_icon()
    if sys.platform == "win32":
        try:
            if not ICON_PATH.is_file() or QIcon(str(ICON_PATH)).pixmap(32, 32).isNull():
                export_icon()
            return icon, ICON_PATH
        except (OSError, RuntimeError) as exc:
            _LOG.warning("Ícone local indisponível: %s", exc)
    return icon, None


def _desktop_directory():
    directory = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DesktopLocation)
    if not directory or not Path(directory).is_dir():
        raise OSError("Área de trabalho indisponível.")
    return Path(directory)


def install_desktop_shortcut():
    """Explicit, repeatable installation; does not edit other shortcuts."""
    if sys.platform != "win32":
        raise OSError("Atalho disponível somente no Windows.")
    pythonw = Path(sys.executable).with_name("pythonw.exe").absolute()
    if not pythonw.is_file():
        raise FileNotFoundError("pythonw.exe não encontrado no ambiente atual.")
    icon_path = export_icon().resolve()
    destination = _desktop_directory() / "ODIN - DISPLAY.lnk"
    create_shortcut(destination, target=pythonw,
                    arguments=subprocess.list2cmdline([str(ROOT / "main.py")]),
                    working_directory=ROOT, icon=icon_path, description=WINDOW_TITLE)
    return destination


def main():
    app = QApplication.instance() or QApplication(sys.argv[:1])
    if sys.argv[1:] == ["--install-shortcut"]:
        try:
            print(install_desktop_shortcut())
        except (OSError, RuntimeError) as exc:
            print(f"Não foi possível criar o atalho: {exc}", file=sys.stderr)
            print("Se permitido pela empresa, crie o atalho manualmente pelo Explorer. "
                  "Não altere as políticas de segurança do Windows.", file=sys.stderr)
            print(f"Destino: {subprocess.list2cmdline([str(Path(sys.executable).with_name('pythonw.exe')), str(ROOT / 'main.py')])}", file=sys.stderr)
            print(f"Iniciar em: {ROOT}\nÍcone: {ICON_PATH}", file=sys.stderr)
            return 1
    elif not sys.argv[1:]:
        print(export_icon())
    else:
        raise SystemExit("Uso: python -m odin_display.ui_identity [--install-shortcut]")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
