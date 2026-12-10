"""Pure HI pattern and temporal tests, no model files required."""
import unittest
from odin_display.hi_segment_guard import assess_hi,HI_EXPECTED,NAMES,HiFaultEvidence,HiValidation


class HiGuardTests(unittest.TestCase):
    def test_complete_hi(self):
        self.assertEqual(assess_hi(HI_EXPECTED).status,"match")

    def test_missing_i_and_missing_h(self):
        for names in (("3B","3C"),("2B","2C","2E","2F","2G")):
            actual=tuple(0 if n in names else v for n,v in zip(NAMES,HI_EXPECTED))
            r=assess_hi(actual)
            self.assertEqual(r.status,"mismatch")
            self.assertEqual(r.missing,names)

    def test_every_single_missing_or_extra(self):
        for i,n in enumerate(NAMES):
            actual=list(HI_EXPECTED)
            actual[i]=1-actual[i]
            r=assess_hi(actual)
            self.assertEqual(r.status,"mismatch")
            self.assertEqual(r.missing if HI_EXPECTED[i] else r.extra,(n,))

    def test_uncertainty_and_dark_never_confirm(self):
        actual=list(HI_EXPECTED)
        actual[NAMES.index("3B")]=None
        self.assertEqual(assess_hi(actual).status,"uncertain")
        self.assertEqual(assess_hi((0,)*30).status,"uncertain")

    def test_stability_same_fault_distinct_frames_and_reset(self):
        track=HiFaultEvidence()
        a=HiValidation("mismatch",missing=("3B","3C"))
        b=HiValidation("mismatch",missing=("3B",))
        self.assertFalse(track.observe(1,1.,a))
        self.assertFalse(track.observe(1,1.1,a))
        self.assertFalse(track.observe(2,1.11,a))
        self.assertFalse(track.observe(3,1.22,b))
        self.assertFalse(track.observe(4,1.33,b))
        self.assertTrue(track.observe(5,1.44,b))
        track.reset()
        self.assertFalse(track.observe(6,2.,a))
        self.assertFalse(track.observe(7,2.11,None))
        self.assertFalse(track.observe(8,2.22,a))
        self.assertFalse(track.observe(9,3.,a))
