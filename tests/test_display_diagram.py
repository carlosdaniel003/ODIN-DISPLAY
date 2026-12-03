import os
import unittest
os.environ.setdefault("QT_QPA_PLATFORM","offscreen")

from PyQt6.QtCore import QRectF,QSize
from PyQt6.QtGui import QImage
from PyQt6.QtWidgets import QApplication
from odin_display.display_diagram import DisplayDiagram,segment_rect,segment_polygon,NEUTRAL
from odin_display.inspection_visual import MaskReading,COLORS
from odin_display.preview import LivePreview


class DiagramTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])

    def test_geometry_retains_relative_positions_and_bounds(self):
        r=segment_rect(QRectF(10,20,200,100),(.1,.2,.3,.4))
        self.assertEqual(r,QRectF(30,40,60,40))
        for rect,count in ((QRectF(10,20,60,10),6),(QRectF(10,20,10,60),6),(QRectF(10,20,10,10),8)):
            polygon=segment_polygon(rect)
            self.assertEqual(len(polygon),count)
            self.assertEqual(polygon.boundingRect(),rect)

    def test_idle_readings_and_clear(self):
        d=DisplayDiagram()
        d.set_layout([{"id":"A","roi":[.1,.2,.3,.1]},{"id":"B","roi":[.6,.2,.05,.3]}],QSize(660,200))
        self.assertEqual(d.segment_ids,("A","B"))
        self.assertEqual(d.color_for("A"),NEUTRAL)
        d.set_readings([MaskReading("A",(.1,.2,.3,.1),"on","on"),MaskReading("B",(.6,.2,.05,.3),"off","on")])
        self.assertEqual(d.color_for("A"),COLORS["on"])
        self.assertEqual(d.color_for("B"),COLORS["pending"])
        d.set_readings(())
        self.assertEqual(d.segment_ids,("A","B"))
        self.assertEqual(d.color_for("A"),NEUTRAL)
        d.close()

    def test_reading_geometry_replaces_idle_recipe(self):
        d=DisplayDiagram()
        d.set_layout([{"id":"OLD","roi":[.1,.1,.2,.1]}])
        d.set_readings([MaskReading("NEW",(.2,.3,.3,.1),"off","off")],QSize(660,200))
        self.assertEqual(d.segment_ids,("NEW",))
        self.assertEqual(d.color_for("NEW"),COLORS["off"])
        d.close()

    def test_draw_colored_segment_without_camera(self):
        d=DisplayDiagram()
        d.resize(400,200)
        d.set_readings([MaskReading("A",(.1,.2,.3,.4),"on","on")],QSize(200,100))
        d.show()
        self.app.processEvents()
        d.repaint()
        r=segment_rect(d._fitted,(.1,.2,.3,.4))
        self.assertGreater(d.grab().toImage().pixelColor(r.center().toPoint()).green(),150)
        d.close()

    def test_review_image_has_no_overlay(self):
        preview=LivePreview()
        preview.resize(400,200)
        frame=QImage(200,100,QImage.Format.Format_RGB888)
        frame.fill(0)
        preview.set_review_frame(frame)
        preview.show()
        self.app.processEvents()
        self.assertEqual(preview.grab().toImage().pixelColor(80,60).green(),0)
        preview.set_review_frame(None)
        self.assertIsNone(preview._review_frame)
        preview.close()
