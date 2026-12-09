import importlib.util
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
import numpy as np
from PyQt6.QtGui import QImage, QColor
from PyQt6.QtWidgets import QApplication

from odin_display.neural_inference import value_plane,experimental_prediction,HiPredictor
from odin_display.neural_test_dialog import NeuralTestDialog


class NeuralInferenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])

    def test_rgb_max_and_padding(self):
        image=QImage(5,2,QImage.Format.Format_RGB888)
        image.fill(QColor(10,30,20))
        image.setPixelColor(4,1,QColor(80,20,10))
        expected=np.full((2,5),30,np.uint8)
        expected[1,4]=80
        np.testing.assert_array_equal(value_plane(image),expected)

    def test_display_threshold(self):
        self.assertEqual(experimental_prediction((.95,.02,.02,.01),1).label,"HI")
        self.assertEqual(experimental_prediction((.60,.20,.10,.10),1).label,"INCERTO")
        self.assertEqual(experimental_prediction((.01,.01,.97,.01),1).label,"DEFEITO")
        self.assertEqual(experimental_prediction((.01,.01,.01,.97),1).label,"OFF")

    def test_nonfinite_rejected(self):
        with self.assertRaises(ValueError):
            experimental_prediction((float("nan"),0,0,1),1)

    def test_missing_model(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):
                HiPredictor(Path(d)/"missing.pt")

    @unittest.skipUnless(importlib.util.find_spec("torch"),"optional PyTorch")
    def test_checkpoint_and_size(self):
        import torch
        from odin_display.neural_model import HiExpert
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"hi.pt"
            torch.save({"architecture":"HiExpertV2","state_dict":HiExpert().state_dict(),
                        "classes":("HI","OUTRO_OK","DEFEITO","OFF"),"input_size":[32,80],
                        "experimental_only":True},path)
            predictor=HiPredictor(path)
            image=QImage(80,32,QImage.Format.Format_RGB888)
            image.fill(QColor(0,0,0))
            scores=predictor.predict(image).scores
            self.assertEqual(len(scores),4)
            self.assertAlmostEqual(sum(scores),1,places=5)
            with self.assertRaises(ValueError):
                predictor.predict(QImage(81,32,QImage.Format.Format_RGB888))

    def test_duplicate_frame_and_loss(self):
        image=QImage(80,32,QImage.Format.Format_RGB888)
        image.fill(QColor(0,0,0))
        snapshot=Mock(return_value=(1,image))
        predictor=Mock()
        predictor.predict.return_value=experimental_prediction((.97,.01,.01,.01),2)
        dialog=NeuralTestDialog(snapshot,predictor)
        try:
            dialog.show()
            dialog.timer.stop()
            dialog.sample()
            dialog.sample()
            self.assertEqual(predictor.predict.call_count,1)
            self.assertEqual(dialog.reading.result.text(),"HI IDENTIFICADO")
            snapshot.return_value=None
            dialog.sample()
            self.assertEqual(dialog.reading.bars["HI"].format(),"—")
            self.assertNotIn("HI IDENTIFICADO",dialog.reading.result.text())
        finally:
            dialog.reject()

    def test_failure_clears_previous_scores(self):
        image=QImage(80,32,QImage.Format.Format_RGB888)
        snapshot=Mock(return_value=(1,image))
        predictor=Mock()
        predictor.predict.return_value=experimental_prediction((.97,.01,.01,.01),2)
        dialog=NeuralTestDialog(snapshot,predictor)
        try:
            dialog.show()
            dialog.sample()
            snapshot.return_value=(2,image)
            predictor.predict.side_effect=ValueError("geometry")
            dialog.sample()
            self.assertFalse(dialog.timer.isActive())
            self.assertEqual(dialog.reading.bars["HI"].format(),"—")
            self.assertIn("geometry",dialog.reading.result.text())
        finally:
            dialog.reject()

    def test_old_three_scores_rejected(self):
        with self.assertRaises(ValueError):
            experimental_prediction((.95,.03,.02),1)

    def test_off_label_in_dialog(self):
        image=QImage(80,32,QImage.Format.Format_RGB888)
        image.fill(QColor(0,0,0))
        snapshot=Mock(return_value=(1,image))
        predictor=Mock()
        predictor.predict.return_value=experimental_prediction((.01,.01,.01,.97),2)
        dialog=NeuralTestDialog(snapshot,predictor)
        try:
            dialog.show()
            dialog.timer.stop()
            dialog.sample()
            self.assertEqual(dialog.reading.result.text(),"PLACA DESLIGADA")
            self.assertEqual(dialog.reading.bars["OFF"].format(),"97.00%")
            self.assertEqual(dialog._history[-1]["label"],"OFF")
        finally:
            dialog.reject()

    @unittest.skipUnless(importlib.util.find_spec("torch"),"optional PyTorch")
    def test_v1_checkpoint_rejected(self):
        import torch
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"v1.pt"
            torch.save({"architecture":"HiExpertV1","classes":("HI","OUTRO_OK","DEFEITO"),
                        "experimental_only":True},path)
            with self.assertRaisesRegex(ValueError,"HI V2"):
                HiPredictor(path)
