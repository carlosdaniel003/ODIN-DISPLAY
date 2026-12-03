import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
from PyQt6.QtWidgets import QApplication
from odin_display.inspection_panel import InspectionPanel
from odin_display.fixture_cycle import READY, EMPTY, LOCKED
from odin_display.checks import new_plan


class FixtureActivationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])

    def setUp(self):
        self.key="camera-crop"
        self.panel=InspectionPanel(lambda:(new_plan(),{}),lambda:None,lambda:self.key)
        self.panel.set_available(True)

    def tearDown(self):
        self.panel.timer.stop()
        self.panel.close()
        self.panel.deleteLater()
        self.app.processEvents()

    def test_save_does_not_activate_then_user_can_select(self):
        p=self.panel
        p.configure_fixture(object(),self.key,lambda:None,False)
        self.assertTrue(p.fixture_toggle.isEnabled())
        self.assertFalse(p.fixture_toggle.isChecked())
        self.assertIn("SUPORTE CONFIGURADO",p.fixture_status.text())
        p.fixture_toggle.click()
        self.assertTrue(p.fixture_enabled)
        self.assertTrue(p.fixture_toggle.isChecked())
        self.assertIn("CICLO AUTOMÁTICO ATIVO",p.fixture_status.text())
        self.assertFalse(p.fixture_toggle.isEnabled())

    def test_invalid_configuration_explains_reason(self):
        p=self.panel
        p.configure_fixture(None,self.key,lambda:None,True,error="Contraste insuficiente")
        self.assertFalse(p.fixture_enabled)
        self.assertTrue(p.fixture_required)
        self.assertFalse(p.start_button.isEnabled())
        self.assertTrue(p.fixture_toggle.isEnabled())
        self.assertIn("Contraste insuficiente",p.fixture_status.text())
        with patch("odin_display.inspection_panel.QMessageBox.information") as info:
            p.fixture_toggle.click()
            info.assert_called_once()
        self.assertFalse(p.fixture_toggle.isChecked())

    def test_stale_crop_rejected(self):
        p=self.panel
        p.configure_fixture(object(),self.key,lambda:None,False)
        self.key="changed"
        with patch("odin_display.inspection_panel.QMessageBox.information") as info:
            p.fixture_toggle.click()
            info.assert_called_once()
        self.assertFalse(p.fixture_enabled)
        self.assertIn("recorte mudou",p.fixture_status.text())

    def test_active_lock_and_disable_after_removal(self):
        p=self.panel
        p.configure_fixture(object(),self.key,lambda:None,True)
        p.fixture.state=LOCKED
        p._buttons()
        self.assertFalse(p.fixture_toggle.isEnabled())
        p.fixture_toggle.setChecked(False)
        self.assertTrue(p.fixture_toggle.isChecked())
        p.fixture.state=READY
        p.fixture.raw_presence=p.fixture.presence=EMPTY
        p._buttons()
        self.assertTrue(p.fixture_toggle.isEnabled())
        p.fixture_toggle.click()
        self.assertFalse(p.fixture_enabled)
        self.assertFalse(p.timer.isActive())
        self.assertTrue(p.start_button.isEnabled())

    def test_unavailable_camera_does_not_auto_activate(self):
        p=self.panel
        p.set_available(False)
        p.configure_fixture(object(),self.key,lambda:None,True)
        self.assertFalse(p.fixture_enabled)
        self.assertTrue(p.fixture_required)
        self.assertFalse(p.timer.isActive())
