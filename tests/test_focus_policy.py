import unittest
from enum import Enum, IntFlag
from odin_display.focus_policy import choose_focus, normalize_focus, focus_target, has_feature


class FocusPolicyTests(unittest.TestCase):
    def test_default_auto(self):
        self.assertEqual(choose_focus(None, True, True), {"mode":"auto"})

    def test_saved_manual_is_restored(self):
        p = {"mode":"manual","distance":.237}
        self.assertEqual(choose_focus(p, True, True), p)

    def test_unsupported_manual_falls_back(self):
        p = {"mode":"manual","distance":.237}
        self.assertEqual(choose_focus(p,True,False), {"mode":"auto"})
        self.assertEqual(choose_focus(p,False,False), {"mode":"driver"})

    def test_no_guessed_manual_distance(self):
        self.assertEqual(choose_focus(None,False,True), {"mode":"driver"})

    def test_corrupted_preference(self):
        for d in (None, {}, {"mode":"manual","distance":-1}, {"mode":"manual","distance":float("nan")}):
            self.assertEqual(normalize_focus(d), {"mode":"auto"})

    def test_sensor_coordinates_for_rotation(self):
        roi = (.1,.2,.2,.2)
        expected = {0:(.2,.3),90:(.3,.8),180:(.8,.7),270:(.7,.2)}
        for rotation,p in expected.items():
            for a,b in zip(focus_target(roi,rotation),p):
                self.assertAlmostEqual(a,b)


class FeatureCompatibilityTests(unittest.TestCase):
    class Feature(Enum):
        NONE = 0
        EXPOSURE = 2
        TARGET = 16
        DISTANCE = 32
        COMBINED = 50

    def test_plain_enum_without_bitwise_operator(self):
        f = self.Feature
        with self.assertRaises(TypeError):
            _ = f.COMBINED & f.EXPOSURE
        self.assertTrue(has_feature(f.COMBINED, f.EXPOSURE))
        self.assertTrue(has_feature(f.COMBINED, f.TARGET))
        self.assertTrue(has_feature(f.COMBINED, f.DISTANCE))
        self.assertFalse(has_feature(f.NONE, f.EXPOSURE))
        self.assertFalse(has_feature(f.EXPOSURE, f.DISTANCE))

    def test_integer_and_flag_values(self):
        class Flags(IntFlag):
            EXPOSURE = 2
            DISTANCE = 32
        self.assertTrue(has_feature(34, Flags.DISTANCE))
        self.assertTrue(has_feature(Flags.EXPOSURE | Flags.DISTANCE, Flags.EXPOSURE))
        self.assertFalse(has_feature(0, Flags.DISTANCE))
        self.assertFalse(has_feature(34, 0))
