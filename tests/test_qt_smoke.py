"""Check the PyQt6 integration without opening any physical camera."""
import os
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication, QMessageBox

from odin_display.window import MainWindow
from odin_display.check_editor import CheckEditor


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

    def test_save_configuration_offers_recovery_only_for_gaps(self):
        for gaps, answer, expected in (
            ({}, QMessageBox.StandardButton.No, 0),
            ({0: ("MASK_013",)}, QMessageBox.StandardButton.Yes, 1),
            ({0: ("MASK_013",)}, QMessageBox.StandardButton.No, 0),
        ):
            with self.subTest(gaps=gaps, answer=answer):
                editor = Mock()
                with patch("odin_display.check_editor.reference_gaps", return_value=gaps), \
                     patch("odin_display.check_editor.QMessageBox.question", return_value=answer) as question:
                    CheckEditor._save_configuration(editor)
                self.assertEqual(question.call_count, int(bool(gaps)))
                self.assertEqual(editor._recover_saved_samples.call_count, expected)
                editor.accept.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
