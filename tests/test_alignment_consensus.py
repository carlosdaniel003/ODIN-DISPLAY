import unittest
import numpy as np
from odin_display.alignment_consensus import select_model, residuals


class ConsensusTests(unittest.TestCase):
    def setUp(self):
        self.src=np.array([(x,y) for x in (50,110,190,260) for y in (45,110)],float)

    def solve(self,scale=1.,angle=0.,shift=(0,0),allow_scale=True):
        t=np.deg2rad(angle)
        rot=scale*np.array([[np.cos(t),-np.sin(t)],[np.sin(t),np.cos(t)]])
        c=np.array([160,90])
        dst=self.src@rot.T+c-rot@c+shift
        return select_model(self.src,dst,(180,320),5,8,self.src,allow_scale=allow_scale),dst

    def test_rigid_preferred_without_scale_evidence(self):
        (m,g,reason,info),dst=self.solve(shift=(4,-3))
        self.assertEqual(reason,"accepted")
        self.assertEqual(info["model"],"rigid")
        np.testing.assert_allclose(residuals(m,self.src,dst),0,atol=1e-8)

    def test_small_scale_with_regional_support(self):
        (m,g,reason,info),dst=self.solve(scale=1.015,angle=.5,shift=(2,-2))
        self.assertEqual(reason,"accepted")
        self.assertEqual(info["model"],"similarity")
        self.assertAlmostEqual(info["scale"],1.015)
        np.testing.assert_allclose(residuals(m,self.src,dst),0,atol=1e-8)

    def test_excessive_scale_rejected(self):
        (m,g,reason,info),_=self.solve(scale=1.05)
        self.assertIsNone(m)

    def test_excessive_translation_rejected(self):
        (m,g,reason,info),_=self.solve(shift=(16,0))
        self.assertIsNone(m)

    def test_conflicting_regions_do_not_form_global_consensus(self):
        dst=self.src.copy()
        dst[:4]+=[0,6]
        dst[4:]+=[0,-6]
        m,g,reason,info=select_model(self.src,dst,(180,320),5,8,self.src,allow_scale=True)
        self.assertIsNone(m)
