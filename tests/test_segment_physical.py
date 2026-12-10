"""Offline paired validation tests, no camera or production data."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock
import numpy as np
import cv2

from odin_display.segment_physical_data import snapshot,select
from odin_display.audit_segment_physical import compare,evaluate_pair,group_summary
from odin_display.segment_training_data import SegmentSample
from odin_display.segment_geometry import SIZE


def sample(file,digest,observed=None,reviewed=False):
    return SegmentSample(file,"bytes",digest,1,True,reviewed,
                         (0,)*30 if observed is None else observed,(None,)*30,
                         np.zeros(SIZE,np.uint8))


class PhysicalTests(unittest.TestCase):
    def test_catalogue_requires_mode_and_plate_session(self):
        with TemporaryDirectory() as d:
            root=Path(d)
            path=root/"01_OK_HI"/"P01_S01"/"a.png"
            path.parent.mkdir(parents=True)
            path.write_bytes(cv2.imencode(".png",np.zeros(SIZE,np.uint8))[1].tobytes())
            self.assertEqual(snapshot(root)[0][0],"01_OK_HI/P01_S01/a.png")
            path.rename(path.parent.parent/"a.png")
            with self.assertRaisesRegex(ValueError,"placa_sessao"):
                snapshot(root)

    def test_exclude_known_and_duplicate_pixels(self):
        rows=[sample("01_OK_HI/P01/a.png","a"),sample("01_OK_HI/P01/b.png","b"),
              sample("01_OK_HI/P02/c.png","b")]
        selected,excluded=select(rows,{"a"})
        self.assertEqual([s.file for s in selected],[rows[1].file])
        self.assertEqual([r["reason"] for r in excluded],["historical_pixels","duplicate_pixels"])
        with self.assertRaisesRegex(ValueError,"Nenhuma captura"):
            select(rows,{"a","b"})

    def test_unknown_and_uncertain_are_distinct(self):
        s=sample("02_NG_HI/P01/a.png","a",(0,1,None)+(0,)*27)
        a=[.01,.5,.99]+[.01]*27
        b=[.5,.99,.01]+[.01]*27
        result=compare([[a],[b]],[s])
        self.assertEqual(result["paired"],{"both_correct":27,"v2_only_correct":1,
            "v3_only_correct":1,"neither_correct":0,"unknown_reference":1})
        self.assertEqual(len(result["disagreements"]),3)

    def test_alternate_inference_order_and_group(self):
        rows=[sample("01_OK_HI/P01/a.png","a"),sample("01_OK_OFF/P02/b.png","b")]
        p,q=Mock(),Mock()
        p.predict.return_value=(.01,)*30
        q.predict.return_value=(.01,)*30
        scores,times,changes=evaluate_pair(rows,[p,q],repeats=2)
        self.assertEqual([len(t) for t in times],[4,4])
        self.assertEqual(changes,[0,0])
        self.assertEqual((p.predict.call_count,q.predict.call_count),(9,9))
        folders,groups=group_summary(rows,scores)
        self.assertEqual(groups["P01"]["v2"]["correct"],30)
        self.assertEqual(folders["01_OK_OFF"]["v3"]["correct"],30)
