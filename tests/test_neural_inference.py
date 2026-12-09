import importlib.util
import os
from pathlib import Path
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
import numpy as np
from PyQt6.QtGui import QImage, QColor
from PyQt6.QtWidgets import QApplication

from odin_display.neural_inference import value_plane,experimental_prediction,HiPredictor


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

    def test_old_three_scores_rejected(self):
        with self.assertRaises(ValueError):
            experimental_prediction((.95,.03,.02),1)

    @unittest.skipUnless(importlib.util.find_spec("torch"),"optional PyTorch")
    def test_v1_checkpoint_rejected(self):
        import torch
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"v1.pt"
            torch.save({"architecture":"HiExpertV1","classes":("HI","OUTRO_OK","DEFEITO"),
                        "experimental_only":True},path)
            with self.assertRaisesRegex(ValueError,"HI V2"):
                HiPredictor(path)
