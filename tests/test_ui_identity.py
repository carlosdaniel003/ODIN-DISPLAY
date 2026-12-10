"""Identity regression: no Windows shell or camera is required."""
import os
from pathlib import Path
import struct
import sys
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
from odin_display.windows_shortcut import create_shortcut
from odin_display import ui_identity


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

    def test_shortcut_installer_uses_native_api(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            pythonw = root / "pythonw.exe"
            pythonw.touch()
            icon = root / "display.ico"
            with patch.object(ui_identity.sys, "platform", "win32"), \
                 patch.object(ui_identity.sys, "executable", str(root / "python.exe")), \
                 patch.object(ui_identity, "ROOT", root), \
                 patch.object(ui_identity, "_desktop_directory", return_value=root), \
                 patch.object(ui_identity, "export_icon", return_value=icon), \
                 patch.object(ui_identity, "create_shortcut") as native:
                destination = ui_identity.install_desktop_shortcut()
                self.assertEqual(destination, root / "ODIN - DISPLAY.lnk")
                self.assertEqual(native.call_args.kwargs["target"], pythonw)
                self.assertEqual(native.call_args.kwargs["icon"], icon.resolve())
                self.assertEqual(native.call_args.kwargs["working_directory"], root)
                self.assertIn("main.py", native.call_args.kwargs["arguments"])

    @unittest.skipUnless(sys.platform == "win32", "Windows Shell required")
    def test_native_shortcut_in_temporary_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            icon = export_icon(root / "display.ico")
            path = root / "test.lnk"
            create_shortcut(path, target=Path(sys.executable), arguments="-V",
                            working_directory=root, icon=icon, description="ODIN test")
            self.assertTrue(path.is_file())
            self.assertEqual(path.read_bytes()[:4], struct.pack("<I", 76))


if __name__ == "__main__":
    unittest.main()
