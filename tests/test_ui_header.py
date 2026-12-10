"""Visual regression for the original AOI emblem, without camera hardware."""
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtGui import QColor, QImage, QPainter, QPen, QPolygonF
from PyQt6.QtWidgets import QApplication

from odin_display.ui_header import OdinMark, paint_odin_mark
from odin_display.ui_theme import CYAN


class OdinMarkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_original_geometry_with_display_accent(self):
        # Compare against the original AOI Qt drawing at two resolutions.
        for size in (34, 112):
            with self.subTest(size=size):
                actual = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
                actual.fill(Qt.GlobalColor.transparent)
                expected = actual.copy()
                painter = QPainter(actual)
                paint_odin_mark(painter, size)
                painter.end()

                painter = QPainter(expected)
                painter.setRenderHint(QPainter.RenderHint.Antialiasing)
                painter.scale(size / 24, size / 24)
                pen = QPen(QColor(CYAN), 1.7)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
                painter.setPen(pen)
                painter.drawPolygon(QPolygonF([QPointF(2, 21), QPointF(12, 3),
                                               QPointF(22, 21), QPointF(12, 15)]))
                painter.drawLine(QPointF(7, 12), QPointF(17, 12))
                painter.drawLine(QPointF(8, 8), QPointF(16, 20))
                painter.drawLine(QPointF(16, 8), QPointF(8, 20))
                painter.end()
                self.assertEqual(actual, expected)
                self.assertEqual(actual.pixelColor(0, 0).alpha(), 0)
                self.assertEqual(actual.pixelColor(size // 2, size // 2).name(), "#ffd84d")

    def test_header_footprint_unchanged(self):
        mark = OdinMark()
        self.assertEqual((mark.width(), mark.height()), (34, 34))
        mark.close()


if __name__ == "__main__":
    unittest.main()
