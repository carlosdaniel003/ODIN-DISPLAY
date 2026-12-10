"""Regression checks for V2 geometry, masked hard mining, and frozen split."""
import importlib.util
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np
from odin_display.segment_annotation import NAMES
from odin_display.segment_geometry import SIZE,SEGMENTS
from odin_display.segment_refinement_data import split_data,examples
from odin_display.train_segment_v2 import goals

TORCH=importlib.util.find_spec("torch") is not None


class SplitTests(unittest.TestCase):
    def test_holdout_excludes_donor_and_real_reference(self):
        real=[SimpleNamespace(pixel_sha256=h) for h in ("a","b","c")]
        def row(source,donor=None):
            return {"source_pixel_sha256":source,"donor_pixel_sha256":donor}
        train,reserve,cross=[row("a","c")],[row("b")],[row("a","b")]
        with patch("odin_display.segment_refinement_data.partition",
                   return_value=({"b"},train,reserve,cross)):
            hold,rt,rv,st,sv,sx=split_data(real,[],[])
            self.assertEqual({s.pixel_sha256 for s in rt},{"a","c"})
            self.assertEqual({s.pixel_sha256 for s in rv},{"b"})
            self.assertEqual((hold,st,sv,sx),({"b"},train,reserve,cross))
        with patch("odin_display.segment_refinement_data.partition",
                   return_value=({"b"},cross,reserve,[])):
            with self.assertRaisesRegex(ValueError,"Vazamento"):
                split_data(real,[],[])

    def test_goals_do_not_count_unknown_as_success(self):
        record={"summary":{"changed":{"on":1,"correct_on":1,"off":0,"correct_off":0},
                           "preserved":{"known":1000,"accuracy":.999}},
                "priority_hi":{"images":1,"all_known_correct_images":1}}
        result=goals({"known":838,"correct":838},{"reserved":record},{"mean_ms":2})
        self.assertTrue(result["reserved_extra_100"])
        self.assertFalse(result["reserved_missing_100"])
        self.assertTrue(result["reserved_preserved_999"])


@unittest.skipUnless(TORCH,"PyTorch opcional")
class ModelTests(unittest.TestCase):
    def test_narrow_native_patches_and_orientation(self):
        import torch
        from odin_display.segment_model_v2 import SegmentNetV2
        model=SegmentNetV2()
        x=torch.zeros(1,1,*SIZE)
        for s in SEGMENTS:
            x[0,0,s.y,s.x]=1.
        p=model.patches(x)
        self.assertEqual(tuple(p.shape),(1,30,1,32,48))
        self.assertTrue(torch.all(p[:,:,0,16,24]==1))
        self.assertEqual(tuple(model(x).shape),(1,30))
        with self.assertRaises(ValueError):
            model(torch.zeros(1,1,100,330))

    def test_focus_and_missing_weight_mask_unknown(self):
        import torch
        from odin_display.segment_model import masked_bce
        from odin_display.segment_model_v2 import focus_weights
        from odin_display.train_segment_v2 import training_weights
        labels=torch.tensor([[0.,1.,float("nan")],[0.,1.,0.]])
        changed=torch.tensor([[True,True,True],[False,False,False]])
        real=torch.tensor([False,False])
        weights=training_weights(labels,changed,real)
        self.assertGreater(weights[0,0],weights[0,1])
        self.assertEqual(weights[0,2],0.)
        logits=torch.tensor([[4.,4.,4.],[-4.,4.,-4.]],requires_grad=True)
        focused=focus_weights(logits,labels,weights)
        masked_bce(logits,labels,focused).backward()
        self.assertEqual(logits.grad[0,2],0.)
        self.assertGreater(logits.grad[0,0],0.)
        self.assertFalse(focused.requires_grad)

    def test_fresh_fit_one_epoch(self):
        from odin_display.segment_refinement_data import Example
        from odin_display.train_segment_v2 import fit
        zero=np.zeros(SIZE,np.uint8)
        on=np.full(SIZE,220,np.uint8)
        rows=[Example("real","a",(0,)*30,zero,(False,)*30,True),
              Example("missing","b",(0,)*30,zero,(True,)+(False,)*29,False),
              Example("extra","c",(1,)*30,on,(True,)+(False,)*29,False)]
        state,epoch,history,params=fit(rows,1,42,2)
        self.assertEqual((epoch,len(history)),(1,1))
        self.assertGreater(params,0)
        self.assertTrue(state)
