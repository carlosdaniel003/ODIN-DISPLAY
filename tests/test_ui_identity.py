"""Identity regression: no Windows shell or camera is required."""
import os
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PyQt6.QtGui import QImage
from PyQt6.QtWidgets import QApplication

from odin_display.ui_identity import (
    ICON_SIZES, WINDOWS_APP_ID, application_icon, export_icon, configure_windows_identity,
)
from odin_display.windows_taskbar import taskbar_properties


class IdentityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_identity_and_ico(self):
        self.assertEqual(WINDOWS_APP_ID, "ODIN.Display.Inspection")
        icon = application_icon()
        self.assertFalse(icon.isNull())
        with tempfile.TemporaryDirectory() as directory:
            data = export_icon(Path(directory) / "display.ico").read_bytes()
            self.assertEqual(struct.unpack_from("<HHH", data), (0, 1, len(ICON_SIZES)))
            for index, size in enumerate(ICON_SIZES):
                w, h, _, _, planes, depth, length, offset = struct.unpack_from(
                    "<BBBBHHII", data, 6 + 16 * index)
                self.assertEqual((w or 256, h or 256, planes, depth), (size, size, 1, 32))
                image = QImage.fromData(data[offset:offset+length], "PNG")
                self.assertEqual((image.width(), image.height()), (size, size))
                self.assertTrue(image.hasAlphaChannel())
                self.assertEqual(image.pixelColor(0, 0).alpha(), 0)

    def test_windows_identity_and_relaunch(self):
        with patch("odin_display.ui_identity.sys.platform", "win32"), \
             patch("odin_display.ui_identity._set_windows_app_id", return_value=0) as call:
            self.assertTrue(configure_windows_identity())
            call.assert_called_once_with(WINDOWS_APP_ID)
        props = dict(taskbar_properties(Path("display.ico"), Path("python.exe"), Path("main.py")))
        self.assertEqual(props[5], WINDOWS_APP_ID)
        self.assertEqual(props[3], "display.ico,0")
        self.assertIn("main.py", props[2])

    def test_non_windows_skips_shell(self):
        with patch("odin_display.ui_identity.sys.platform", "linux"), \
             patch("odin_display.ui_identity._set_windows_app_id") as call:
            self.assertFalse(configure_windows_identity())
            call.assert_not_called()


if __name__ == "__main__":
    unittest.main()
