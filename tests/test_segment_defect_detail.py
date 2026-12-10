"""V3-only NG diagnostic regressions; no production weights required."""
from types import SimpleNamespace
from unittest.mock import Mock,patch
import unittest
import numpy as np

from odin_display.defect_detail import compare_states
from odin_display.segment_defect_detail import SegmentDefectDetail
from odin_display.segment_geometry import SEGMENTS,SIZE,bounds,register_segments
from odin_display.display_patterns import HI_EXPECTED

NAMES=tuple(s.name for s in SEGMENTS)
BT=tuple(int(c in glyph) for glyph in ("CDEFG","DEF","BCDEF","ADEFG") for c in "ABCDEFG")+(0,0)


class SegmentDefectDetailTests(unittest.TestCase):
    def test_neural_states_not_optical_labels_and_geometry_for_rectangles(self):
        values=np.zeros(SIZE,np.uint8)
        reference=np.ones(SIZE,np.uint8)
        actual=list(BT)
        actual[NAMES.index("4D")]=0
        predictor=Mock()
        predictor.training_support={n:{"on":1,"off":1} for n in NAMES}
        predictor.predict.side_effect=[tuple(.99 if v else .01 for v in a) for a in (actual,BT)]
        service=SegmentDefectDetail()
        with patch.object(service,"_load",return_value=predictor), \
             patch("odin_display.segment_defect_detail.register_segments",return_value=(3,-2)), \
             patch("odin_display.segment_defect_detail.reference_images",return_value=[("01_OK_BT/a.png",reference)]):
            result=service.inspect_values(values,"dataset")
        self.assertEqual([(r.segment,r.kind,r.x,r.y) for r in result.regions],[("4D","missing",477,157)])
        self.assertIn("ODIN SEGMENT V3",result.message)
        self.assertEqual(predictor.predict.call_count,2)

    def test_uncertain_and_unseen_states_not_marked(self):
        p=Mock()
        p.training_support={n:{"on":1,"off":1} for n in NAMES}
        p.training_support["1A"]["on"]=0
        scores=[.99 if v else .01 for v in BT]
        scores[0]=.99
        scores[NAMES.index("4D")]=.5
        p.predict.return_value=scores
        states=SegmentDefectDetail._states(p,np.zeros(SIZE,np.uint8))
        self.assertIsNone(states[0])
        self.assertIsNone(states[NAMES.index("4D")])
        self.assertFalse(compare_states(states,[("01_OK_BT/a.png",BT)],0,0).regions)

    def test_geometry_failure_does_not_load_model(self):
        service=SegmentDefectDetail()
        with patch.object(service,"_load") as load:
            result=service.inspect_values(np.zeros(SIZE,np.uint8),"dataset")
            load.assert_not_called()
        self.assertFalse(result.regions)

    def test_model_failure_never_calls_optical_fallback(self):
        service=SegmentDefectDetail()
        with patch.object(service,"_load",side_effect=ValueError("invalid checkpoint")), \
             patch("odin_display.segment_defect_detail.register_segments",return_value=(0,0)), \
             patch("odin_display.segment_defect_detail.reference_images") as refs:
            with self.assertRaisesRegex(ValueError,"invalid checkpoint"):
                service.inspect_values(np.zeros(SIZE,np.uint8),"dataset")
            refs.assert_not_called()

    def test_shared_bt_variation_and_ambiguous_mode(self):
        actual=list(BT)
        for n in ("2B","2C","2G"):
            actual[NAMES.index(n)]=1
        actual[NAMES.index("4D")]=0
        r=compare_states(actual,[("01_OK_BT/a.png",BT)],0,0)
        self.assertEqual([(s.segment,s.kind) for s in r.regions],[("4D","missing")])
        self.assertFalse(compare_states(actual,[("01_OK_BT/a.png",BT),("01_OK_USB/b.png",BT)],0,0).regions)

    def test_only_i_localizes_all_five_missing_h_segments(self):
        actual=tuple(0 if n.startswith("2") else v for n,v in zip(NAMES,HI_EXPECTED))
        values=np.zeros(SIZE,np.uint8)
        reference=np.zeros(SIZE,np.uint8)
        for seg,v,expected in zip(SEGMENTS,actual,HI_EXPECTED):
            x,y,w,h=bounds(seg)
            if v:
                values[y:y+h,x:x+w]=240
            if expected:
                reference[y:y+h,x:x+w]=240
        self.assertIsNone(register_segments(values))
        self.assertIsNotNone(register_segments(values,lit_names=("3B","3C")))
        predictor=Mock()
        predictor.training_support={n:{"on":1,"off":1} for n in NAMES}
        predictor.predict.side_effect=[tuple(.99 if v else .01 for v in a) for a in (actual,HI_EXPECTED)]
        service=SegmentDefectDetail()
        with patch.object(service,"_load",return_value=predictor), \
             patch("odin_display.segment_defect_detail.reference_images",return_value=[("01_OK_HI/a.png",reference)]):
            result=service.inspect_values(values,"dataset")
        self.assertEqual([(r.segment,r.kind) for r in result.regions],
                         [(n,"missing") for n in ("2B","2C","2E","2F","2G")])

    def test_large_non_whole_glyph_difference_still_abstains(self):
        actual=list(HI_EXPECTED)
        for i in (0,2,4,14,17,22):
            actual[i]=1-actual[i]
        result=compare_states(tuple(actual),[("01_OK_HI/a.png",HI_EXPECTED)],0,0,
                              allow_whole_character=True)
        self.assertFalse(result.regions)

    def test_missing_glyph_with_competing_mode_abstains(self):
        actual=tuple(0 if n.startswith("2") else v for n,v in zip(NAMES,HI_EXPECTED))
        result=compare_states(actual,[("01_OK_HI/a.png",HI_EXPECTED),
                                      ("01_OK_USB/b.png",HI_EXPECTED)],0,0,
                              allow_whole_character=True)
        self.assertFalse(result.regions)

    def test_v3_bt_cg_variation_only_marks_real_defect(self):
        actual=list(BT)
        for name in ("2C","2G"):
            actual[NAMES.index(name)]=1
        actual[NAMES.index("4D")]=0
        predictor=Mock()
        predictor.training_support={name:{"on":1,"off":1} for name in NAMES}
        predictor.predict.side_effect=[tuple(.99 if v else .01 for v in states)
                                       for states in (actual,BT)]
        service=SegmentDefectDetail()
        with patch.object(service,"_load",return_value=predictor), \
             patch("odin_display.segment_defect_detail.register_segments",return_value=(0,0)), \
             patch("odin_display.segment_defect_detail.reference_images",
                   return_value=[("01_OK_BT/a.png",np.ones(SIZE,np.uint8))]):
            result=service.inspect_values(np.zeros(SIZE,np.uint8),"dataset")
        self.assertEqual([(r.segment,r.kind) for r in result.regions],[("4D","missing")])
        self.assertAlmostEqual(result.distance,3/30)
        self.assertEqual(predictor.predict.call_count,2)

    def test_bt_cg_preserves_other_faults_and_ambiguity(self):
        actual=list(BT)
        for name in ("2C","2G","1A"):
            actual[NAMES.index(name)]=1
        actual[NAMES.index("4D")]=0
        refs=[("01_OK_BT/a.png",BT)]
        result=compare_states(tuple(actual),refs,0,0)
        self.assertEqual([(r.segment,r.kind) for r in result.regions],
                         [("1A","extra"),("4D","missing")])
        self.assertFalse(compare_states(tuple(actual),refs+[("01_OK_USB/a.png",BT)],0,0).regions)

    def test_bt_cg_with_uncertain_second_glyph_does_not_defer(self):
        actual=list(BT)
        for name in ("2C","2G"):
            actual[NAMES.index(name)]=1
        actual[NAMES.index("2B")]=None
        actual[NAMES.index("4D")]=0
        result=compare_states(tuple(actual),[("01_OK_BT/a.png",BT)],0,0)
        self.assertEqual([(r.segment,r.kind) for r in result.regions],
                         [("2C","extra"),("2G","extra"),("4D","missing")])
