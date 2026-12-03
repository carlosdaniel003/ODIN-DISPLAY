"""Exercise the real Qt mouse gesture dispatch with synthetic images."""
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtGui import QImage
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication
from odin_display.mask_canvas import MaskCanvas


class MaskCanvasTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        image = QImage(400,400,QImage.Format.Format_RGB888)
        image.fill(0)
        self.canvas = MaskCanvas(image)
        self.canvas.resize(400,400)
        self.canvas.masks = [{"id":"A","roi":[.1,.1,.2,.2]}]
        self.events = []
        self.canvas.toggled.connect(lambda mid:self.events.append(("toggle",mid)))
        self.canvas.moved.connect(lambda mid,roi:self.events.append(("move",mid,roi)))
        self.canvas.added.connect(lambda roi:self.events.append(("add",roi)))
        self.canvas.delete_requested.connect(lambda:self.events.append(("delete",)))
        self.canvas.show()
        self.app.processEvents()
        self.canvas.repaint()

    def tearDown(self):
        self.canvas.close()
        self.canvas.deleteLater()
        self.app.processEvents()

    def test_click_toggles_right_click_selects_delete(self):
        QTest.mouseClick(self.canvas,Qt.MouseButton.LeftButton,pos=QPoint(80,80))
        self.assertEqual(self.events,[("toggle","A")])
        QTest.mouseClick(self.canvas,Qt.MouseButton.RightButton,pos=QPoint(80,80))
        self.assertEqual(self.canvas.selected,"A")
        QTest.keyClick(self.canvas,Qt.Key.Key_Delete)
        self.assertEqual(self.events,[("toggle","A"),("delete",)])

    def test_drag_moves_without_toggle(self):
        QTest.mousePress(self.canvas,Qt.MouseButton.LeftButton,pos=QPoint(80,80))
        QTest.mouseMove(self.canvas,QPoint(160,160))
        QTest.mouseRelease(self.canvas,Qt.MouseButton.LeftButton,pos=QPoint(160,160))
        self.assertEqual(len(self.events),1)
        self.assertEqual(self.events[0][:2],("move","A"))
        for actual,expected in zip(self.events[0][2],[.3,.3,.2,.2]):
            self.assertAlmostEqual(actual,expected)

    def test_empty_drag_creates(self):
        QTest.mousePress(self.canvas,Qt.MouseButton.LeftButton,pos=QPoint(200,200))
        QTest.mouseMove(self.canvas,QPoint(260,260))
        QTest.mouseRelease(self.canvas,Qt.MouseButton.LeftButton,pos=QPoint(260,260))
        self.assertEqual(len(self.events),1)
        self.assertEqual(self.events[0][0],"add")
