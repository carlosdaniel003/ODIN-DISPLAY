import unittest
from odin_display.checks import new_plan, validate
from odin_display.check_diagnostics import diagnose


def fixture():
    p = new_plan()
    p["masks"] = [
        {"id":"MASK_010","roi":[.1,.1,.1,.1],"manual":{}},
        {"id":"MASK_011","roi":[.3,.1,.1,.1],"manual":{"off":[0,10],"on":[240,255]}},
    ]
    p["checks"] = [
        {"name":"HI","stable_ms":300,"states":{"MASK_010":"on","MASK_011":"off"},"reference":{"MASK_010":[253,255]}},
        {"name":"BLUETOOTH","stable_ms":300,"states":{"MASK_010":"on","MASK_011":"on"},"reference":{"MASK_010":[253,255]}},
    ]
    return p


class CheckDiagnosticsTests(unittest.TestCase):
    def test_missing_off_is_global_and_matches_start(self):
        p = fixture()
        r = diagnose(p,{})
        self.assertEqual([i.message for i in r.blocking],validate(p))
        self.assertEqual(len(r.blocking),1)
        for i in (0,1):
            issues = r.for_mask(i,"MASK_010")
            self.assertEqual(len(issues),1)
            self.assertIn("Falta APAGADO",issues[0].message)
            self.assertIn("Capturar placa OFF",issues[0].action)
            self.assertFalse(r.for_mask(i,"MASK_011"))

    def test_capture_off_clears_block(self):
        p = fixture()
        p["board_off"] = {"MASK_010":[0,15]}
        r = diagnose(p,{})
        self.assertFalse(r.blocking)
        self.assertFalse(validate(p))

    def test_missing_expected_state_is_local(self):
        p = fixture()
        p["board_off"] = {"MASK_010":[0,15]}
        del p["checks"][1]["states"]["MASK_011"]
        r = diagnose(p,{})
        self.assertFalse(r.for_mask(0,"MASK_011"))
        self.assertEqual(len(r.for_mask(1,"MASK_011")),1)

    def test_hybrid_warning_not_invented_block(self):
        p = fixture()
        p["board_off"] = {"MASK_010":[0,15]}
        r = diagnose(p,{"MASK_011":{"templates":{-1:{"safe":True},0:{"safe":True},1:{"safe":False}}}})
        self.assertFalse(r.blocking)
        self.assertFalse(r.warnings_for_check(0))
        self.assertEqual(r.warnings_for_check(1)[0].masks,("MASK_011",))

    def test_duplicate_pattern_maps_both_checks(self):
        p = fixture()
        p["board_off"] = {"MASK_010":[0,15]}
        p["checks"][1]["states"] = dict(p["checks"][0]["states"])
        r = diagnose(p,{})
        self.assertEqual(len(r.blocking),1)
        self.assertEqual(r.blocking[0].checks,(0,1))
