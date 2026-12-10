"""ODIN DISPLAY entry point, shared by the existing desktop shortcut."""
import sys

from PyQt6.QtCore import QCoreApplication
from PyQt6.QtWidgets import QApplication

from odin_display.ui_identity import configure_windows_identity, desktop_icon
from odin_display.windows_taskbar import attach_taskbar_identity
from odin_display.startup import StartupSequence


def _create_window(icon, icon_path):
    # Heavy interface imports happen only after the splash becomes visible.
    from odin_display.window import MainWindow

    window = MainWindow(prepare_camera=True)
    window.setWindowIcon(icon)
    if icon_path is not None:
        window._taskbar_identity = attach_taskbar_identity(window, icon_path)
    return window


def main() -> int:
    configure_windows_identity()
    app = QApplication(sys.argv)
    QCoreApplication.setOrganizationName("ODIN")
    QCoreApplication.setApplicationName("ODIN DISPLAY")
    icon, icon_path = desktop_icon()
    app.setWindowIcon(icon)
    startup = StartupSequence(app, lambda: _create_window(icon, icon_path))
    startup.splash.setWindowIcon(icon)
    startup.start()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
