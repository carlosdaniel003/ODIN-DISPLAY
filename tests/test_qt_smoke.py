"""Check the PyQt6 integration without opening any physical camera."""
import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication

from odin_display.window import MainWindow


class QtSmokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_window_and_capture_session_without_camera(self):
        with patch("odin_display.camera.CameraSession.devices", return_value=[]):
            window = MainWindow()
            try:
                window.refresh()
                self.assertEqual(window.windowTitle(), "ODIN DISPLAY")
                self.assertIsNone(window.camera.active_id)
                self.assertFalse(window.open_button.isEnabled())
                self.assertIs(window.video.camera, window.camera)
                self.assertFalse(window.photo_button.isEnabled())
                self.assertIn("USB", window.status.text())
            finally:
                window.close()
                self.app.processEvents()



if __name__ == "__main__":
    unittest.main()
