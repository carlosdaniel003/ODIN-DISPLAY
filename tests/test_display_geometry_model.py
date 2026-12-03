import copy
import unittest

import cv2
import numpy as np

from odin_display.display_geometry_model import compile_atlas, align_atlas, components
from odin_display.mask_alignment import mask_polygons


class AtlasTests(unittest.TestCase):
    def setUp(self):
        self.shape=(180,320)
        self.centers=[(55,45),(105,45),(155,45),(205,45),(55,115),(105,115),(155,115),(205,115)]
        self.masks=[{"id":str(i),"roi":[(x-10)/320,(y-4)/180,21/320,9/180]}
                    for i,(x,y) in enumerate(self.centers)]

    def image(self,indices,dx=0,dy=0):
        image=np.zeros(self.shape,np.uint8)
        for i in indices:
            x,y=self.centers[i]
            cv2.rectangle(image,(x-10+dx,y-4+dy),(x+10+dx,y+4+dy),255,-1)
        return image

    def atlas(self):
        a=range(7)
        b=range(1,8)
        refs=[("A",self.image(a,2,-3),{str(i):"on" for i in a}),
              ("B",self.image(b,-3,2),{str(i):"on" for i in b})]
        return compile_atlas(self.masks,refs)

    def test_compiles_two_phases_without_mutating_masks(self):
        original=copy.deepcopy(self.masks)
        a=self.atlas()
        self.assertEqual(a.learned,8)
        self.assertEqual(sum(r["accepted"] for r in a.reference_reports),2)
        self.assertEqual(self.masks,original)

    def test_current_phase_independent_missing_segment(self):
        a=self.atlas()
        current=self.image(range(1,8),dx=4,dy=-3)
        result,details=align_atlas(a,current,self.masks)
        self.assertTrue(result.accepted,(result,details))
        np.testing.assert_allclose(result.matrix,[[1,0,4],[0,1,-3]],atol=.25)
        self.assertNotIn("0",result.inliers)
        self.assertIn("0",details["unobserved_mask_ids"])
        poly=mask_polygons(self.masks,self.shape,result)["0"]
        self.assertEqual(current[round(poly[:,1].mean()),round(poly[:,0].mean())],0)

    def test_identity_not_shifted_to_reference_photo(self):
        result,details=align_atlas(self.atlas(),self.image(range(8)),self.masks)
        self.assertTrue(result.accepted,(result,details))
        np.testing.assert_allclose(result.matrix,[[1,0,0],[0,1,0]],atol=.25)

    def test_no_guess_when_display_dark(self):
        result,_=align_atlas(self.atlas(),np.zeros(self.shape,np.uint8),self.masks)
        self.assertFalse(result.accepted)

    def test_large_shift_rejected(self):
        result,_=align_atlas(self.atlas(),self.image(range(8),dx=16),self.masks)
        self.assertFalse(result.accepted)

    def test_single_reference_not_sufficient(self):
        a=compile_atlas(self.masks,[("A",self.image(range(8)),{str(i):"on" for i in range(8)})])
        result,_=align_atlas(a,self.image(range(8)),self.masks)
        self.assertEqual(result.reason,"insufficient_atlas")

    def test_geometry_change_rejected(self):
        a=self.atlas()
        changed=copy.deepcopy(self.masks)
        changed[0]["roi"][0]+=.01
        result,_=align_atlas(a,self.image(range(8)),changed)
        self.assertEqual(result.reason,"geometry_mismatch")

    def test_merged_component_not_multiple_landmarks(self):
        image=np.zeros(self.shape,np.uint8)
        cv2.rectangle(image,(60,40),(100,50),255,-1)
        self.assertLessEqual(len(components(image)),1)


    def test_v5_atlas_uses_same_nominal_geometry(self):
        a=range(7)
        b=range(1,8)
        refs=[("A",self.image(a,2,-3),{str(i):"on" for i in a}),
              ("B",self.image(b,-3,2),{str(i):"on" for i in b})]
        atlas=compile_atlas(self.masks,refs,version=5)
        self.assertEqual(atlas.extractor_version,5)
        self.assertEqual(atlas.learned,8)
        result,details=align_atlas(atlas,self.image(b,4,-3),self.masks)
        self.assertTrue(result.accepted,(result,details))
        np.testing.assert_allclose(result.matrix,[[1,0,4],[0,1,-3]],atol=.5)
        self.assertNotIn("0",result.inliers)
        self.assertEqual(details["extraction"]["landmarks"],7)
