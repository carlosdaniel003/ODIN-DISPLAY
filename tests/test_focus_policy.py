import unittest
from odin_display.focus_policy import choose_focus, normalize_focus, focus_target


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
