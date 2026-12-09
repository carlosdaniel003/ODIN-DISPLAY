import tempfile
from pathlib import Path
import unittest

import cv2
import numpy as np
from odin_display.neural_dataset import label_for,scan,validate_training


class NeuralDatasetTests(unittest.TestCase):
    def test_labels(self):
        self.assertEqual(label_for("01_OK_HI"),0)
        for folder in ("01_OK_AUX","01_OK_BT","01_OK_FM","01_OK_USB"):
            self.assertEqual(label_for(folder),1)
        for folder in ("02_NG_BT","02_NG_FM","02_NG_USB","02_NG_HI"):
            self.assertEqual(label_for(folder),2)
        self.assertEqual(label_for("01_OK_OFF"),3)
        self.assertIsNone(label_for("08_DEFEITOS_INEDITOS"))

    def write(self,root,folder,name,value,shape=(24,80)):
        p=root/folder/name
        p.parent.mkdir(exist_ok=True)
        p.write_bytes(cv2.imencode(".png",np.full(shape,value,np.uint8))[1].tobytes())

    def test_duplicate_and_all_folders(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            self.write(root,"01_OK_HI","a.png",10)
            self.write(root,"01_OK_HI","b.png",10)
            self.write(root,"01_OK_BT","a.png",20)
            self.write(root,"02_NG_BT","a.png",30)
            self.write(root,"01_OK_OFF","a.png",5)
            samples,unique,audit=scan(root)
            self.assertEqual((len(samples),len(unique)),(5,4))
            self.assertEqual(audit["unique_by_class"]["HI"],1)
            self.assertEqual(audit["unique_by_class"]["OFF"],1)
            validate_training(audit)

    def test_conflicting_pixels_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            self.write(root,"01_OK_HI","a.png",10)
            self.write(root,"02_NG_BT","a.png",10)
            with self.assertRaises(ValueError):
                scan(root)

    def test_mixed_sizes_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            self.write(root,"01_OK_HI","a.png",10)
            self.write(root,"01_OK_BT","a.png",20,(40,80))
            self.write(root,"02_NG_BT","a.png",30)
            with self.assertRaises(ValueError):
                validate_training(scan(root)[2])

    def test_missing_off_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            self.write(root,"01_OK_HI","a.png",10)
            self.write(root,"01_OK_BT","a.png",20)
            self.write(root,"02_NG_BT","a.png",30)
            with self.assertRaisesRegex(ValueError,"OFF"):
                validate_training(scan(root)[2])

    def test_off_conflict_with_hi_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            self.write(root,"01_OK_HI","a.png",10)
            self.write(root,"01_OK_OFF","a.png",10)
            with self.assertRaises(ValueError):
                scan(root)
