import sys

from PySide6.QtCore import QCoreApplication
from PySide6.QtWidgets import QApplication

from odin_display.window import MainWindow


def main() -> int:
    app = QApplication(sys.argv)
    QCoreApplication.setOrganizationName("ODIN")
    QCoreApplication.setApplicationName("ODIN DISPLAY")
    window = MainWindow()
    window.showFullScreen()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
