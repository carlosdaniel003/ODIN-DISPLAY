import unittest

from PyQt6.QtGui import QColor, QImage, QPainter
from PyQt6.QtCore import QRect

from odin_display.segment_reader import read_segments


class ReaderTests(unittest.TestCase):
    def test_blue_light_and_dark_are_local(self):
        img=QImage(100,50,QImage.Format.Format_RGB32)
        img.fill(QColor("black"))
        p=QPainter(img)
        p.fillRect(QRect(0,0,50,50),QColor(0,0,240))
        p.end()
        result=read_segments(img,[{"id":"A","roi":[0,0,.5,1]},{"id":"B","roi":[.5,0,.5,1]}])
        self.assertEqual(result,{"A":[240,240],"B":[0,0]})

    def test_tiny_mask_rejected(self):
        img=QImage(100,100,QImage.Format.Format_RGB32)
        img.fill(QColor("white"))
        self.assertIsNone(read_segments(img,[{"id":"A","roi":[0,0,.02,.02]}])["A"])


if __name__ == "__main__":
    unittest.main()
