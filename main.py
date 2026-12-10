import sys

from PyQt6.QtCore import QCoreApplication
from PyQt6.QtWidgets import QApplication

from odin_display.window import MainWindow
from odin_display.ui_identity import configure_windows_identity, desktop_icon
from odin_display.windows_taskbar import attach_taskbar_identity


def main() -> int:
    configure_windows_identity()
    app = QApplication(sys.argv)
    QCoreApplication.setOrganizationName("ODIN")
    QCoreApplication.setApplicationName("ODIN DISPLAY")
    icon, icon_path = desktop_icon()
    app.setWindowIcon(icon)
    window = MainWindow()
    window.setWindowIcon(icon)
    if icon_path is not None:
        window._taskbar_identity = attach_taskbar_identity(window, icon_path)
    window.showFullScreen()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
