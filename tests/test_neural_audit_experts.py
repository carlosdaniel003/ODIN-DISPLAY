"""Regression coverage for read-only multi-expert auditing."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import cv2
import numpy as np

from odin_display.audit_experts import audit_all, main
from odin_display.expert_registry import ExpertRegistry
from odin_display.neural_evaluation import summarize


class ExpertAuditTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.dataset = self.root / "dataset"
        self.registry = Mock(wraps=ExpertRegistry())
        self.registry.available_checks = ExpertRegistry().available_checks
        self.registry.load.return_value = SimpleNamespace(input_size=(24,80))
        for index, folder in enumerate(("01_OK_HI","01_OK_BT","01_OK_USB",
                                        "01_OK_FM","01_OK_AUX","01_OK_OFF","02_NG_USB")):
            path = self.dataset / folder / "crop.png"
            path.parent.mkdir(parents=True)
            path.write_bytes(cv2.imencode(".png",np.full((24,80),index*30,np.uint8))[1].tobytes())
        self.weights = {}
        for check in self.registry.available_checks:
            spec = self.registry.spec(check)
            path = self.root / spec.output_dir / spec.model_filename
            path.parent.mkdir(parents=True)
            path.write_bytes(check.encode())
            self.weights[check] = path

    @staticmethod
    def evaluate(dataset, samples, predictor, *, spec):
        rows = []
        for sample in samples:
            expected = spec.classes[sample.label]
            displayed = expected
            if spec.classes[0] == "USB" and expected == "DEFEITO":
                displayed = "INCERTO"
            rows.append({"file":sample.path,"folder":sample.folder,
                         "expected":expected,"displayed":displayed,"elapsed_ms":1})
        return summarize(rows,spec=spec)

    def test_selective_retraining_and_preservation(self):
        before = {check:path.read_bytes() for check,path in self.weights.items()}
        with patch("odin_display.audit_experts.evaluate",side_effect=self.evaluate):
            report = audit_all(self.dataset,registry=self.registry,root=self.root)
        self.assertEqual(report["actions"],{"PRESERVAR":["HI","BT","FM","AUX"],
                                            "RETREINAR":["USB"],"VERIFICAR":[]})
        usb = report["models"][2]
        self.assertEqual(usb["uncertain_count"],1)
        self.assertEqual(usb["evaluation"]["errors"][0]["file"],"02_NG_USB/crop.png")
        self.assertEqual(usb["evaluation"]["confusion_matrix"][2][4],1)
        self.assertEqual(self.registry.load.call_count,5)
        self.assertFalse(report["production_approved"])
        self.assertEqual(before,{check:path.read_bytes() for check,path in self.weights.items()})

    def test_missing_weights_do_not_stop_other_experts(self):
        self.weights["BT"].unlink()
        with patch("odin_display.audit_experts.evaluate",side_effect=self.evaluate):
            report = audit_all(self.dataset,registry=self.registry,root=self.root)
        self.assertEqual(report["actions"]["VERIFICAR"],["BT"])
        self.assertEqual(report["actions"]["RETREINAR"],["USB"])
        self.assertEqual(self.registry.load.call_count,4)
        self.assertIsNone(report["models"][1]["evaluation"])

    def test_inference_error_is_not_retraining_recommendation(self):
        def failed(dataset,samples,predictor,*,spec):
            rows = [{"file":s.path,"folder":s.folder,"expected":spec.classes[s.label],
                     "displayed":"ERRO","elapsed_ms":None} for s in samples]
            return summarize(rows,spec=spec)
        with patch("odin_display.audit_experts.evaluate",side_effect=failed):
            report = audit_all(self.dataset,registry=self.registry,root=self.root)
        self.assertEqual(report["actions"]["VERIFICAR"],list(self.registry.available_checks))
        self.assertEqual(report["actions"]["RETREINAR"],[])

    def test_conflicting_pixels_never_preserve_invalid_dataset(self):
        # HI and AUX are different labels for their corresponding experts.
        (self.dataset/"01_OK_AUX"/"crop.png").write_bytes(
            (self.dataset/"01_OK_HI"/"crop.png").read_bytes())
        with patch("odin_display.audit_experts.evaluate",side_effect=self.evaluate):
            report = audit_all(self.dataset,registry=self.registry,root=self.root)
        self.assertIn("HI",report["actions"]["VERIFICAR"])
        self.assertIn("AUX",report["actions"]["VERIFICAR"])

    def test_cli_report_and_no_overwrite(self):
        with patch("odin_display.audit_experts.evaluate",side_effect=self.evaluate):
            report = audit_all(self.dataset,registry=self.registry,root=self.root)
        path = self.root/"audit.json"
        args = ["--dataset",str(self.dataset),"--report",str(path)]
        with patch("odin_display.audit_experts.audit_all",return_value=report) as run:
            self.assertEqual(main(args),1)
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")),report)
            before = path.read_bytes()
            self.assertEqual(main(args),2)
            self.assertEqual(path.read_bytes(),before)
            run.assert_called_once()
