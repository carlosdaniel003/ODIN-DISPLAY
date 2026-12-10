"""Test the V3 margin policy without touching real datasets or checkpoints."""
import importlib.util
import unittest
import numpy as np

from odin_display.segment_annotation import NAMES
from odin_display.segment_geometry import SIZE

@unittest.skipUnless(importlib.util.find_spec("torch") is not None,"PyTorch opcional")
class FinalRefinementTests(unittest.TestCase):
    def test_neighbor_and_point_weight_and_unknown_gradient(self):
        import torch
        from odin_display.segment_final_refinement import refine_weights,margin_loss
        labels=torch.zeros(1,30)
        labels[0,NAMES.index("3D")]=1
        labels[0,NAMES.index("3C")]=float("nan")
        changed=labels==1
        base=torch.isfinite(labels).float()
        weights=refine_weights(labels,changed,base)
        self.assertGreater(weights[0,NAMES.index("3E")],1.)
        self.assertGreater(weights[0,NAMES.index("PONTO")],1.)
        self.assertEqual(weights[0,NAMES.index("3C")],0.)
        logits=torch.zeros_like(labels,requires_grad=True)
        margin_loss(logits,labels,weights).backward()
        self.assertEqual(logits.grad[0,NAMES.index("3C")],0.)
        self.assertGreater(logits.grad[0,NAMES.index("3E")],0.)
        self.assertLess(logits.grad[0,NAMES.index("3D")],0.)

    def test_stress_views_keep_native_size(self):
        from types import SimpleNamespace
        from odin_display.segment_final_refinement import training_stress_views
        views=training_stress_views([SimpleNamespace(pixels=np.zeros(SIZE,np.uint8))])
        self.assertEqual(len(views),2)
        self.assertTrue(all(tuple(v.shape)==(1,1,*SIZE) for v in views))

    def test_warm_fit_keeps_epoch_zero_and_parent_immutable(self):
        import torch
        from odin_display.segment_refinement_data import Example
        from odin_display.segment_model_v2 import SegmentNetV2
        from odin_display.train_segment_v2 import fit
        zero=np.zeros(SIZE,np.uint8)
        on=np.full(SIZE,220,np.uint8)
        rows=[Example("real","a",(0,)*30,zero,(False,)*30,True),
              Example("missing","b",(0,)*30,zero,(True,)+(False,)*29,False),
              Example("extra","c",(1,)*30,on,(True,)+(False,)*29,False)]
        original=SegmentNetV2().state_dict()
        before={k:v.clone() for k,v in original.items()}
        state,epoch,history,params=fit(rows,1,42,2,parent_state=original)
        self.assertIn(epoch,(0,1))
        self.assertEqual([r["epoch"] for r in history],[0,1])
        self.assertIn("stress_worst_group",history[1])
        self.assertEqual(params,23481)
        self.assertTrue(all(torch.equal(original[k],v) for k,v in before.items()))
        SegmentNetV2().load_state_dict(state,strict=True)
