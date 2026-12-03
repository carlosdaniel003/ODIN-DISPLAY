import struct
import unittest

from odin_display.windows_focus import (AUTO, MANUAL, SET, GET, PROPERTY_SET, FOCUS_ID,
                                        CONTROL, FocusRange, parse_range, parse_state, WindowsFocus, FocusState)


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


    def test_legacy_ranges_and_integer_bounds(self):
        description = struct.pack("<II24sII",GET|SET,72,bytes(24),1,0)
        members = struct.pack("<IIII",1,16,1,0)
        bounds = struct.pack("<IIii",5,0,10,210)
        self.assertEqual(parse_range(description+members+bounds),FocusRange(10,210,5))
        description = struct.pack("<II24sII",GET|SET,64,bytes(24),1,0)
        members = struct.pack("<IIII",1,8,1,0)
        self.assertEqual(parse_range(description+members+struct.pack("<ii",10,210)),FocusRange(10,210,1))

    def test_manual_capability_does_not_depend_on_range(self):
        native = WindowsFocus.__new__(WindowsFocus)
        native.state = FocusState(20,AUTO,AUTO|MANUAL)
        native.range = None
        self.assertTrue(native.manual)

    def test_range_negotiation(self):
        from unittest.mock import Mock
        native = WindowsFocus.__new__(WindowsFocus)
        description = struct.pack("<II24sII",GET|SET,72,bytes(24),1,0)
        response = description+struct.pack("<IIII",2,16,1,0)+struct.pack("<IIii",1,0,0,255)
        native._io = Mock(side_effect=[description,response])
        self.assertEqual(native._query_range(1),FocusRange(0,255,1))
        self.assertEqual([call.args[2] for call in native._io.call_args_list],[40,72])

    def test_manual_without_range_only_adjacent(self):
        from unittest.mock import Mock
        native = WindowsFocus.__new__(WindowsFocus)
        native.state = FocusState(20,AUTO,AUTO|MANUAL)
        native.range = None
        native._open = Mock(return_value=1)
        native._kernel = Mock()
        native._get = Mock(side_effect=[native.state,FocusState(21,MANUAL,3)])
        native._io = Mock()
        self.assertEqual(native.apply("manual",raw=21).value,21)
        native._get = Mock(return_value=FocusState(21,MANUAL,3))
        with self.assertRaises(ValueError):
            native.apply("manual",raw=100)
        self.assertEqual(native._io.call_count,1)
