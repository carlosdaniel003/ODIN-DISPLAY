import unittest
import numpy as np
from odin_display.spatial_evidence import compile_model, assess


class SpatialEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.on = np.full((24,9),255,np.uint8)
        self.off = np.full((24,9),100,np.uint8)
        self.model, reason = compile_model([self.on], [self.off], (151.3,175.7))
        self.assertEqual(reason,"ready")

    def test_dim_edge_preserves_core(self):
        current = self.on.copy()
        current[:,0] = 160
        self.assertTrue(assess(self.model,current)["candidate_on"])

    def test_dark_or_missing(self):
        self.assertFalse(assess(self.model,self.off)["candidate_on"])

    def test_partial_segment(self):
        current = self.on.copy()
        current[:4,:] = 100
        self.assertFalse(assess(self.model,current)["candidate_on"])

    def test_fragmented_segment(self):
        current = self.on.copy()
        current[11:13,:] = 100
        self.assertFalse(assess(self.model,current)["candidate_on"])

    def test_bright_spot_not_segment(self):
        current = self.off.copy()
        current[10:13,3:6] = 255
        self.assertFalse(assess(self.model,current)["candidate_on"])

    def test_off_reference_conflict(self):
        model, reason = compile_model([self.on],[self.on],(151.3,175.7))
        self.assertIsNone(model)
        self.assertEqual(reason,"ambiguous_off_reference")

    def test_no_on_reference(self):
        self.assertIsNone(compile_model([], [self.off], (151.3,175.7))[0])

    def test_wrong_shape(self):
        self.assertFalse(assess(self.model,self.on.T)["candidate_on"])

    def test_moved_core_is_not_recentered(self):
        on = np.full((24,12),100,np.uint8)
        on[:,:9] = 255
        model,_ = compile_model([on],[np.full_like(on,100)],(151.3,175.7))
        current = np.roll(on,3,axis=1)
        self.assertFalse(assess(model,current)["candidate_on"])
