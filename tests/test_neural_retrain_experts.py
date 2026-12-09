"""Offline batch policy tests, with training and prediction isolated."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import cv2
import numpy as np

from odin_display.expert_registry import ExpertRegistry, MODEL_NAMES
from odin_display.neural_dataset import scan
from odin_display.neural_evaluation import summarize
from odin_display.retrain_experts import run_batch, next_output


class ExpertRetrainingTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.dataset = self.root / "dataset"
        self.registry = ExpertRegistry()
        self.rows = []
        self.active = {}
        for i, folder in enumerate(("01_OK_HI","01_OK_BT","01_OK_USB",
                                    "01_OK_FM","01_OK_AUX","01_OK_OFF","02_NG_USB")):
            path = self.dataset / folder / "crop.png"
            path.parent.mkdir(parents=True)
            path.write_bytes(cv2.imencode(".png",np.full((24,80),30*i,np.uint8))[1].tobytes())
        for check in self.registry.available_checks:
            spec = self.registry.spec(check)
            path = self.root / spec.output_dir / spec.model_filename
            path.parent.mkdir(parents=True)
            path.write_bytes(check.encode())
            self.active[check] = path
            samples, _, _ = scan(self.dataset, spec=spec, skip_originals=True)
            images = [{"file":s.path, "folder":s.folder, "pixel_sha256":s.digest,
                       "expected":spec.classes[s.label],
                       "displayed":"INCERTO" if check=="USB" and s.label==2 else spec.classes[s.label]}
                      for s in samples]
            self.rows.append({"check":check,"model":MODEL_NAMES[check],
                              "architecture":spec.architecture,"model_path":str(path),
                              "model_sha256":sha256(path.read_bytes()).hexdigest(),
                              "technical_error":None,
                              "action":"RETREINAR" if check=="USB" else "PRESERVAR",
                              "evaluation":summarize(images,spec=spec)})
        self.report = {"schema":"odin-expert-audit-v1","evaluation":"current_dataset",
                       "display_threshold":.9,"dataset":str(self.dataset),
                       "models":self.rows,
                       "actions":{"PRESERVAR":["HI","BT","FM","AUX"],
                                  "RETREINAR":["USB"],"VERIFICAR":[]}}

    @staticmethod
    def train(samples, unique, audit, output, epochs, seed, batch_size, *, spec):
        output.mkdir(parents=True, exist_ok=False)
        (output/spec.model_filename).write_bytes(b"candidate")
        (output/"report.json").write_text("{}",encoding="utf-8")
        return {"epochs_run":5,"best_epoch":5,"all_folders_display_100_percent":True}

    @staticmethod
    def evaluate(dataset, samples, path, spec):
        return summarize([{"file":s.path,"folder":s.folder,"pixel_sha256":s.digest,
                           "expected":spec.classes[s.label],"displayed":spec.classes[s.label]}
                          for s in samples],spec=spec)

    def run_lot(self):
        return run_batch(self.report,self.dataset,registry=self.registry,root=self.root)

    def test_only_selected_trained_and_validated(self):
        before = {k:p.read_bytes() for k,p in self.active.items()}
        with patch("odin_display.retrain_experts.train",side_effect=self.train) as train, \
             patch("odin_display.retrain_experts.validate_candidate",side_effect=self.evaluate) as validate:
            result = self.run_lot()
        train.assert_called_once()
        validate.assert_called_once()
        usb = result["models"][2]
        self.assertEqual(usb["status"],"CANDIDATO_VALIDADO")
        self.assertEqual(usb["candidate_model"],"USB V3")
        self.assertEqual(usb["evaluation"]["correct"],7)
        self.assertFalse(result["activated"])
        self.assertEqual(result["final_errors"],[])
        self.assertEqual(before,{k:p.read_bytes() for k,p in self.active.items()})
        self.assertTrue(all(r["status"]=="PRESERVADO" for r in result["models"] if r["check"]!="USB"))

    def test_stale_dataset_or_weights_rejected_before_training(self):
        path = self.active["FM"]
        with patch("odin_display.retrain_experts.train") as train:
            path.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError,"modelo ativo mudou"):
                self.run_lot()
            path.write_bytes(b"FM")
            (self.dataset/"02_NG_USB"/"extra.png").write_bytes(
                cv2.imencode(".png",np.full((24,80),250,np.uint8))[1].tobytes())
            with self.assertRaisesRegex(ValueError,"Dataset mudou"):
                self.run_lot()
            train.assert_not_called()

    def test_technical_issue_blocks_batch(self):
        self.rows[-1]["technical_error"]="modelo ausente"
        with patch("odin_display.retrain_experts.train") as train:
            with self.assertRaisesRegex(ValueError,"problema técnico"):
                self.run_lot()
            train.assert_not_called()

    def test_failed_candidate_validation_not_approved(self):
        def incorrect(dataset,samples,path,spec):
            rows = [{"folder":s.folder,"file":s.path,"expected":spec.classes[s.label],
                     "displayed":"INCERTO"} for s in samples]
            return summarize(rows,spec=spec)
        with patch("odin_display.retrain_experts.train",side_effect=self.train), \
             patch("odin_display.retrain_experts.validate_candidate",side_effect=incorrect):
            result = self.run_lot()
        self.assertEqual(result["models"][2]["status"],"META_NAO_ATINGIDA")
        self.assertFalse(result["activated"])

    def test_existing_candidates_preserved(self):
        spec = self.registry.spec("USB")
        existing = self.root / "reports" / "usb_v3"
        existing.mkdir()
        (existing/spec.model_filename).write_bytes(b"previous")
        self.assertEqual(next_output(self.root,spec).name,"usb_v4")
        with patch("odin_display.retrain_experts.train",side_effect=self.train), \
             patch("odin_display.retrain_experts.validate_candidate",side_effect=self.evaluate):
            result = self.run_lot()
        self.assertEqual(result["models"][2]["candidate_model"],"USB V4")
        self.assertEqual((existing/spec.model_filename).read_bytes(),b"previous")

    def test_all_preserved_never_train(self):
        for row in self.rows:
            row["action"]="PRESERVAR"
            for image in row["evaluation"]["images"]:
                image["displayed"]=image["expected"]
        self.report["actions"]={"PRESERVAR":list(self.registry.available_checks),
                                "RETREINAR":[],"VERIFICAR":[]}
        with patch("odin_display.retrain_experts.train") as train:
            result=self.run_lot()
        train.assert_not_called()
        self.assertTrue(all(r["status"]=="PRESERVADO" for r in result["models"]))
