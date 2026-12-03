import copy
import unittest

import cv2
import numpy as np

from odin_display.mask_alignment import estimate_alignment, mask_polygons


class AlignmentTests(unittest.TestCase):
    def setUp(self):
        self.image=np.zeros((180,320),np.uint8)
        self.masks=[]
        rng=np.random.default_rng(42)
        for i,(x,y) in enumerate(( (55,45),(100,45),(150,45),(205,45),(55,110),(100,110),(150,110),(205,110) )):
            self.image[y-7:y+8,x-7:x+8]=rng.integers(50,255,(15,15),dtype=np.uint8)
            self.masks.append({"id":str(i),"roi":[(x-6)/320,(y-6)/180,13/320,13/180]})

    def transformed(self,angle=0,dx=0,dy=0):
        matrix=cv2.getRotationMatrix2D((160,90),angle,1.)
        matrix[:,2]+=[dx,dy]
        return cv2.warpAffine(self.image,matrix,(320,180)),matrix

    def test_global_translation_preserves_geometry(self):
        before=copy.deepcopy(self.masks)
        image,matrix=self.transformed(dx=4,dy=-3)
        a=estimate_alignment(self.image,image,self.masks)
        self.assertTrue(a.accepted,a)
        np.testing.assert_allclose(a.matrix,matrix,atol=.25)
        self.assertEqual(len(mask_polygons(self.masks,image.shape,a)),8)
        self.assertEqual(self.masks,before)

    def test_small_rotation(self):
        image,matrix=self.transformed(angle=1.,dx=2,dy=-2)
        a=estimate_alignment(self.image,image,self.masks)
        self.assertTrue(a.accepted,a)
        points=np.array([[55,45,1],[205,110,1]])
        np.testing.assert_allclose(points@np.asarray(a.matrix).T,points@matrix.T,atol=1.0)

    def test_removed_anchor_does_not_move_its_mask_to_another_segment(self):
        image,matrix=self.transformed(dx=3,dy=2)
        image[35:57,45:68]=0
        a=estimate_alignment(self.image,image,self.masks)
        self.assertTrue(a.accepted,a)
        self.assertNotIn("0",a.inliers)
        np.testing.assert_allclose(a.matrix,matrix,atol=.25)
        poly=mask_polygons(self.masks,image.shape,a)["0"]
        self.assertEqual(int(image[round(poly[:,1].mean()),round(poly[:,0].mean())]),0)

    def test_blank_and_large_shift_rejected(self):
        self.assertFalse(estimate_alignment(self.image,np.zeros_like(self.image),self.masks).accepted)
        image,_=self.transformed(dx=16)
        self.assertFalse(estimate_alignment(self.image,image,self.masks).accepted)

    def test_wrong_shape_rejected(self):
        self.assertEqual(estimate_alignment(self.image,self.image[:100],self.masks).reason,"geometry_mismatch")

    def test_insufficient_texture_rejected(self):
        flat=np.zeros_like(self.image)
        self.assertFalse(estimate_alignment(flat,flat,self.masks).accepted)


    def test_wider_bounded_search(self):
        image,matrix=self.transformed(dx=10,dy=-1)
        a=estimate_alignment(self.image,image,self.masks)
        self.assertTrue(a.accepted,a)
        np.testing.assert_allclose(a.matrix,matrix,atol=.25)

    def test_fractional_translation(self):
        image,matrix=self.transformed(dx=3.4,dy=-2.3)
        a=estimate_alignment(self.image,image,self.masks)
        self.assertTrue(a.accepted,a)
        points=np.array([[55,45,1],[205,110,1]])
        np.testing.assert_allclose(points@np.asarray(a.matrix).T,points@matrix.T,atol=.6)

    def test_off_low_contrast_physical_features(self):
        rng=np.random.default_rng(15)
        image=np.full_like(self.image,25)
        for m in self.masks:
            x,y,rw,rh=m["roi"]
            cx,cy=round((x+rw/2)*320),round((y+rh/2)*180)
            image[cy-8:cy+9,cx-8:cx+9]=rng.integers(15,50,(17,17),dtype=np.uint8)
        matrix=np.float32([[1,0,4],[0,1,-3]])
        shifted=cv2.warpAffine(image,matrix,(320,180))
        a=estimate_alignment(image,shifted,self.masks,off=True)
        self.assertTrue(a.accepted,a)
        self.assertEqual(a.method,"off_physical")
        np.testing.assert_allclose(a.matrix,matrix,atol=.35)

    def test_off_flat_never_guesses(self):
        flat=np.full_like(self.image,25)
        self.assertFalse(estimate_alignment(flat,flat,self.masks,off=True).accepted)


    def test_contour_registration_reports_geometry_only(self):
        image,_=self.transformed(dx=3,dy=-2)
        a=estimate_alignment(self.image,image,self.masks)
        self.assertTrue(a.accepted,a)
        self.assertEqual(a.model,"rigid")
        self.assertGreaterEqual(a.contour_inliers,3)
        self.assertAlmostEqual(a.scale,1.)

    def test_expected_state_does_not_change_alignment(self):
        image,_=self.transformed(dx=3,dy=-2)
        a=estimate_alignment(self.image,image,self.masks)
        masks=[dict(m,expected_state="off") for m in self.masks]
        self.assertEqual(a,estimate_alignment(self.image,image,masks))
