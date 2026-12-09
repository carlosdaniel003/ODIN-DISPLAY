import unittest
import cv2
import numpy as np
from odin_display.mask_alignment import Alignment
from odin_display.optical_diagnostics import analyze_masks, registered_values


class OpticalDiagnosticsTests(unittest.TestCase):
    def setUp(self):
        self.reference=np.full((80,100),20,np.uint8)
        self.reference[20:40,20:30]=240
        self.rects={"A":(20,20,30,40),"B":(32,20,42,40)}
        self.identity=Alignment(((1.,0.,0.),(0.,1.,0.)),"identity")

    def analyze(self,current,pose=None):
        return analyze_masks(self.rects,self.reference,current,self.identity,
                             self.identity if pose is None else pose,{"A":200})

    def test_global_shift_restores_overlap(self):
        pose=Alignment(((1.,0.,4.),(0.,1.,2.)),"accepted")
        current=cv2.warpAffine(self.reference,np.array(pose.matrix),(100,80),borderValue=20)
        row=self.analyze(current,pose)["A"]
        self.assertLess(row["current_native"]["core_coverage"],1)
        self.assertEqual(row["registered_delta"]["core_coverage_delta"],0)
        self.assertEqual(row["registered_delta"]["core_center_delta_px"],[0.,0.])

    def test_missing_core_stays_missing(self):
        current=self.reference.copy()
        current[20:40,20:30]=20
        row=self.analyze(current)["A"]
        self.assertEqual(row["registered_delta"]["core_coverage_delta"],-1)
        self.assertIsNone(row["registered_delta"]["core_center_delta_px"])

    def test_partial_core_stays_partial(self):
        current=self.reference.copy()
        current[20:30,20:30]=20
        row=self.analyze(current)["A"]
        self.assertEqual(row["registered_delta"]["core_long_axis_support_delta"],-.5)

    def test_dim_core_is_visible_in_threshold_sweep(self):
        current=self.reference.copy()
        current[20:40,20:30]=150
        row=self.analyze(current)["A"]["current_native"]
        self.assertEqual(row["coverage_by_threshold"]["120"],1)
        self.assertEqual(row["core_coverage"],0)

    def test_context_excludes_neighbor_mask(self):
        current=self.reference.copy()
        current[20:40,32:42]=240
        row=self.analyze(current)["A"]
        self.assertEqual(row["native_delta"]["context_bright_fraction_delta"],0)

    def test_bright_context_detected(self):
        current=self.reference.copy()
        current[20:40,30:32]=240
        self.assertGreater(self.analyze(current)["A"]["native_delta"]["context_bright_fraction_delta"],0)

    def test_no_geometry_no_registered_comparison(self):
        rows=self.analyze(self.reference,Alignment(None,"ambiguous"))
        self.assertEqual(set(rows),{"A","B"})
        self.assertIsNone(rows["A"]["registered_delta"])
        self.assertIsNotNone(rows["A"]["native_delta"])

    def test_reference_geometry_required(self):
        rows=analyze_masks(self.rects,self.reference,self.reference,Alignment(None,"ambiguous"),
                           self.identity,{})
        self.assertIsNone(rows["A"]["registered_delta"])

    def test_no_extrapolation(self):
        pose=Alignment(((1.,0.,-24.),(0.,1.,0.)),"accepted")
        self.assertIsNone(self.analyze(self.reference,pose)["A"]["current_registered"])

    def test_blur_changes_native_focus_proxy_on_same_texture(self):
        current=cv2.GaussianBlur(self.reference,(5,5),1)
        # Mask B contains a textured edge in this fixture.
        ref=self.reference.copy()
        ref[25:35,34:38]=240
        current=cv2.GaussianBlur(ref,(5,5),1)
        row=analyze_masks(self.rects,ref,current,self.identity,self.identity,{})["B"]
        self.assertLess(row["native_delta"]["laplacian_variance_delta"],0)

    def test_different_image_size_refused(self):
        with self.assertRaises(ValueError):
            self.analyze(self.reference[:40])

    def test_fixed_threshold_not_a_model(self):
        self.assertEqual(self.analyze(self.reference)["B"]["threshold_source"],"fixed_diagnostic_only")


if __name__=="__main__":
    unittest.main()
