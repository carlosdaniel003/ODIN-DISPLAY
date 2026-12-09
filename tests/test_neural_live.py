import os
import unittest
from unittest.mock import Mock

os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
from PyQt6.QtGui import QImage, QColor
from PyQt6.QtWidgets import QApplication
from odin_display.neural_live import NeuralLiveController
from odin_display.neural_result_panel import NeuralResultPanel
from odin_display.neural_inference import experimental_prediction


class NeuralLiveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])

    def setUp(self):
        self.panel=NeuralResultPanel()
        self.image=QImage(660,200,QImage.Format.Format_RGB888)
        self.image.fill(QColor(0,0,0))
        self.snapshot=Mock(return_value=(1,self.image))
        self.registry=Mock()
        self.predictor=self.registry.load_active.return_value
        self.predictor.input_size=(200,660)
        self.predictor.predict.return_value=experimental_prediction((.97,.01,.01,.01),5)
        self.live=NeuralLiveController(self.registry,self.snapshot,self.panel)
        self.addCleanup(self.panel.close)
        self.addCleanup(self.live.close)

    def start_and_read(self):
        self.live.start()
        self.live.sample()
        self.predictor.predict.assert_not_called()
        self.live.sample()
        self.predictor.predict.assert_not_called()
        self.snapshot.return_value=(2,self.image)
        self.live.sample()

    def test_automatic_load_once_and_distinct_frames(self):
        self.start_and_read()
        self.assertEqual(self.panel.result.text(),"HI IDENTIFICADO")
        self.live.sample()
        self.predictor.predict.assert_called_once_with(self.image)
        self.snapshot.return_value=(3,self.image)
        self.live.sample()
        self.assertEqual(self.predictor.predict.call_count,2)
        self.registry.load_active.assert_called_once_with()

    def test_no_frame_does_not_load_and_clears_old_result(self):
        self.snapshot.return_value=None
        self.live.start()
        self.live.sample()
        self.registry.load_active.assert_not_called()
        self.snapshot.return_value=(1,self.image)
        self.live.sample()
        self.snapshot.return_value=(2,self.image)
        self.live.sample()
        self.assertEqual(self.panel.result.text(),"HI IDENTIFICADO")
        self.snapshot.return_value=None
        self.live.sample()
        self.assertEqual(self.panel.result.text(),"AGUARDANDO FRAME RECENTE")
        self.assertEqual(self.panel.bars["HI"].format(),"—")

    def test_resume_requires_new_frame_and_reuses_model(self):
        self.start_and_read()
        self.live.pause("AJUSTANDO")
        self.live.sample()
        self.assertEqual(self.panel.bars["HI"].format(),"—")
        self.live.start(after_token=2)
        self.live.sample()
        self.predictor.predict.assert_called_once()
        self.snapshot.return_value=(3,self.image)
        self.live.sample()
        self.assertEqual(self.predictor.predict.call_count,2)
        self.registry.load_active.assert_called_once()

    def test_bad_crop_recovers_without_reload(self):
        self.start_and_read()
        self.snapshot.return_value=(3,QImage(661,200,QImage.Format.Format_RGB888))
        self.live.sample()
        self.assertIn("RECORTE INCOMPATÍVEL",self.panel.result.text())
        self.assertEqual(self.panel.bars["HI"].format(),"—")
        self.snapshot.return_value=(4,self.image)
        self.live.sample()
        self.assertEqual(self.panel.result.text(),"HI IDENTIFICADO")
        self.registry.load_active.assert_called_once()

    def test_missing_model_blocks_without_retry_loop(self):
        self.registry.load_active.side_effect=ValueError("modelo ausente")
        self.live.start()
        self.live.sample()
        self.live.sample()
        self.registry.load_active.assert_called_once()
        self.assertFalse(self.live.timer.isActive())
        self.assertIn("modelo ausente",self.panel.result.text())
        self.assertIn("INDISPONÍVEL",self.panel.model_status.text())

    def test_prediction_error_and_close(self):
        self.start_and_read()
        self.snapshot.return_value=(3,self.image)
        self.predictor.predict.side_effect=RuntimeError("falha")
        self.live.sample()
        self.assertFalse(self.live.timer.isActive())
        self.assertEqual(self.panel.bars["HI"].format(),"—")
        self.assertIn("falha",self.panel.result.text())
        self.live.close()
        self.assertIsNone(self.live.predictor)
        self.assertFalse(self.live.timer.isActive())
