import unittest
from odin_display.checks import Sequence, ON, OFF
from odin_display.blink_policy import is_blinking
from odin_display.inspection_visual import build_view
from test_auto_ng import plan, feed


def armed():
    p=plan()
    p["checks"][1].pop("blinking")
    s=Sequence(p,auto_ng=True)
    feed(s,"00000000",0)
    feed(s,"11000000",.5)
    return s


class BlinkNGTests(unittest.TestCase):
    def test_default_and_override(self):
        self.assertTrue(is_blinking({"name":"BLUETOOTH"}))
        self.assertTrue(is_blinking({"name":"BLUE"}))
        self.assertFalse(is_blinking({"name":"BLUE","blinking":False}))
        self.assertTrue(is_blinking({"name":"FM","blinking":True}))

    def test_same_defect_on_two_pulses(self):
        s=armed()
        feed(s,"00111000",1,9)
        self.assertEqual(s.results,["OK","PENDENTE","PENDENTE"])
        feed(s,"00000000",2,9)
        self.assertTrue(s.blink_dark)
        self.assertEqual(s.auto_diagnostic["pulses"],1)
        v=build_view(s,1)
        self.assertIn("INTERVALO APAGADO NORMAL",v.caption)
        self.assertFalse(any(m.failed for m in v.masks))
        feed(s,"00111000",3,5)
        self.assertEqual(s.status,"NG")
        self.assertEqual(s.ng_source,"auto_blink")
        self.assertEqual(s.failed,[("5",ON,OFF)])
        self.assertEqual(s.auto_diagnostic["pulses"],2)
        self.assertIn("congelado",build_view(s,1).caption)

    def test_correct_second_pulse_approves(self):
        s=armed()
        feed(s,"00111000",1,9)
        feed(s,"00000000",2,9)
        feed(s,"00111100",3,5)
        self.assertEqual(s.results,["OK","OK","PENDENTE"])

    def test_changed_defect_does_not_combine(self):
        s=armed()
        feed(s,"00111000",1,9)
        feed(s,"00000000",2,9)
        feed(s,"00110100",3,9)
        self.assertEqual(s.status,"AGUARDANDO")
        self.assertEqual(s.auto_diagnostic["pulses"],1)

    def test_long_off_does_not_combine(self):
        s=armed()
        feed(s,"00111000",1,9)
        feed(s,"00000000",2,24)
        feed(s,"00111000",4.7,9)
        self.assertEqual(s.status,"AGUARDANDO")

    def test_gap_invalidates_previous_pulse(self):
        s=armed()
        feed(s,"00111000",1,9)
        feed(s,"00000000",2,9)
        s.missing()
        feed(s,"00111000",3,9)
        self.assertEqual(s.status,"AGUARDANDO")

    def test_earlier_phase_and_continuous_candidate_no_ng(self):
        s=armed()
        feed(s,"11000000",1,20)
        feed(s,"00111000",3.4,25)
        self.assertEqual(s.status,"AGUARDANDO")

    def test_correct_blink_and_transition_to_fm(self):
        s=armed()
        feed(s,"00111100",1,9)
        feed(s,"00000000",2,9)
        feed(s,"00111100",3,9)
        feed(s,"10000011",4,5)
        self.assertEqual(s.status,"OK")

    def test_short_unknown_edges_allowed_but_not_counted(self):
        s=armed()
        feed(s,"00111000",1,9)
        feed(s,"00111?00",2,1)
        feed(s,"00000000",2.11,8)
        feed(s,"00111?00",3,1)
        feed(s,"00111000",3.11,5)
        self.assertEqual(s.status,"NG")
