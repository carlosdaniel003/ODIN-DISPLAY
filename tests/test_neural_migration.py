"""Migration contract: the active window has no legacy judgment dependencies."""
import ast
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
from PyQt6.QtCore import QSettings
from PyQt6.QtGui import QImage, QColor
from PyQt6.QtWidgets import QApplication, QPushButton

from odin_display.expert_registry import ExpertRegistry
from odin_display.window import MainWindow
from odin_display.view_geometry import judgment_image


class NeuralMigrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.settings = QSettings(str(Path(self.directory.name)/"settings.ini"), QSettings.Format.IniFormat)
        self.settings.setValue("fixture/enabled", True)
        self.settings.setValue("inspection/legacy", "preserve")
        self.settings.sync()
        with patch("odin_display.window.QSettings", return_value=self.settings), \
             patch("odin_display.camera.CameraSession.devices", return_value=[]):
            self.window = MainWindow()
            self.window.refresh()
        self.addCleanup(self.close_window)

    def close_window(self):
        self.window.close()
        self.app.processEvents()

    def test_active_window_does_not_offer_legacy_inspection(self):
        self.assertFalse(hasattr(self.window,"inspection"))
        self.assertFalse(hasattr(self.window,"display_diagram"))
        texts = [button.text() for button in self.window.findChildren(QPushButton)]
        self.assertNotIn("Configurar CHECKS", texts)
        self.assertNotIn("Configurar suporte", texts)
        self.assertNotIn("Teste neural HI", texts)
        self.assertFalse(self.window.neural_live.timer.isActive())
        self.assertEqual(self.settings.value("inspection/legacy"),"preserve")
        self.assertTrue(self.settings.value("fixture/enabled", type=bool))

    def test_hi_bt_usb_fm_aux_registered_and_lazy_load(self):
        registry = ExpertRegistry()
        self.assertEqual(registry.available_checks, ("HI","BT","USB","FM","AUX"))
        self.assertEqual(registry.initial_check,"HI")
        predictor=object()
        with patch("odin_display.neural_inference.HiPredictor", return_value=predictor) as factory:
            self.assertIs(registry.load("HI"), predictor)
            factory.assert_called_once_with()
        with patch("odin_display.neural_inference.BtPredictor", return_value=predictor) as factory:
            self.assertIs(registry.load("BT"), predictor)
            factory.assert_called_once_with()
        with patch("odin_display.neural_inference.UsbPredictor", return_value=predictor) as factory:
            self.assertIs(registry.load("USB"), predictor)
            factory.assert_called_once_with()
        with patch("odin_display.neural_inference.FmPredictor", return_value=predictor) as factory:
            self.assertIs(registry.load("FM"), predictor)
            factory.assert_called_once_with()
        with patch("odin_display.neural_inference.AuxPredictor", return_value=predictor) as factory:
            self.assertIs(registry.load("AUX"), predictor)
            factory.assert_called_once_with()
        with patch("odin_display.neural_inference.HiPredictor", side_effect=ValueError("missing")):
            with self.assertRaisesRegex(ValueError,"missing"):
                registry.load("HI")

    def test_native_snapshot_and_missing_frame(self):
        window=self.window
        frame=QImage(100,40,QImage.Format.Format_RGB888)
        frame.fill(QColor(20,100,200))
        camera=Mock(active_id="usb", frame_id=7, requested_format="format", frame_received_at=12.5)
        camera.latest_image.return_value=frame
        window.camera=camera
        try:
            window._roi_size=(100,40)
            window.video.rotation=90
            window.video.roi=(0.1,0.2,0.5,0.5)
            token,crop,received=window._neural_snapshot()
            self.assertEqual(token,7)
            self.assertEqual(received,12.5)
            self.assertEqual(crop,judgment_image(frame,90,window.video.roi))
            camera.latest_image.assert_called_once_with(max_age=.5)
            camera.latest_image.return_value=None
            self.assertIsNone(window._neural_snapshot())
            camera.latest_image.return_value=frame
            window.video.selecting=True
            self.assertIsNone(window._neural_snapshot())
            window.video.selecting=False
            camera.active_id=None
            self.assertIsNone(window._neural_snapshot())
        finally:
            window.camera=window.video.camera

    def test_window_imports_are_independent_of_legacy_engine(self):
        source=Path(__file__).resolve().parents[1]/"odin_display"/"window.py"
        tree=ast.parse(source.read_text(encoding="utf-8"))
        forbidden={"checks","check_editor","recipe_store","reference_store","inspection_panel",
                   "display_diagram","fixture_dialog","fixture_model","fixture_reader","fixture_store",
                   "segment_reader","hybrid"}
        imported={node.module.split(".")[-1] for node in ast.walk(tree)
                  if isinstance(node,ast.ImportFrom) and node.module}
        self.assertFalse(forbidden & imported)

    def test_main_panel_starts_with_hi_and_no_fabricated_scores(self):
        panel=self.window.neural_panel
        self.assertEqual(panel.check_label.text(),"HI")
        self.assertIn("NÃO CARREGADO",panel.model_status.text())
        self.assertEqual(panel.result.text(),"AGUARDANDO CÂMERA")
        self.assertEqual(tuple(panel.bars),("HI","OUTRO_OK","DEFEITO","OFF"))
        self.assertTrue(all(bar.format()=="—" for bar in panel.bars.values()))
        self.assertEqual(panel.timing.text(),"Inferência: —")

    def test_camera_ready_starts_timer_without_immediate_load(self):
        with patch.object(self.window.experts,"load") as load:
            self.window._show_frame(660,200,1)
            load.assert_not_called()
        self.assertEqual(self.window.neural_panel.result.text(),"AGUARDANDO FRAME RECENTE")
        self.assertTrue(self.window.neural_live.timer.isActive())
        self.window._show_status("Câmera desconectada")
        self.assertEqual(self.window.neural_panel.result.text(),"AGUARDANDO CÂMERA")
        self.assertFalse(self.window.neural_live.timer.isActive())

    def test_no_legacy_preview_review_state(self):
        self.assertFalse(hasattr(self.window.video, "set_review_frame"))
        self.assertFalse(hasattr(self.window.video, "_review_frame"))

    def test_frozen_preview_is_separate_from_live_snapshot(self):
        window=self.window
        evidence=QImage(660,200,QImage.Format.Format_RGB888)
        evidence.fill(QColor(123,45,67))
        live=QImage(660,200,QImage.Format.Format_RGB888)
        live.fill(QColor(0,0,0))
        camera=Mock(active_id="usb",frame_id=7,requested_format="format",frame_received_at=12.5)
        camera.latest_image.return_value=live
        window.camera=camera
        try:
            window._roi_size=(660,200)
            window._set_frozen_frame(evidence)
            self.assertTrue(window.video.is_frozen)
            self.assertEqual(window.camera_heading.text(),"IMAGEM CONGELADA — NG")
            self.assertTrue(all(not button.isEnabled() for button in window._camera_buttons))
            self.assertEqual(window._neural_snapshot()[1],live)
            self.assertEqual(window.video._frozen_frame,evidence)
            window._show_status("Câmera desconectada")
            self.assertIs(window.stack.currentWidget(),window.video)
            self.assertTrue(window.video.is_frozen)
            window._set_frozen_frame(None)
            self.assertFalse(window.video.is_frozen)
            self.assertEqual(window.camera_heading.text(),"CÂMERA AO VIVO")
        finally:
            window.camera=window.video.camera
