"""Read-only stress audit tests; fake predictors isolate reporting policy."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import json
import unittest
from unittest.mock import Mock, patch

import cv2
import numpy as np

from odin_display.audit_resilience import audit, load_batch, main
from odin_display.expert_registry import ExpertRegistry
from odin_display.generate_defects import digest
from odin_display.neural_evaluation import summarize
from odin_display.segment_geometry import SEGMENTS, SIZE


class ResilienceTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.dataset = self.root/"dataset"
        self.batch = self.root/"reports"/"synthetic_defects"/"lot"
        self.registry = Mock(wraps=ExpertRegistry())
        self.registry.available_checks = ExpertRegistry().available_checks
        self.registry.load.return_value = SimpleNamespace(input_size=SIZE)
        self.weights = {}
        for check in self.registry.available_checks:
            spec = self.registry.spec(check)
            path = self.root/spec.output_dir/spec.model_filename
            path.parent.mkdir(parents=True)
            path.write_bytes(check.encode())
            self.weights[check] = path
        self.source = "01_OK_HI/ok.png"
        self.source_hash = self.png(self.dataset/self.source,30)
        self.entries = []
        for i in range(5):
            file = f"02_NG_HI/{i}.png"
            before = [0]*30
            before[15]=before[16]=1
            after = before.copy()
            after[15]=after[16]=0
            self.entries.append({"file":file,"source":self.source,
                "source_pixel_sha256":self.source_hash,"pixel_sha256":self.png(self.batch/file,50+i),
                "mode":"HI","kind":"character_missing","segments":["3B","3C"],
                "source_states":before,"observed_states":after,
                "donor":None,"donor_pixel_sha256":None,"review_required":True})
        self.manifest = {"schema":"odin-synthetic-defects-v1","synthetic_only":True,
            "training_authorized":False,"independent_test":False,"size":[660,200],
            "segment_order":[s.name for s in SEGMENTS],"dataset":str(self.dataset),
            "images":self.entries,"generated":5,"by_mode":{"HI":5},
            "by_kind":{"character_missing":5}}
        self.save_manifest()

    @staticmethod
    def png(path, value):
        path.parent.mkdir(parents=True,exist_ok=True)
        image = np.full(SIZE,value,np.uint8)
        path.write_bytes(cv2.imencode(".png",image)[1].tobytes())
        return digest(image)

    def save_manifest(self):
        (self.batch/"manifest.json").write_text(json.dumps(self.manifest),encoding="utf-8")

    @staticmethod
    def evaluate(batch,samples,predictor,*,spec):
        labels = ("DEFEITO",spec.classes[0],"OUTRO_OK","OFF","INCERTO")
        return summarize([{"file":s.path,"folder":s.folder,"pixel_sha256":s.digest,
                           "expected":"DEFEITO","displayed":label,"elapsed_ms":2}
                          for s,label in zip(samples,labels)],spec=spec)

    def run_audit(self):
        return audit(self.batch,self.dataset,registry=self.registry,root=self.root)

    def test_counts_priority_and_read_only(self):
        before = {p:p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        with patch("odin_display.audit_resilience.evaluate",side_effect=self.evaluate):
            report = self.run_audit()
        self.assertEqual(report["planned_predictions"],25)
        self.assertEqual(report["completed_predictions"],25)
        self.assertEqual(len(report["priority_hi_files"]),5)
        self.assertFalse(report["training_authorized"])
        self.assertFalse(report["independent_test"])
        for model in report["models"]:
            self.assertEqual(model["summary"],{"total":5,"DEFEITO":1,"CHECK_INCORRETO":1,
                "OUTRO_OK":1,"OFF":1,"INCERTO":1,"ERRO":0,"detection_rate":.2})
            self.assertEqual(model["by_segment"]["3B"],model["summary"])
            self.assertEqual(len(model["priority_hi"]),5)
        self.assertEqual(report["final_errors"],[])
        self.assertEqual(self.registry.load.call_count,5)
        self.assertEqual(before,{p:p.read_bytes() for p in self.root.rglob("*") if p.is_file()})

    def test_tampered_image_or_source_stops_before_inference(self):
        self.png(self.batch/self.entries[0]["file"],99)
        with self.assertRaisesRegex(ValueError,"Candidato inválido"):
            self.run_audit()
        self.png(self.batch/self.entries[0]["file"],50)
        self.png(self.dataset/self.source,99)
        with self.assertRaisesRegex(ValueError,"Origem alterada"):
            self.run_audit()
        self.registry.load.assert_not_called()

    def test_missing_model_is_technical_not_a_detection(self):
        self.weights["BT"].unlink()
        with patch("odin_display.audit_resilience.evaluate",side_effect=self.evaluate):
            report = self.run_audit()
        self.assertIsNotNone(report["models"][1]["technical_error"])
        self.assertIsNone(report["models"][1]["summary"])
        self.assertEqual(report["completed_predictions"],20)

    def test_invalid_metadata_rejected(self):
        self.entries[0]["segments"]=["4D"]
        self.save_manifest()
        with self.assertRaisesRegex(ValueError,"Estados sintéticos"):
            load_batch(self.batch,self.dataset)

    def test_extra_file_rejected(self):
        self.png(self.batch/"02_NG_HI"/"extra.png",111)
        with self.assertRaisesRegex(ValueError,"Arquivos do lote"):
            load_batch(self.batch,self.dataset)

    def test_cli_report_is_exclusive(self):
        with patch("odin_display.audit_resilience.evaluate",side_effect=self.evaluate):
            report = self.run_audit()
        output = self.root/"reports"/"resilience"/"audit.json"
        argv = ["--batch",str(self.batch),"--dataset",str(self.dataset),"--report",str(output)]
        with patch("odin_display.audit_resilience.ROOT",self.root), \
             patch("odin_display.audit_resilience.audit",return_value=report) as run:
            self.assertEqual(main(argv),1)
            self.assertEqual(json.loads(output.read_text(encoding="utf-8")),report)
            before=output.read_bytes()
            self.assertEqual(main(argv),2)
            self.assertEqual(output.read_bytes(),before)
            run.assert_called_once()
