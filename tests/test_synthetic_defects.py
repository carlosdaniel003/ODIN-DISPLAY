import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import cv2
import numpy as np

from odin_display.generate_defects import digest, generate
from odin_display.segment_geometry import SEGMENTS, SIZE, bounds, read_segments
from odin_display.synthetic_defects import Fault, Reference, proposals, render, valid_pattern


def reference(mode, glyphs, indicators=(0,0)):
    pixels=np.full(SIZE,12,np.uint8)
    states=tuple(int(c in glyph) for glyph in glyphs for c in 'ABCDEFG')+indicators
    for seg,state in zip(SEGMENTS,states):
        x,y,w,h=bounds(seg)
        if state:
            pixels[y:y+h,x:x+w]=240
    assert read_segments(pixels)==(0,0,states)
    return Reference(f'01_OK_{mode}/crop.png',mode,digest(pixels),pixels,0,0,states)


class SyntheticDefectTests(unittest.TestCase):
    def setUp(self):
        self.hi=reference('HI',('','BCEFG','BC',''))
        self.bt=reference('BT',('CDEFG','DEF','BCDEF','ADEFG'))
        self.fm=reference('FM',('','ABC','ACDEFG','ABCDEF'),(1,1))
        self.refs=[self.hi,self.bt,self.fm]

    def test_h_without_i_is_generated(self):
        fault=Fault('character_missing',(15,16))
        self.assertIn(fault,list(proposals(self.hi)))
        result,reason=render(self.hi,fault,self.refs)
        self.assertEqual(reason,'accepted')
        values,states,donor=result
        self.assertIsNone(donor)
        self.assertEqual(states[14:21],(0,)*7)
        self.assertEqual(states[7:14],self.hi.states[7:14])
        self.assertNotEqual(digest(values),self.hi.digest)
        self.assertEqual(digest(self.hi.pixels),self.hi.digest)

    def test_extra_uses_same_position_lit_donor(self):
        result,reason=render(self.hi,Fault('extra',(2,)),self.refs)
        self.assertEqual(reason,'accepted')
        _,states,donor=result
        self.assertEqual(states[2],1)
        self.assertEqual(donor.path,self.bt.path)
        self.assertEqual(states[:2]+states[3:],self.hi.states[:2]+self.hi.states[3:])

    def test_no_donor_does_not_invent_light(self):
        result,reason=render(self.hi,Fault('extra',(0,)),[self.hi])
        self.assertIsNone(result)
        self.assertEqual(reason,'no_lit_donor')

    def test_known_ok_off_and_valid_fm_changes_rejected(self):
        self.assertTrue(valid_pattern(self.hi.states,self.refs))
        self.assertTrue(valid_pattern((0,)*30,self.refs))
        # Add G to the last 0, producing a legitimate 8.
        result,reason=render(self.fm,Fault('extra',(27,)),self.refs)
        self.assertIsNone(result)
        self.assertEqual(reason,'valid_or_ambiguous_pattern')
        variation=self.bt.states[:7]+(0,1,1,1,1,1,1)+self.bt.states[14:]
        self.assertTrue(valid_pattern(variation,self.refs))

    def test_output_is_reproducible_separate_and_read_only(self):
        with TemporaryDirectory() as d:
            root=Path(d); dataset=root/'dataset'
            for ref in self.refs:
                path=dataset/ref.path
                path.parent.mkdir(parents=True)
                path.write_bytes(cv2.imencode('.png',ref.pixels)[1].tobytes())
            off=dataset/'01_OK_OFF'/'off.png';off.parent.mkdir()
            off.write_bytes(cv2.imencode('.png',np.zeros(SIZE,np.uint8))[1].tobytes())
            before={p:p.read_bytes() for p in dataset.rglob('*.png')}
            with self.assertRaises(ValueError):generate(dataset,dataset/'synthetic')
            a=generate(dataset,root/'a');b=generate(dataset,root/'b')
            self.assertEqual(a,b)
            self.assertGreater(a['generated'],0)
            self.assertFalse(a['training_authorized'])
            self.assertFalse(a['independent_test'])
            self.assertTrue(all(r['review_required'] for r in a['images']))
            self.assertNotIn('OFF',a['by_mode'])
            self.assertEqual(len({r['pixel_sha256'] for r in a['images']}),a['generated'])
            self.assertEqual(json.loads((root/'a'/'manifest.json').read_text(encoding='utf-8'))['generated'],a['generated'])
            for row in a['images']:
                values=cv2.imread(str(root/'a'/row['file']),cv2.IMREAD_GRAYSCALE)
                self.assertEqual(digest(values),row['pixel_sha256'])
            with self.assertRaises(ValueError):generate(dataset,root/'a')
            self.assertEqual(before,{p:p.read_bytes() for p in dataset.rglob('*.png')})
