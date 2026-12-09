"""Exercise the diagnostic audit against actual synthetic PNG files."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import cv2
import numpy as np

from odin_display.audit_defect_detail import main


class DefectAuditTests(unittest.TestCase):
    def test_read_only_report(self):
        with TemporaryDirectory() as d:
            root=Path(d)
            dataset=root/"dataset"
            reference=np.full((200,660),12,np.uint8)
            for x in (40,110,180,250,320,390):
                reference[60:72,x:x+45]=220
            actual=reference.copy()
            actual[60:72,110:155]=12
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
            self.assertEqual(report["images"][0]["regions"][0]["x"],110)
            self.assertTrue(report["diagnostic_only"])
            self.assertEqual(main(argv),2)
            self.assertEqual(before,{p:p.read_bytes() for p in dataset.rglob("*.png")})
