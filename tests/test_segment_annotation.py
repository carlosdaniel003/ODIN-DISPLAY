"""Regression tests for the offline segment annotation workspace."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import numpy as np

from odin_display.segment_annotation import initial_draft, list_crops, NAMES
from odin_display.segment_geometry import SEGMENTS, SIZE, bounds

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PyQt6.QtCore import QPointF, QPoint, Qt
from PyQt6.QtGui import QImage
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication
from odin_display.segment_annotation_canvas import AnnotationCanvas
from odin_display.segment_annotation_dialog import SegmentAnnotationDialog


class SegmentAnnotationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_catalog_excludes_originals(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("01_OK_HI/a.png", "01_OK_HI/a_ORIGINAL.png",
                         "02_NG_HI/b.PNG", "unlabelled/c.png"):
                path = root / name
                path.parent.mkdir(exist_ok=True)
                path.touch()
            self.assertEqual([p.name for p in list_crops(root)], ["a.png", "b.PNG"])

    def test_dark_and_missing_are_distinct(self):
        draft, registered = initial_draft(np.zeros(SIZE, np.uint8), "01_OK_OFF/a.png", ".")
        self.assertFalse(registered)
        self.assertEqual(tuple(draft.marks), NAMES)
        self.assertEqual(draft.observed_count, 0)
        draft.none_lit()
        self.assertTrue(all(m.observed == 0 and m.expected is None for m in draft.marks.values()))
        draft.set_mark("3B", "missing", (420,90,12,22))
        self.assertEqual((draft.marks["3B"].observed,draft.marks["3B"].expected),(0,1))
        draft.confirm()
        draft.set_mark("3B","off")
        self.assertFalse(draft.confirmed)
        draft.undo()
        self.assertTrue(draft.confirmed)
        self.assertEqual(draft.marks["3B"].state,"missing")
        draft.none_lit(normal=True)
        self.assertTrue(all(m.observed == m.expected == 0 for m in draft.marks.values()))
        with self.assertRaises(ValueError):
            draft.set_mark("3B","missing",(-1,0,10,10))

    def test_lit_suggestions_are_unconfirmed(self):
        pixels = np.full(SIZE,12,np.uint8)
        for seg in SEGMENTS:
            if seg.name in ("2B","2C","2E","2F","2G","3B","3C"):
                x,y,w,h = bounds(seg)
                pixels[y:y+h,x:x+w] = 240
        draft,registered = initial_draft(pixels,"01_OK_HI/a.png",".")
        self.assertTrue(registered)
        self.assertFalse(draft.confirmed)
        self.assertEqual(draft.marks["3B"].state,"lit")
        self.assertEqual(draft.marks["3A"].state,"off")
        self.assertEqual(draft.marks["3B"].origin,"suggested")

    def test_canvas_native_coordinates_and_drag(self):
        canvas = AnnotationCanvas()
        canvas.resize(1000,500)
        image = QImage(660,200,QImage.Format.Format_RGB888)
        image.fill(Qt.GlobalColor.black)
        draft,_ = initial_draft(np.zeros(SIZE,np.uint8),"01_OK_OFF/a.png",".")
        canvas.set_photo(image,draft)
        box = canvas.projected((400,70,20,30))
        point = canvas.native(QPointF(box.x(),box.y()))
        self.assertAlmostEqual(point.x(),400)
        self.assertAlmostEqual(point.y(),70)
        self.assertIsNone(canvas.native(QPointF(1,1)))
        drawn=[]
        canvas.drawn.connect(drawn.append)
        canvas.show()
        self.app.processEvents()
        QTest.mousePress(canvas,Qt.MouseButton.LeftButton,pos=box.topLeft().toPoint())
        QTest.mouseRelease(canvas,Qt.MouseButton.LeftButton,pos=box.bottomRight().toPoint())
        self.assertEqual(len(drawn),1)
        self.assertTrue(all(abs(a-b)<=2 for a,b in zip(drawn[0],(400,70,20,30))))
        canvas.close()

    def test_dialog_navigation_and_reopen_keep_saved_draft(self):
        with TemporaryDirectory() as directory:
            root=Path(directory)/"dataset"
            db=Path(directory)/"reports"/"annotations.sqlite3"
            folder=root/"01_OK_OFF"
            folder.mkdir(parents=True)
            image=QImage(660,200,QImage.Format.Format_RGB888)
            image.fill(Qt.GlobalColor.black)
            for name in ("a.png","b.png"):
                self.assertTrue(image.save(str(folder/name)))
            before={p:p.read_bytes() for p in root.rglob("*.png")}
            dialog=SegmentAnnotationDialog(root,db=db)
            self.assertEqual(len(dialog.paths),2)
            dialog._none(False)
            dialog._navigate(1)
            self.assertEqual(dialog.draft.observed_count,0)
            dialog._navigate(-1)
            self.assertEqual(dialog.draft.observed_count,30)
            self.assertEqual(before,{p:p.read_bytes() for p in root.rglob("*.png")})
            dialog.deleteLater()
            self.app.processEvents()
            reopened=SegmentAnnotationDialog(root,db=db)
            self.assertEqual(reopened.draft.observed_count,30)
            self.assertEqual(len(reopened.saved),1)
            reopened.deleteLater()
            self.app.processEvents()
