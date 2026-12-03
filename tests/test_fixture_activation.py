import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
from PyQt6.QtWidgets import QApplication, QMessageBox
from odin_display.inspection_panel import InspectionPanel
from odin_display.fixture_cycle import READY, EMPTY, LOCKED, ACTIVE, PRESENT, WAIT_EMPTY, UNKNOWN
from test_checks import plan, LIGHT, DARK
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
        self.assertTrue(p.fixture_toggle.isEnabled())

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

    def test_disable_while_locked_and_presence_uncertain(self):
        p=self.panel
        model=object()
        p.configure_fixture(model,self.key,lambda:None,True)
        p.fixture.state=LOCKED
        p.fixture.raw_presence=p.fixture.presence=UNKNOWN
        p._buttons()
        self.assertTrue(p.fixture_toggle.isEnabled())
        p.fixture_toggle.click()
        self.assertFalse(p.fixture_enabled)
        self.assertFalse(p.timer.isActive())
        self.assertTrue(p.start_button.isEnabled())
        self.assertIs(p.fixture_model,model)
        self.assertIn("MODO MANUAL",p.fixture_status.text())

    def test_disable_while_waiting_for_empty_then_reenable(self):
        p=self.panel
        p.configure_fixture(object(),self.key,lambda:None,True)
        self.assertEqual(p.fixture.state,WAIT_EMPTY)
        p.fixture_toggle.click()
        self.assertFalse(p.fixture_enabled)
        p.fixture_toggle.click()
        self.assertTrue(p.fixture_enabled)
        self.assertEqual(p.fixture.state,WAIT_EMPTY)
        for i in range(5):
            self.assertIsNone(p.fixture.observe(i,i*.11,PRESENT))
        self.assertFalse(p.fixture.can_sample())
        self.assertIsNone(p.sequence)

    def test_disable_without_camera(self):
        p=self.panel
        p.configure_fixture(object(),self.key,lambda:None,True)
        p.set_available(False)
        self.assertTrue(p.fixture_toggle.isEnabled())
        p.fixture_toggle.click()
        self.assertFalse(p.fixture_enabled)
        self.assertFalse(p.timer.isActive())
        self.assertFalse(p.start_button.isEnabled())
        p.set_available(True)
        self.assertTrue(p.start_button.isEnabled())

    def start_automatic(self):
        p=self.panel
        p.load_plan=lambda:(plan(),{})
        p.configure_fixture(object(),self.key,lambda:None,True)
        p.fixture.state=ACTIVE
        p.fixture.presence=p.fixture.raw_presence=PRESENT
        p.start(automatic=True)
        return p

    def test_disable_running_confirms_cancel_and_stops_timer(self):
        p=self.start_automatic()
        self.assertTrue(p.fixture_toggle.isEnabled())
        with patch("odin_display.inspection_panel.QMessageBox.question",return_value=QMessageBox.StandardButton.Yes) as ask:
            p.fixture_toggle.click()
            ask.assert_called_once()
        self.assertEqual(p.sequence.status,"CANCELADO")
        self.assertFalse(p.fixture_enabled)
        self.assertFalse(p.running)
        self.assertFalse(p.timer.isActive())
        self.assertTrue(p.start_button.isEnabled())
        p.start_button.click()
        self.assertEqual(p.sequence.start_mode,"manual_off")
        self.assertEqual(p.sequence.status,"ARMAR_OFF")

    def test_decline_disable_keeps_mode_but_resets_stability(self):
        p=self.start_automatic()
        p.sequence.feed(1,0,{"A":LIGHT,"B":DARK})
        with patch("odin_display.inspection_panel.QMessageBox.question",return_value=QMessageBox.StandardButton.No):
            p.fixture_toggle.click()
        self.assertTrue(p.fixture_enabled)
        self.assertTrue(p.fixture_toggle.isChecked())
        self.assertTrue(p.running)
        self.assertTrue(p.timer.isActive())
        self.assertEqual(p.sequence.count,0)
        self.assertFalse(p.start_button.isEnabled())

    def test_terminal_result_retained_on_manual_exit(self):
        p=self.start_automatic()
        for i in range(4):
            p.sequence.feed(i,i*.11,{"A":LIGHT,"B":DARK})
        for i in range(4):
            p.sequence.feed(i+10,.5+i*.11,{"A":DARK,"B":LIGHT})
        p.finish()
        self.assertEqual(p.sequence.status,"OK")
        p.fixture_toggle.click()
        self.assertEqual(p.sequence.status,"OK")
        self.assertTrue(p.start_button.isEnabled())
        self.assertFalse(p.timer.isActive())

    def test_unavailable_camera_does_not_auto_activate(self):
        p=self.panel
        p.set_available(False)
        p.configure_fixture(object(),self.key,lambda:None,True)
        self.assertFalse(p.fixture_enabled)
        self.assertTrue(p.fixture_required)
        self.assertFalse(p.timer.isActive())


    def test_automatic_start_and_recheck_discard_partial_results(self):
        p=self.panel
        p.load_plan=lambda:(plan(),{})
        p.configure_fixture(object(),self.key,lambda:None,True)
        p.fixture.state=ACTIVE
        p.fixture.presence=p.fixture.raw_presence=PRESENT
        p.start(automatic=True)
        self.assertEqual(p.sequence.start_mode,"fixture_present")
        self.assertEqual(p.sequence.status,"AGUARDANDO")
        for i in range(4):
            p.sequence.feed(i,i*.11,{"A":LIGHT,"B":DARK})
        self.assertEqual(p.sequence.results,["OK","PENDENTE"])
        p._restart_after_presence_gap(.5)
        self.assertEqual(p.sequence.results,["PENDENTE","PENDENTE"])
        self.assertEqual(p.sequence.index,0)
        self.assertEqual(p.reading_trace[-1]["previous_results"],["OK","PENDENTE"])

    def test_automatic_start_without_confirmed_presence_rejected(self):
        p=self.panel
        p.load_plan=lambda:(plan(),{})
        p.configure_fixture(object(),self.key,lambda:None,True)
        p.start(automatic=True)
        self.assertIsNone(p.sequence)

    def test_manual_start_still_requires_off(self):
        p=self.panel
        p.load_plan=lambda:(plan(),{})
        p.start()
        self.assertEqual(p.sequence.start_mode,"manual_off")
        self.assertEqual(p.sequence.status,"ARMAR_OFF")


    def test_valid_saved_checks_show_ready_after_clear_and_mode_exit(self):
        p=self.panel
        p.load_plan=lambda:(plan(),{})
        p.refresh_recipe_status()
        self.assertIn("CHECKS CONFIGURADOS",p.progress.text())
        self.assertIn("2 máscaras",p.progress.text())
        p.configure_fixture(object(),self.key,lambda:None,True)
        p.fixture_toggle.click()
        p.clear_result()
        self.assertIn("CHECKS CONFIGURADOS",p.progress.text())
        self.assertTrue(p.start_button.isEnabled())
        p.start_button.click()
        self.assertEqual(p.sequence.start_mode,"manual_off")

    def test_clearing_result_does_not_read_disk(self):
        p=self.panel
        p.load_plan=lambda:(plan(),{})
        p.refresh_recipe_status()
        with patch.object(p,"load_plan",side_effect=AssertionError("unexpected load")):
            p.clear_result()
        self.assertIn("CHECKS CONFIGURADOS",p.progress.text())

    def test_real_invalid_recipe_reports_specific_error(self):
        p=self.panel
        p.load_plan=lambda:(_ for _ in ()).throw(ValueError("Geometria alterada. Confira alinhamento."))
        p.refresh_recipe_status()
        self.assertIn("Geometria alterada",p.progress.text())
        self.assertNotIn("CHECKS CONFIGURADOS",p.progress.text())
        with patch("odin_display.inspection_panel.show_debug") as dialog:
            p.start_button.click()
            dialog.assert_called_once()
        self.assertIsNone(p.sequence)
        self.assertIn("Geometria alterada",p.last_debug)

    def test_ready_status_not_reused_after_geometry_change(self):
        p=self.panel
        p.load_plan=lambda:(plan(),{})
        p.refresh_recipe_status()
        self.key="changed"
        p.clear_result()
        self.assertNotIn("CHECKS CONFIGURADOS",p.progress.text())
