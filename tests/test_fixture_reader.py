import unittest
from PyQt6.QtGui import QImage,QColor
from odin_display.fixture_reader import split_fixture_frame,read_fixture
from odin_display.fixture_model import LENGTH
from odin_display.view_geometry import judgment_image


class FixtureReaderTests(unittest.TestCase):
    def test_full_context_does_not_change_native_judgment_crop(self):
        image=QImage(80,48,QImage.Format.Format_RGB888)
        image.fill(QColor("black"))
        for y in range(48):
            for x in range(80):
                image.setPixelColor(x,y,QColor(x,y,x+y))
        for rotation in (0,90,180,270):
            with self.subTest(rotation=rotation):
                roi=(.2,.1,.6,.7)
                full,crop=split_fixture_frame(image,rotation,roi)
                self.assertEqual(crop,judgment_image(image,rotation,roi))
                self.assertEqual(len(read_fixture(full)),LENGTH)
