"""Diagnostic-only segment-state regression tests on synthetic native crops."""
import unittest

import numpy as np

from odin_display.defect_detail import compare
from odin_display.segment_geometry import SEGMENTS, SIZE, bounds

BT = ('CDEFG','DEF','BCDEF','ADEFG')
FM = ('','ABC','ACDEFG','ABCDEF')


def pattern(glyphs=BT, *, fm=False, overrides=None, dx=0, dy=0):
    values=np.full(SIZE,12,np.uint8)
    overrides=overrides or {}
    for seg in SEGMENTS:
        if seg.name=='FM' or seg.name=='PONTO':
            on=fm
        else:
            on=seg.name[1] in glyphs[int(seg.name[0])-1]
        state=overrides.get(seg.name,on)
        x,y,w,h=bounds(seg,dx,dy)
        values[y:y+h,x:x+w]=220 if state else 12
    return values


class DefectDetailTests(unittest.TestCase):
    def test_each_physical_segment_missing_or_extra(self):
        ref=pattern()
        for seg in SEGMENTS[:28]:
            on=seg.name[1] in BT[int(seg.name[0])-1]
            with self.subTest(segment=seg.name):
                actual=pattern(overrides={seg.name:not on})
                r=compare(actual,[('01_OK_BT/ok.png',ref)])
                self.assertEqual([(v.segment,v.kind) for v in r.regions],
                                 [(seg.name,'missing' if on else 'extra')])

    def test_translation_and_brightness(self):
        ref=pattern()
        for dx,dy in ((-9,-12),(12,9),(0,0)):
            with self.subTest(dx=dx,dy=dy):
                actual=pattern(overrides={'4D':False},dx=dx,dy=dy)
                actual[actual==220]=200
                r=compare(actual,[('01_OK_BT/ok.png',ref)])
                self.assertEqual([(v.segment,v.kind) for v in r.regions],[('4D','missing')])
                self.assertEqual((r.regions[0].x,r.regions[0].y),(474+dx,159+dy))

    def test_fm_frequency_change_is_not_segment_fault(self):
        ref=pattern(FM,fm=True)
        actual=pattern(('', 'ABC','ACDEFG','ABCDEFG'),fm=True)
        self.assertFalse(compare(actual,[('01_OK_FM/ok.png',ref)]).regions)

    def test_fm_invalid_digit_and_indicator(self):
        ref=pattern(FM,fm=True)
        actual=pattern(FM,fm=True,overrides={'4D':False,'FM':False})
        r=compare(actual,[('01_OK_FM/ok.png',ref)])
        self.assertEqual([(v.segment,v.kind) for v in r.regions], [('4D','missing'),('FM','missing')])

    def test_mode_ambiguity_abstains(self):
        ref=pattern()
        actual=pattern(overrides={'4D':False})
        r=compare(actual,[('01_OK_BT/a.png',ref),('01_OK_USB/b.png',ref)])
        self.assertFalse(r.regions)
        self.assertIn('ambíguo',r.message)

    def test_identical_and_shift(self):
        ref=pattern()
        for dx,dy in ((0,0),(8,10)):
            self.assertFalse(compare(pattern(dx=dx,dy=dy),[('01_OK_BT/ok.png',ref)]).regions)

    def test_no_reference_or_incompatible_geometry(self):
        ref=pattern()
        self.assertFalse(compare(ref,[]).regions)
        self.assertFalse(compare(np.zeros(SIZE,np.uint8),[('01_OK_BT/ok.png',ref)]).regions)
        self.assertFalse(compare(np.zeros((80,80),np.uint8),[('01_OK_BT/ok.png',ref)]).regions)
        r=compare(ref,[('01_OK_BT/wrong.png',np.zeros((80,80),np.uint8))])
        self.assertEqual(r.reference_count,0)
        self.assertIn('utilizável',r.message)

    def test_bt_confirmed_combination_keeps_4d_only(self):
        ref=pattern()
        actual=pattern(overrides={'2B':True,'2C':True,'2G':True,'4D':False})
        r=compare(actual,[('01_OK_BT/ok.png',ref)])
        self.assertEqual([(v.segment,v.kind) for v in r.regions],[('4D','missing')])

    def test_bt_partial_combination_still_localized(self):
        ref=pattern()
        for extra in ('2B','2C','2G'):
            with self.subTest(extra=extra):
                actual=pattern(overrides={extra:True,'4D':False})
                r=compare(actual,[('01_OK_BT/ok.png',ref)])
                self.assertEqual([(v.segment,v.kind) for v in r.regions],[(extra,'extra'),('4D','missing')])

    def test_bt_exception_not_applied_to_other_modes(self):
        ref=pattern()
        actual=pattern(overrides={'2B':True,'2C':True,'2G':True,'4D':False})
        r=compare(actual,[('01_OK_USB/ok.png',ref)])
        self.assertEqual([(v.segment,v.kind) for v in r.regions],
                         [('2B','extra'),('2C','extra'),('2G','extra'),('4D','missing')])

    def test_bt_confirmed_cg_variation_keeps_4d_only(self):
        ref=pattern()
        actual=pattern(overrides={'2C':True,'2G':True,'4D':False})
        r=compare(actual,[('01_OK_BT/ok.png',ref)])
        self.assertEqual([(v.segment,v.kind) for v in r.regions],[('4D','missing')])
        self.assertAlmostEqual(r.distance,3/30)

    def test_bt_unconfirmed_pairs_remain_diagnosable(self):
        ref=pattern()
        for pair in (('2B','2C'),('2B','2G')):
            with self.subTest(pair=pair):
                actual=pattern(overrides={**dict.fromkeys(pair,True),'4D':False})
                r=compare(actual,[('01_OK_BT/ok.png',ref)])
                self.assertEqual([(v.segment,v.kind) for v in r.regions],
                                 [(n,'extra') for n in pair]+[('4D','missing')])

    def test_bt_cg_exception_not_applied_to_other_modes(self):
        ref=pattern()
        actual=pattern(overrides={'2C':True,'2G':True,'4D':False})
        r=compare(actual,[('01_OK_USB/ok.png',ref)])
        self.assertEqual([(v.segment,v.kind) for v in r.regions],
                         [('2C','extra'),('2G','extra'),('4D','missing')])
