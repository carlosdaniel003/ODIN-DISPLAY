"""Diagnostic-only differences and refusal of ambiguous references."""
import unittest

import numpy as np

from odin_display.defect_detail import compare


def pattern():
    values = np.full((200,660),12,np.uint8)
    for x in (40,110,180,250,320,390):
        values[60:72,x:x+45] = 220
    return values


class DefectDetailTests(unittest.TestCase):
    def test_missing_segment(self):
        reference = pattern()
        actual = reference.copy()
        actual[60:72,110:155] = 12
        result = compare(actual,[("OK.png",reference)])
        self.assertEqual(len(result.regions),1)
        region = result.regions[0]
        self.assertEqual((region.kind,region.x,region.y),("missing",110,60))
        self.assertEqual(result.reference,"OK.png")

    def test_extra_segment(self):
        reference = pattern()
        actual = reference.copy()
        actual[100:112,250:295] = 220
        result = compare(actual,[("OK.png",reference)])
        self.assertEqual(len(result.regions),1)
        self.assertEqual(result.regions[0].kind,"extra")

    def test_ambiguous_expected_pattern(self):
        actual = pattern()
        a,b = actual.copy(),actual.copy()
        a[100:112,110:155] = 220
        b[100:112,250:295] = 220
        result = compare(actual,[("A.png",a),("B.png",b)])
        self.assertFalse(result.regions)
        self.assertIn("ambíguos",result.message)

    def test_identical_and_small_shift_not_reported_as_segment(self):
        ref = pattern()
        for actual in (ref.copy(), np.roll(ref,2,axis=1)):
            self.assertFalse(compare(actual,[("OK.png",ref)]).regions)

    def test_no_reference_or_insufficient_contrast(self):
        self.assertFalse(compare(pattern(),[]).regions)
        self.assertFalse(compare(np.zeros((200,660),np.uint8),[("OK.png",pattern())]).regions)
        self.assertFalse(compare(pattern(),[("wrong.png",np.zeros((80,80),np.uint8))]).regions)

    def test_missing_segment_after_small_translation(self):
        reference = pattern()
        actual = reference.copy()
        actual[60:72,110:155] = 12
        actual = np.roll(actual,6,axis=1)
        result = compare(actual,[("OK.png",reference)])
        self.assertEqual(len(result.regions),1)
        region = result.regions[0]
        self.assertEqual((region.kind,region.x,region.y),("missing",116,60))

    def test_common_defect_survives_reference_variations(self):
        reference = pattern()
        actual = reference.copy()
        actual[60:72,110:155] = 12
        a,b = reference.copy(),reference.copy()
        a[100:104,110:120] = 220
        b[100:104,250:260] = 220
        result = compare(actual,[("A.png",a),("B.png",b)])
        self.assertEqual(len(result.regions),1)
        region = result.regions[0]
        self.assertEqual((region.kind,region.x,region.y),("missing",110,60))
        self.assertEqual(result.reference_count,2)
        self.assertIsNotNone(result.distance)

    def test_report_explains_incompatible_references(self):
        result = compare(pattern(),[("wrong.png",np.zeros((80,80),np.uint8))])
        self.assertEqual(result.reference_count,0)
        self.assertIsNone(result.distance)
        self.assertIn("utilizável",result.message)
