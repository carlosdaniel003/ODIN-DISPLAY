"""Offline training contract tests; torch remains an optional dependency."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import importlib.util
import unittest

import cv2
import numpy as np

from odin_display.segment_annotation_store import AnnotationStore,generate_all
from odin_display.segment_training_data import read_samples,unique_samples,coverage
from odin_display.segment_geometry import SEGMENTS,SIZE,bounds
from odin_display.train_segments import summarize,train

TORCH_AVAILABLE=importlib.util.find_spec("torch") is not None


class TrainingDataTests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.dataset=self.root/"dataset"
        self.db=self.root/"reports"/"annotations.sqlite3"
        self.store=AnnotationStore(self.dataset,self.db)
        self.pixels=np.full(SIZE,12,np.uint8)
        for s in SEGMENTS:
            if s.name in ("2B","2C","2E","2F","2G","3B","3C"):
                x,y,w,h=bounds(s)
                self.pixels[y:y+h,x:x+w]=240
        self.write("01_OK_HI/a.png",self.pixels)
        self.write("01_OK_OFF/b.png",np.zeros(SIZE,np.uint8))
        self.assertEqual(generate_all(self.store)["errors"],[])

    def write(self,name,values):
        path=self.dataset/name
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_bytes(cv2.imencode(".png",values)[1].tobytes())

    def test_read_only_latest_and_stale(self):
        before=self.db.read_bytes()
        samples=read_samples(self.dataset,self.db)
        self.assertEqual(len(samples),2)
        self.assertEqual(coverage(samples)["3B"],{"on":1,"off":1,"unknown":0})
        self.assertEqual(before,self.db.read_bytes())
        self.write("01_OK_HI/a.png",np.zeros(SIZE,np.uint8))
        with self.assertRaisesRegex(ValueError,"desatualizada"):
            read_samples(self.dataset,self.db)

    def test_duplicates_and_conflict(self):
        sample=read_samples(self.dataset,self.db)[0]
        other=replace(sample,file="copy.png")
        self.assertEqual(len(unique_samples([sample,other])),1)
        other=replace(other,observed=(1-sample.observed[0],)+sample.observed[1:])
        with self.assertRaisesRegex(ValueError,"Pixels idênticos"):
            unique_samples([sample,other])

    def test_summary_unknown_is_not_negative_and_abstention_is_failure(self):
        sample=read_samples(self.dataset,self.db)[0]
        sample=replace(sample,observed=(1,0,None)+(None,)*27)
        result=summarize([[.95,.5,.99]+[.5]*27],[sample])
        self.assertEqual((result["known"],result["correct"],result["unknown"],result["uncertain"]),(2,1,28,1))
        self.assertIsNone(result["by_segment"]["1C"]["accuracy"])

    @unittest.skipUnless(TORCH_AVAILABLE,"PyTorch opcional não instalado")
    def test_single_epoch_and_immutable_outputs(self):
        import torch
        from odin_display.segment_model import SegmentNet,ARCHITECTURE
        before={p:p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        output=self.root/"reports"/"segment_v1"
        report=train(self.dataset,self.db,output,epochs=1,batch_size=2)
        self.assertEqual(report["epochs_run"],1)
        self.assertEqual(report["training_evaluation"]["known"],60)
        self.assertFalse(report["activated"])
        self.assertIn("1A",report["segments_without_both_states"])
        checkpoint=torch.load(output/"segment_model.pt",map_location="cpu",weights_only=True)
        self.assertEqual(checkpoint["architecture"],ARCHITECTURE)
        model=SegmentNet()
        model.load_state_dict(checkpoint["state_dict"],strict=True)
        self.assertEqual(tuple(model(torch.zeros(1,1,*SIZE)).shape),(1,30))
        self.assertEqual(before,{p:p.read_bytes() for p in before})
        with self.assertRaisesRegex(ValueError,"diretório de saída novo"):
            train(self.dataset,self.db,output,epochs=1)


@unittest.skipUnless(TORCH_AVAILABLE,"PyTorch opcional não instalado")
class ModelTests(unittest.TestCase):
    def test_shape_and_finite_outputs(self):
        import torch
        from odin_display.segment_model import SegmentNet
        model=SegmentNet()
        self.assertEqual(tuple(model(torch.zeros(2,1,*SIZE)).shape),(2,30))
        with self.assertRaises(ValueError):
            model(torch.zeros(1,1,100,330))

    def test_unknown_has_zero_gradient(self):
        import torch
        from odin_display.segment_model import balanced_weights,masked_bce
        labels=torch.tensor([[1.,0.,float("nan")],[0.,0.,1.]])
        logits=torch.zeros_like(labels,requires_grad=True)
        weights=balanced_weights(labels)
        loss=masked_bce(logits,labels,weights)
        loss.backward()
        self.assertTrue(torch.isfinite(loss))
        self.assertEqual(logits.grad[0,2].item(),0.)
        self.assertLess(logits.grad[0,0].item(),0.)
        self.assertGreater(logits.grad[1,0].item(),0.)
