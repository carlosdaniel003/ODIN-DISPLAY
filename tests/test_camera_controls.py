"""Regression for camera controls with the actual PyQt6 enum and mocked hardware."""
import unittest
from unittest.mock import Mock

from PyQt6.QtMultimedia import QCamera
from odin_display.camera import CameraSession


class CameraControlsTests(unittest.TestCase):
    def test_control_queries_and_exposure_with_actual_enum(self):
        session = Mock()
        session._native_focus = None
        session._native_focus_error = None
        session._qt_controls.side_effect = lambda: CameraSession._qt_controls(session)
        camera = session._camera
        camera.supportedFeatures.return_value = QCamera.Feature.ExposureCompensation
        camera.isFocusModeSupported.return_value = True
        camera.focusMode.return_value = QCamera.FocusMode.FocusModeAuto
        camera.focusDistance.return_value = 0.5
        camera.exposureCompensation.return_value = 0.0
        values = CameraSession.controls(session)
        self.assertTrue(values["exposure_supported"])
        self.assertTrue(values["auto_focus"])
        self.assertFalse(values["manual_focus"])
        self.assertFalse(values["focus_target_supported"])
        CameraSession.set_exposure(session, 0.25)
        camera.setExposureCompensation.assert_called_once_with(0.25)

    def test_first_focus_application_with_actual_enum(self):
        session = Mock()
        session._native_focus = None
        session._native_focus_error = None
        session._qt_controls.side_effect = lambda: CameraSession._qt_controls(session)
        session._camera.supportedFeatures.return_value = QCamera.Feature.ExposureCompensation
        session._camera.isFocusModeSupported.return_value = True
        session._camera.focusMode.return_value = QCamera.FocusMode.FocusModeAuto
        session._camera.focusDistance.return_value = 0.5
        session._camera.exposureCompensation.return_value = 0.0
        session.controls.side_effect = lambda: CameraSession.controls(session)
        CameraSession.apply_focus(session, {"mode":"auto"}, (.4,.6))
        session._camera.setFocusMode.assert_called_once_with(QCamera.FocusMode.FocusModeAuto)
        session._camera.setCustomFocusPoint.assert_not_called()
        self.assertIn("área definida pelo driver", session._focus_description)
