import struct
import unittest

from odin_display.windows_focus import (AUTO, MANUAL, SET, GET, PROPERTY_SET, FOCUS_ID,
                                        CONTROL, FocusRange, parse_range, parse_state)


class WindowsFocusTests(unittest.TestCase):
    def test_range_uses_driver_step(self):
        description = struct.pack("<II24sII",GET|SET,72,bytes(24),1,0)
        members = struct.pack("<IIII",2,16,1,0)
        bounds = struct.pack("<IIii",5,0,10,210)
        r = parse_range(description+members+bounds)
        self.assertEqual(r,FocusRange(10,210,5))
        self.assertEqual(r.raw(.51),110)
        self.assertAlmostEqual(r.normalized(110),.5)

    def test_invalid_range_does_not_guess(self):
        self.assertIsNone(parse_range(bytes(4)))
        self.assertIsNone(parse_range(struct.pack("<II24sII",GET,40,bytes(24),0,0)))

    def test_state_and_capabilities(self):
        data = CONTROL.pack(PROPERTY_SET,FOCUS_ID,GET,120,MANUAL,AUTO|MANUAL)
        state = parse_state(data)
        self.assertEqual((state.value,state.mode,state.capabilities),(120,MANUAL,3))
        with self.assertRaises(OSError):
            parse_state(bytes(12))

    def test_range_quantization_never_exceeds_maximum(self):
        r = FocusRange(3,20,5)
        self.assertEqual(r.raw(1.),18)
        self.assertEqual(r.raw(0.),3)
        self.assertEqual(r.normalized(18),1.)
