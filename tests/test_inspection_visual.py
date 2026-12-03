import unittest
from odin_display.checks import Sequence, ON, OFF
from odin_display.inspection_visual import build_view,COLORS
from test_checks import plan, LIGHT, DARK, MID


def sample(s,phase,a,b,start=0,token=1):
    for i in range(4):
        s.feed(token+i,start+i*.11,{"A":a,"B":b})
    return build_view(s,phase)


class InspectionVisualTests(unittest.TestCase):
    def test_no_sequence_or_no_reading(self):
        self.assertIsNone(build_view(None))
        v=build_view(Sequence(plan()))
        self.assertFalse(v.masks)
        self.assertIn("sem leitura",v.caption)

    def test_armament_transition_preserves_sampled_phase(self):
        s=Sequence(plan())
        v=sample(s,-1,DARK,DARK)
        self.assertIn("HI — ANALISANDO",v.headline)
        self.assertIn("Leitura: PLACA OFF",v.caption)
        self.assertTrue(all(m.color==COLORS["off"] for m in v.masks))

    def test_missing_and_extra_are_orange_without_ng(self):
        s=Sequence(plan())
        sample(s,-1,DARK,DARK)
        v=sample(s,0,DARK,LIGHT,.5,10)
        self.assertEqual([m.color for m in v.masks],[COLORS["pending"]]*2)
        self.assertIn("FALTA ACENDER",v.masks[0].label)
        self.assertIn("FALTA APAGAR",v.masks[1].label)
        self.assertEqual(s.status,"AGUARDANDO")

    def test_unknown_and_missing_frame(self):
        s=Sequence(plan())
        sample(s,-1,DARK,DARK)
        v=sample(s,0,MID,DARK,.5,10)
        self.assertIn("?",v.masks[0].label)
        self.assertEqual(v.masks[0].color,COLORS["pending"])
        s.missing()
        self.assertFalse(build_view(s).masks)

    def test_approval_and_phase_change(self):
        s=Sequence(plan())
        sample(s,-1,DARK,DARK)
        v=sample(s,0,LIGHT,DARK,.5,10)
        self.assertIn("CHECK HI APROVADO",v.headline)
        self.assertIn("CHECK BLUE — ANALISANDO",v.headline)
        self.assertIn("Leitura: CHECK HI",v.caption)
        self.assertEqual([m.color for m in v.masks],[COLORS["on"],COLORS["off"]])
        v=sample(s,1,DARK,LIGHT,1,20)
        self.assertIn("PLACA OK",v.headline)
        self.assertIn("congelado",v.caption)
        self.assertFalse(build_view(s).masks)

    def test_confirmed_ng_and_cancel(self):
        s=Sequence(plan())
        sample(s,-1,DARK,DARK)
        s.confirm_phase((OFF,OFF))
        v=sample(s,0,DARK,DARK,.5,10)
        self.assertIn("PLACA NG",v.headline)
        self.assertEqual(v.masks[0].color,COLORS["ng"])
        self.assertTrue(v.masks[0].failed)
        s=Sequence(plan())
        s.cancel()
        self.assertFalse(build_view(s,-1).masks)
