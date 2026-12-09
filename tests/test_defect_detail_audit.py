"""Exercise the diagnostic audit against actual synthetic PNG files."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import cv2
import numpy as np

from odin_display.audit_defect_detail import main
from odin_display.segment_geometry import SEGMENTS, SIZE, bounds


class DefectAuditTests(unittest.TestCase):
    def test_read_only_report(self):
        with TemporaryDirectory() as d:
            root=Path(d)
            dataset=root/"dataset"
            reference=np.full(SIZE,12,np.uint8)
            glyphs=('CDEFG','DEF','BCDEF','ADEFG')
            for seg in SEGMENTS[:28]:
                if seg.name[1] in glyphs[int(seg.name[0])-1]:
                    x,y,w,h=bounds(seg)
                    reference[y:y+h,x:x+w]=220
            actual=reference.copy()
            x,y,w,h=bounds(next(s for s in SEGMENTS if s.name=='4D'))
            actual[y:y+h,x:x+w]=12
            for folder,values in (("01_OK_BT",reference),("02_NG_BT",actual)):
                path=dataset/folder/"crop.png"
                path.parent.mkdir(parents=True)
                path.write_bytes(cv2.imencode(".png",values)[1].tobytes())
            before={p:p.read_bytes() for p in dataset.rglob("*.png")}
            output=root/"audit.json"
            argv=["--dataset",str(dataset),"--report",str(output)]
            self.assertEqual(main(argv),0)
            report=json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual((report["localized"],report["total"]),(1,1))
            self.assertEqual(report["images"][0]["regions"][0]["kind"],"missing")
            self.assertEqual(report["images"][0]["regions"][0]["segment"],"4D")
            self.assertEqual(report["images"][0]["regions"][0]["x"],474)
            self.assertEqual(report["schema"],"odin-defect-detail-audit-v2")
            self.assertTrue(report["diagnostic_only"])
            self.assertEqual(main(argv),2)
            self.assertEqual(before,{p:p.read_bytes() for p in dataset.rglob("*.png")})
