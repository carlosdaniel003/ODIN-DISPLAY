import unittest
import cv2
import numpy as np
from odin_display.segment_extraction import extract_landmarks


class ExtractionTests(unittest.TestCase):
    def scene(self,bridge=True,missing=False,level=250):
        v=np.full((120,200),20,np.uint8)
        cv2.rectangle(v,(35,43),(64,55),level,-1)
        if not missing:
            cv2.rectangle(v,(72,43),(101,55),level,-1)
            if bridge:
                cv2.rectangle(v,(65,46),(71,52),int(level*.80),-1)
        return cv2.GaussianBlur(v,(5,5),1.)

    def test_connected_halo_separated(self):
        v=self.scene()
        result,info=extract_landmarks(v)
        self.assertEqual(info['support_components'],1)
        self.assertEqual(len(result),2)
        np.testing.assert_allclose(sorted(s.center[0] for s in result),[49.5,86.5],atol=2)

    def test_missing_segment_never_seeded(self):
        result,_=extract_landmarks(self.scene(missing=True))
        self.assertEqual(len(result),1)
        self.assertLess(result[0].center[0],65)

    def test_dim_but_contrasting(self):
        result,_=extract_landmarks(self.scene(bridge=False,level=175))
        self.assertEqual(len(result),2)

    def test_flat_or_dark(self):
        for level in (0,25,180,255):
            result,_=extract_landmarks(np.full((120,200),level,np.uint8))
            self.assertEqual(len(result),0)

    def test_saturated_single_region_not_split(self):
        v=np.full((120,200),20,np.uint8)
        cv2.rectangle(v,(35,43),(90,55),255,-1)
        result,_=extract_landmarks(v)
        self.assertLessEqual(len(result),1)
