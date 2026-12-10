"""Check the PyQt6 integration without opening any physical camera."""
import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication, QPushButton, QBoxLayout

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

    def test_responsive_workspace_and_readable_check_cards(self):
        with patch("odin_display.camera.CameraSession.devices", return_value=[]):
            window = MainWindow()
            try:
                window.show()
                window.neural_panel.set_check("BT", ("HI",), rejected=True)
                window.neural_panel.set_event("PLACA REPROVADA — NG\\nAGUARDANDO DISPLAY APAGADO (OFF)", "NG")
                for width, height in ((1920, 1080), (1366, 768), (1024, 600), (800, 600)):
                    window.resize(width, height)
                    self.app.processEvents()
                    expected = (QBoxLayout.Direction.TopToBottom if window.width() < 940
                                else QBoxLayout.Direction.LeftToRight)
                    self.assertEqual(window.workspace.direction(), expected)
                    for card in window.neural_panel.check_cards.values():
                        self.assertGreaterEqual(card.height(), 2 * card.fontMetrics().lineSpacing() + 6)
                    self.assertTrue(window.workspace_scroll.widgetResizable())
                    self.assertEqual(window.neural_panel.check_cards["BT"].text(), "BT\\nREPROVADO")
                    self.assertGreaterEqual(window.video.minimumHeight(), 100)
            finally:
                window.close()
                self.app.processEvents()


if __name__ == "__main__":
    unittest.main()
