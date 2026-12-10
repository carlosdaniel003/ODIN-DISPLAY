"""Startup presentation tests; no camera, weights or real desktop required."""
import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QRect, QThread
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QWidget

from odin_display.boot_splash import BootSplash, splash_geometry
from odin_display.startup import StartupSequence, prepare_startup


class SplashTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_geometry_and_render(self):
        for available in (QRect(0, 0, 1920, 1080), QRect(-1366, 0, 1366, 768),
                          QRect(0, 0, 800, 600)):
            rect = splash_geometry(available)
            self.assertTrue(available.contains(rect))
            self.assertAlmostEqual(rect.width() / rect.height(), 800 / 450, places=1)
        splash = BootSplash()
        try:
            splash.resize(640, 360)
            splash.set_progress(50, "PREPARANDO MÓDULOS DE SEGMENTOS")
            splash.show()
            self.app.processEvents()
            self.assertFalse(splash.grab().isNull())
            self.assertEqual(splash.progress, 50)
        finally:
            splash.hide()

    def test_preparation_does_not_load_weights(self):
        milestones = []
        with patch("odin_display.expert_registry.ExpertRegistry.load") as load, \
             patch("odin_display.segment_v3_reader.SegmentV3Reader._load") as segments:
            prepare_startup(lambda value, message: milestones.append(value))
            self.assertEqual(milestones, [0, 30, 50, 80])
            load.assert_not_called()
            segments.assert_not_called()

    def test_sequence_creates_window_on_gui_thread_after_worker(self):
        calls = []
        def prepare(progress):
            calls.append("prepare")
            progress(80, "PREPARANDO INTERFACE")

        def factory():
            self.assertEqual(QThread.currentThread(), self.app.thread())
            calls.append("window")
            return QWidget()

        sequence = StartupSequence(self.app, factory, prepare=prepare)
        try:
            sequence.start()
            sequence.start()
            for _ in range(100):
                if sequence.window is not None:
                    break
                QTest.qWait(10)
            self.assertEqual(calls, ["prepare", "window"])
            self.assertIsNotNone(sequence.window)
            self.assertEqual(sequence.splash.progress, 100)
            self.assertFalse(sequence.splash.isVisible())
            self.assertFalse(sequence.timer.isActive())
            self.assertTrue(sequence.window.isFullScreen())
        finally:
            sequence._wait_for_worker()
            sequence.splash.hide()
            if sequence.window is not None:
                sequence.window.close()
            sequence.deleteLater()
            self.app.processEvents()


if __name__ == "__main__":
    unittest.main()
