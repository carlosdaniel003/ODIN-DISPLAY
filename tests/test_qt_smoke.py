"""Check the PyQt6 integration without opening any physical camera."""
import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication, QPushButton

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
                self.assertTrue(window.config_button.isEnabled())
                self.assertFalse(window.rotate_button.isEnabled())
                self.assertFalse(window.rotate_button.icon().isNull())
                labels = {button.text() for button in window.findChildren(QPushButton)}
                self.assertEqual(labels, {"Configurações da câmera", "Tirar foto", ""})
                self.assertIs(window.video.camera, window.camera)
                self.assertFalse(window.photo_button.isEnabled())
                self.assertIn("USB", window.status.text())
            finally:
                window.close()
                self.app.processEvents()

    def test_clockwise_rotation_and_full_roi(self):
        with patch("odin_display.camera.CameraSession.devices", return_value=[]):
            window = MainWindow()
            try:
                window.video.roi = (.1, .1, .5, .5)
                with patch.object(window, "_save_profile"), patch.object(window, "_update_focus_target"):
                    initial = window.video.rotation
                    window.rotate_button.setEnabled(True)
                    window.rotate_button.click()
                    self.assertEqual(window.video.rotation, (initial + 90) % 360)
                    self.assertEqual(tuple(window.video.roi), (0., 0., 1., 1.))
                    for _ in range(3):
                        window.rotate_button.click()
                    self.assertEqual(window.video.rotation, initial)
            finally:
                window.close()
                self.app.processEvents()

    def test_settings_available_for_explicit_camera_selection(self):
        with patch("odin_display.camera.CameraSession.devices", return_value=[]):
            window = MainWindow()
            try:
                with patch.object(window, "_choose_camera") as choose:
                    window.config_button.click()
                    choose.assert_called_once_with()
            finally:
                window.close()
                self.app.processEvents()


if __name__ == "__main__":
    unittest.main()
