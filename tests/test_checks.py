import unittest

from odin_display.checks import ON, OFF, UNKNOWN, Sequence, bounds, classify, new_plan, validate


def plan():
    p = new_plan()
    p["masks"] = [
        {"id":"A","roi":[0,0,.4,.4],"manual":{ON:[230,250],OFF:[5,20]}},
        {"id":"B","roi":[.5,0,.4,.4],"manual":{ON:[230,250],OFF:[5,20]}}
    ]
    p["checks"] = [
        {"name":"HI","states":{"A":ON,"B":OFF},"reference":{},"stable_ms":300},
        {"name":"BLUE","states":{"A":OFF,"B":ON},"reference":{},"stable_ms":300}
    ]
    return p


LIGHT = [235,250]
DARK = [5,15]
MID = [30,220]


class SequenceTests(unittest.TestCase):
    def feed(self, seq, start, a, b, first=1):
        for i in range(4):
            seq.feed(first+i,start+i*.11,{"A":a,"B":b})

    def armed(self):
        s=Sequence(plan())
        self.feed(s,0,DARK,DARK)
        self.assertEqual(s.status,"AGUARDANDO")
        return s

    def test_requires_off_then_all_checks(self):
        s=Sequence(plan())
        self.feed(s,0,LIGHT,DARK)
        self.assertEqual(s.status,"ARMAR_OFF")
        self.feed(s,.5,DARK,DARK,10)
        self.feed(s,1,LIGHT,DARK,20)
        self.assertEqual(s.results,["OK","PENDENTE"])
        self.feed(s,1.5,DARK,LIGHT,30)
        self.assertEqual(s.status,"OK")

    def test_fixture_start_accepts_hi_only_after_normal_stability(self):
        s=Sequence(plan(),start_present=True)
        self.assertEqual(s.status,"AGUARDANDO")
        self.assertEqual(s.start_mode,"fixture_present")
        s.feed(1,0,{"A":LIGHT,"B":DARK})
        s.feed(2,.11,{"A":LIGHT,"B":DARK})
        self.assertEqual(s.results,["PENDENTE","PENDENTE"])
        s.feed(3,.22,{"A":LIGHT,"B":DARK})
        self.assertEqual(s.results,["PENDENTE","PENDENTE"])
        s.feed(4,.33,{"A":LIGHT,"B":DARK})
        self.assertEqual(s.results,["OK","PENDENTE"])

    def test_fixture_start_dark_or_other_phase_never_skips_hi(self):
        s=Sequence(plan(),start_present=True,auto_ng=True)
        self.feed(s,0,DARK,DARK)
        self.feed(s,.5,DARK,LIGHT,10)
        self.assertEqual(s.results,["PENDENTE","PENDENTE"])
        self.assertEqual(s.status,"AGUARDANDO")
        self.feed(s,1,MID,DARK,20)
        self.assertEqual(s.results,["PENDENTE","PENDENTE"])

    def test_fixture_start_missing_resets_check_stability(self):
        s=Sequence(plan(),start_present=True)
        s.feed(1,0,{"A":LIGHT,"B":DARK})
        s.feed(2,.11,{"A":LIGHT,"B":DARK})
        s.missing()
        s.feed(3,.5,{"A":LIGHT,"B":DARK})
        s.feed(4,.61,{"A":LIGHT,"B":DARK})
        self.assertEqual(s.results,["PENDENTE","PENDENTE"])
        s.feed(5,.72,{"A":LIGHT,"B":DARK})
        s.feed(6,.83,{"A":LIGHT,"B":DARK})
        self.assertEqual(s.results,["OK","PENDENTE"])

    def test_previous_phase_and_transition_not_ng(self):
        s=self.armed()
        self.feed(s,.5,LIGHT,DARK,10)
        self.feed(s,1,LIGHT,DARK,20)
        self.feed(s,1.5,DARK,DARK,30)
        self.assertEqual(s.status,"AGUARDANDO")
        self.assertEqual(s.results,["OK","PENDENTE"])

    def test_missing_on_ng_after_confirm(self):
        s=self.armed()
        s.confirm_phase((OFF,OFF))
        self.feed(s,.5,DARK,DARK,10)
        self.assertEqual(s.status,"NG")
        self.assertEqual(s.failed,[("A",ON,OFF)])

    def test_extra_on_ng(self):
        s=self.armed()
        s.confirm_phase((ON,ON))
        self.feed(s,.5,LIGHT,LIGHT,10)
        self.assertEqual(s.failed,[("B",OFF,ON)])
        self.assertEqual(s.status,"NG")

    def test_unknown_never_approves(self):
        s=self.armed()
        s.confirm_phase((ON,OFF))
        self.feed(s,.5,MID,DARK,10)
        self.assertEqual(s.status,"AGUARDANDO")

    def test_repeated_token_not_stable(self):
        s=self.armed()
        for i in range(10):
            s.feed(20,.5+i*.1,{"A":LIGHT,"B":DARK})
        self.assertEqual(s.results,["PENDENTE","PENDENTE"])

    def test_stale_gap_resets_confirmation(self):
        s=self.armed()
        s.confirm_phase((OFF,OFF))
        s.feed(20,.5,{"A":DARK,"B":DARK})
        self.feed(s,2,DARK,DARK,30)
        self.assertEqual(s.status,"AGUARDANDO")
        self.assertFalse(s.confirmed)

    def test_phase_change_revokes_ng_confirmation(self):
        s=self.armed()
        s.confirm_phase((ON,ON))
        self.feed(s,.5,DARK,DARK,10)
        self.assertEqual(s.status,"AGUARDANDO")
        self.assertFalse(s.confirmed)

    def test_uncertain_cannot_be_confirmed(self):
        s=self.armed()
        s.confirm_phase((UNKNOWN,OFF))
        self.assertFalse(s.confirmed)

    def test_invalid_plan_incomplete_or_duplicate(self):
        p=plan()
        p["checks"][0]["states"].pop("B")
        self.assertTrue(validate(p))
        p=plan()
        p["checks"][1]["states"]=p["checks"][0]["states"].copy()
        self.assertTrue(validate(p))

    def test_contaminated_reference_blocks(self):
        p=plan()
        p["checks"][1]["reference"]["A"]=[230,250]
        self.assertIsNone(bounds(p,p["masks"][0]))
        self.assertTrue(validate(p))

    def test_uncertain_band(self):
        self.assertEqual(classify(MID,(80,170)),UNKNOWN)
        self.assertEqual(classify(LIGHT,(80,170)),ON)
        self.assertEqual(classify(DARK,(80,170)),OFF)

    def test_cancel_is_not_ok(self):
        s=self.armed()
        s.cancel()
        self.feed(s,.5,LIGHT,DARK,10)
        self.assertEqual(s.status,"CANCELADO")


if __name__ == "__main__":
    unittest.main()
