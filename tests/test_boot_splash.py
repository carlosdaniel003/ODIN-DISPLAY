"""Startup presentation tests; no camera, weights or real desktop required."""
import os
import unittest
from unittest.mock import patch, PropertyMock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QRect, QThread, pyqtSignal
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QWidget

from odin_display.boot_splash import BootSplash, splash_geometry
from odin_display.startup import StartupSequence, prepare_startup
from odin_display.window import MainWindow
from PyQt6.QtTest import QSignalSpy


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

        class FakeWindow(QWidget):
            startup_camera_ready = pyqtSignal(bool)
            startup_reading_ready = pyqtSignal(bool)

            def begin_startup_camera(self):
                calls.append("camera")

            def begin_startup_reading(self):
                calls.append("reading")

            def finish_startup_camera(self):
                calls.append("finish")

        def factory():
            self.assertEqual(QThread.currentThread(), self.app.thread())
            calls.append("window")
            return FakeWindow()

        sequence = StartupSequence(self.app, factory, prepare=prepare)
        try:
            sequence.start()
            sequence.start()
            for _ in range(100):
                if sequence.window is not None:
                    break
                QTest.qWait(10)
            self.assertEqual(calls, ["prepare", "window", "camera"])
            self.assertIsNotNone(sequence.window)
            self.assertTrue(sequence.splash.isVisible())
            self.assertFalse(sequence.window.isVisible())
            self.assertEqual(sequence.splash.progress, 90)
            sequence.window.startup_camera_ready.emit(True)
            self.app.processEvents()
            self.assertEqual(calls, ["prepare", "window", "camera", "reading"])
            self.assertEqual(sequence.splash.progress,95)
            self.assertFalse(sequence.window.isVisible())
            sequence.window.startup_reading_ready.emit(True)
            self.app.processEvents()
            self.assertEqual(calls, ["prepare", "window", "camera", "reading", "finish"])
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

    def test_camera_deadline_releases_splash_once_without_reopening(self):
        calls = []

        class PendingWindow(QWidget):
            startup_camera_ready = pyqtSignal(bool)
            startup_reading_ready = pyqtSignal(bool)

            def begin_startup_camera(self):
                calls.append("camera")

            def begin_startup_reading(self):
                calls.append("reading")

            def finish_startup_camera(self):
                calls.append("finish")

        sequence = StartupSequence(self.app, PendingWindow, prepare=lambda progress: None)
        try:
            sequence.start()
            for _ in range(100):
                if sequence.window is not None:
                    break
                QTest.qWait(10)
            self.assertIsNotNone(sequence.window)
            self.assertTrue(sequence.splash.isVisible())
            sequence._camera_deadline()
            sequence.window.startup_camera_ready.emit(True)
            self.app.processEvents()
            self.assertEqual(calls, ["camera", "finish"])
            self.assertFalse(sequence.splash.camera_ready)
            self.assertFalse(sequence.splash.reading_ready)
            self.assertFalse(sequence.splash.isVisible())
            self.assertFalse(sequence._camera_wait.isActive())
            self.assertTrue(sequence.window.isFullScreen())
        finally:
            sequence._wait_for_worker()
            sequence.splash.hide()
            if sequence.window is not None:
                sequence.window.close()
            sequence.deleteLater()
            self.app.processEvents()

    def test_startup_without_camera_releases_splash(self):
        with patch("odin_display.camera.CameraSession.devices", return_value=[]):
            window = MainWindow(prepare_camera=True)
            try:
                ready = QSignalSpy(window.startup_camera_ready)
                window.begin_startup_camera()
                self.assertEqual(len(ready), 1)
                self.assertFalse(ready[0][0])
                window.finish_startup_camera()
                self.assertFalse(window.neural_live.timer.isActive())
            finally:
                window.close()
                self.app.processEvents()

    def test_existing_session_reused_on_first_frame(self):
        with patch("odin_display.camera.CameraSession.devices", return_value=[]):
            window = MainWindow(prepare_camera=True)
            try:
                ready = QSignalSpy(window.startup_camera_ready)
                camera = window.camera
                with patch.object(window, "refresh") as refresh, \
                     patch.object(window, "_save_profile"), \
                     patch.object(window, "_resume_neural") as resume:
                    window.begin_startup_camera()
                    window.begin_startup_camera()
                    refresh.assert_called_once_with()
                    window._show_frame(660, 200, 42.)
                    self.assertEqual(len(ready), 1)
                    self.assertTrue(ready[0][0])
                    self.assertFalse(window.neural_live.timer.isActive())
                    with patch.object(type(camera), "active_id", new_callable=PropertyMock, return_value="usb"):
                        window.finish_startup_camera()
                        window.finish_startup_camera()
                    self.assertIs(window.camera, camera)
                    resume.assert_called_once_with()
                    refresh.assert_called_once_with()
            finally:
                window.close()
                self.app.processEvents()


if __name__ == "__main__":
    unittest.main()
