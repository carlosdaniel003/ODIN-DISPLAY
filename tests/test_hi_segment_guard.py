"""Pure HI pattern and temporal tests, no model files required."""
import unittest
from odin_display.check_segment_guard import assess_check,SegmentFaultEvidence,SegmentValidation
from odin_display.display_patterns import HI_EXPECTED,NAMES,FIXED,FM_EXPECTED,DIGITS,pattern


def assess_hi(observed):
    return assess_check('HI',observed)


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
        track=SegmentFaultEvidence()
        a=SegmentValidation("mismatch",missing=("3B","3C"))
        b=SegmentValidation("mismatch",missing=("3B",))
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

    def test_all_fixed_patterns_and_extra_missing(self):
        for mode,patterns in FIXED.items():
            for expected in patterns:
                self.assertEqual(assess_check(mode,expected).status,"match")
            if mode=="HI":
                continue
            expected=patterns[0]
            for n in ("4D","FM"):
                i=NAMES.index(n)
                changed=list(expected)
                changed[i]=1-changed[i]
                result=assess_check(mode,changed)
                self.assertNotEqual(result.status,"match")

    def test_fm_valid_frequencies_and_indicator(self):
        self.assertEqual(assess_check("FM",FM_EXPECTED).status,"match")
        for glyphs in (("","ABCDFG","ABCDEF","BC"),("BC","ABCDEF","ABCDEF","ABDEG")):
            actual=pattern(glyphs,1,1)
            self.assertEqual(assess_check("FM",actual).status,"match")
            missing=actual[:-2]+(0,1)
            result=assess_check("FM",missing)
            self.assertEqual(result.status,"mismatch")
            self.assertIn("FM",result.missing)
        invalid=pattern(("","ABC","ACDEFG","G"),1,1)
        self.assertNotEqual(assess_check("FM",invalid).status,"match")

    def test_fm_uncertain_never_approved(self):
        actual=list(FM_EXPECTED)
        actual[1]=None
        self.assertEqual(assess_check("FM",actual).status,"uncertain")
