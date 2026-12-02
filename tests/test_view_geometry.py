import unittest

from PyQt6.QtCore import QRectF, QSize
from PyQt6.QtGui import QColor, QImage

from odin_display.view_geometry import FULL_ROI, fit_rect, judgment_image, normalize_roi, pixel_roi, selection_roi


class GeometryTests(unittest.TestCase):
    def test_letterbox_drag(self):
        size = QSize(1920, 1080)
        fitted = fit_rect(size, QRectF(0, 0, 1000, 1000))
        self.assertAlmostEqual(fitted.y(), 218.75)
        roi = selection_roi(QRectF(250, 359.375, 500, 281.25), fitted, size)
        self.assertEqual(pixel_roi(size, roi).getRect(), (480, 270, 960, 540))

    def test_outside_and_tiny_drag(self):
        size = QSize(100, 100)
        fitted = QRectF(0, 50, 100, 100)
        self.assertIsNone(selection_roi(QRectF(0, 0, 10, 10), fitted, size))
        self.assertIsNone(selection_roi(QRectF(0, 50, 2, 2), fitted, size))

    def test_rotation_then_crop(self):
        original = QImage(40, 20, QImage.Format.Format_RGB32)
        original.fill(QColor("red"))
        result = judgment_image(original, 90, (0, 0, .5, .5))
        self.assertEqual((result.width(), result.height()), (10, 20))
        self.assertEqual((original.width(), original.height()), (40, 20))

    def test_invalid_roi(self):
        for invalid in (None, (0, 0, -1, .5), (float("nan"), 0, 1, 1), (.8, 0, .5, 1)):
            self.assertEqual(normalize_roi(invalid), FULL_ROI)

    def test_full_resolution(self):
        self.assertEqual(pixel_roi(QSize(1920, 1080), FULL_ROI).getRect(), (0, 0, 1920, 1080))


if __name__ == "__main__":
    unittest.main()
