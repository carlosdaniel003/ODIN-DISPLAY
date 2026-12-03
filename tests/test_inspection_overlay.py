import os
import unittest
os.environ.setdefault("QT_QPA_PLATFORM","offscreen")

from PyQt6.QtCore import QRectF
from PyQt6.QtGui import QImage,QPainter
from PyQt6.QtWidgets import QApplication
from odin_display.inspection_overlay import mask_rect,paint_masks
from odin_display.inspection_visual import MaskReading,InspectionView
from odin_display.preview import LivePreview


class OverlayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])

    def test_crop_mapping_and_paint(self):
        fitted=QRectF(10,20,200,100)
        self.assertEqual(mask_rect(fitted,(.1,.2,.3,.4)),QRectF(30,40,60,40))
        image=QImage(240,150,QImage.Format.Format_RGB888)
        image.fill(0)
        p=QPainter(image)
        try:
            paint_masks(p,fitted,(MaskReading("MASK_001",(.1,.2,.3,.4),"on","on"),))
        finally:
            p.end()
        self.assertGreater(image.pixelColor(45,50).green(),0)

    def test_preview_uses_evaluated_crop_without_camera(self):
        preview=LivePreview()
        preview.resize(400,200)
        frame=QImage(200,100,QImage.Format.Format_RGB888)
        frame.fill(0)
        view=InspectionView("CHECK HI","active","Leitura",(MaskReading("A",(.1,.2,.3,.4),"on","on"),))
        preview.set_inspection_view(view,frame)
        preview.show()
        self.app.processEvents()
        self.assertGreater(preview.grab().toImage().pixelColor(80,60).green(),0)
        preview.set_inspection_view(None,None)
        self.app.processEvents()
        self.assertIsNone(preview._inspection_image)
        preview.close()
