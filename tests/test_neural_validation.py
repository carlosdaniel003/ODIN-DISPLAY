import tempfile
from pathlib import Path
from types import SimpleNamespace
import unittest

import cv2
import numpy as np

from odin_display.neural_contract import CLASSES, DISPLAY_THRESHOLD
from odin_display.neural_dataset import scan
from odin_display.validate_hi import (training_index, regression_members,
                                     fresh_members, latency_stats, summarize)


def sample(n, label):
    return SimpleNamespace(digest=f"{n:064x}", label=label, path=f"image{n}.png")


def train_report():
    return {"schema":"odin-hi-expert-v2", "classes":list(CLASSES),
            "display_threshold":DISPLAY_THRESHOLD, "evaluation":"training_resubstitution",
            "images":[{"pixel_sha256":f"{i:064x}", "expected":name, "file":f"image{i}.png"}
                      for i,name in enumerate(CLASSES)]}


class NeuralValidationTests(unittest.TestCase):
    def test_report_and_regression_members(self):
        index = training_index(train_report())
        members, details = regression_members([sample(0,0),sample(1,2),sample(2,2),sample(4,0)],index)
        self.assertEqual([s.path for s in members],["image0.png","image2.png"])
        self.assertEqual(details["missing_training_images"],["image3.png"])
        self.assertEqual(details["label_conflicts"],["image1.png"])
        self.assertEqual(details["extra_dataset_images"],["image4.png"])

    def test_wrong_report_rejected(self):
        report = train_report()
        report["display_threshold"] = .5
        with self.assertRaises(ValueError):
            training_index(report)

    def test_fresh_excludes_known_pixels(self):
        index = training_index(train_report())
        members, excluded = fresh_members([sample(0,0),sample(4,1)],set(index))
        self.assertEqual([s.path for s in members],["image4.png"])
        self.assertEqual(excluded,["image0.png"])

    def test_uncertain_and_error_are_not_correct(self):
        rows = [{"folder":"HI","expected":"HI","displayed":"HI","elapsed_ms":1},
                {"folder":"OFF","expected":"OFF","displayed":"INCERTO","elapsed_ms":2},
                {"folder":"NG","expected":"DEFEITO","displayed":"ERRO","elapsed_ms":None}]
        report = summarize(rows)
        self.assertEqual(report["correct"],1)
        self.assertEqual(report["confusion_matrix"][3][4],1)
        self.assertEqual(report["confusion_matrix"][2][5],1)
        self.assertFalse(report["all_four_classes_correct"])
        self.assertEqual(report["classes"]["OUTRO_OK"]["accuracy"],None)
        self.assertEqual(len(report["errors"]),2)

    def test_full_coverage_required(self):
        rows = [{"folder":name,"expected":name,"displayed":name,"elapsed_ms":1}
                for name in CLASSES]
        self.assertTrue(summarize(rows)["all_four_classes_correct"])
        self.assertFalse(summarize(rows[:1])["all_four_classes_correct"])
        self.assertIsNone(summarize([])["accuracy"])

    def test_latency_statistics(self):
        self.assertIsNone(latency_stats([]))
        stats = latency_stats([1,2,3,4,5])
        self.assertEqual(stats["median_ms"],3)
        self.assertAlmostEqual(stats["p95_ms"],4.8)

    def test_camera_original_excluded_only_when_requested(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)/"01_OK_HI"
            folder.mkdir()
            for suffix, value in [("RECORTE",10),("ORIGINAL",20)]:
                raw = cv2.imencode(".png",np.full((24,80),value,np.uint8))[1].tobytes()
                (folder/f"ODIN_001_{suffix}.png").write_bytes(raw)
            self.assertEqual(len(scan(d)[0]),2)
            samples,_,audit = scan(d,skip_originals=True)
            self.assertEqual(len(samples),1)
            self.assertEqual(audit["skipped_originals"],["01_OK_HI/ODIN_001_ORIGINAL.png"])
