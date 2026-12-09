"""Regression and checkpoint validation on a small real-code fixture."""
from pathlib import Path
from tempfile import TemporaryDirectory
import importlib.util
import json
import unittest

import cv2
import numpy as np
from odin_display.segment_annotation_store import AnnotationStore,generate_all
from odin_display.segment_geometry import SEGMENTS,SIZE,bounds
from odin_display.segment_training_data import read_samples
from odin_display.train_segments import train,summarize
from odin_display.audit_segments import audit,check_baseline,evaluate_expected
from odin_display.segment_inference import SegmentPredictor


@unittest.skipUnless(importlib.util.find_spec("torch") is not None,"PyTorch não instalado")
class SegmentAuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        root=Path(cls.temp.name)
        cls.dataset=root/"dataset"
        cls.database=root/"reports"/"annotations.sqlite3"
        cls.output=root/"reports"/"segment_v1"
        image=np.full(SIZE,12,np.uint8)
        for s in SEGMENTS:
            if s.name in ("2B","2C","2E","2F","2G","3B","3C"):
                x,y,w,h=bounds(s)
                image[y:y+h,x:x+w]=240
        for name,values in (("01_OK_HI/a.png",image),("01_OK_OFF/b.png",np.zeros(SIZE,np.uint8))):
            path=cls.dataset/name
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_bytes(cv2.imencode(".png",values)[1].tobytes())
        store=AnnotationStore(cls.dataset,cls.database)
        if generate_all(store)["errors"]:
            raise RuntimeError("Falha na geração do fixture.")
        cls.report=train(cls.dataset,cls.database,cls.output,epochs=1,batch_size=2)
        cls.checkpoint=cls.output/"segment_model.pt"
        cls.training=cls.output/"report.json"

    def test_actual_reload_timing_and_read_only(self):
        root=Path(self.temp.name)
        before={p:p.read_bytes() for p in root.rglob("*") if p.is_file()}
        result=audit(self.dataset,self.database,self.checkpoint,self.training,repeats=2)
        self.assertEqual(result["observed_evaluation"]["known"],60)
        self.assertEqual(result["latency"]["n"],4)
        self.assertEqual(result["repeat_state_changes"],0)
        self.assertTrue(result["reproduced_known_states"])
        self.assertFalse(result["independent_test"])
        self.assertFalse(result["goal_met"]) # unsupported segment states
        self.assertIn("1A",result["segments_without_both_states"])
        self.assertEqual(before,{p:p.read_bytes() for p in before})

    def test_wrong_hash_and_dimensions(self):
        with self.assertRaisesRegex(ValueError,"SHA256"):
            SegmentPredictor(self.checkpoint,"wrong")
        p=SegmentPredictor(self.checkpoint,self.report["checkpoint_sha256"])
        with self.assertRaisesRegex(ValueError,"Recorte"):
            p.predict(np.zeros((100,330),np.uint8))

    def test_tampered_baseline_is_rejected(self):
        report=json.loads(self.training.read_bytes())
        report["training_evaluation"]["correct"]+=1
        samples=read_samples(self.dataset,self.database)
        with self.assertRaisesRegex(ValueError,"inconsistentes"):
            check_baseline(report,samples,self.dataset,self.database,self.checkpoint)

    def test_expected_comparison_does_not_invent_missing_labels(self):
        from dataclasses import replace
        sample=read_samples(self.dataset,self.database)[0]
        sample=replace(sample,observed=(0,1,None)+(None,)*27,
                       expected=(1,0,1)+(None,)*27)
        result=evaluate_expected(summarize([[.01,.99,.99]+[.5]*27],[sample]))
        self.assertEqual(result["known_pairs"],2)
        self.assertEqual(result["missing_observed_correct"],1)
        self.assertEqual(result["extra_observed_correct"],1)
        self.assertEqual(result["unknown_pairs"],28)
