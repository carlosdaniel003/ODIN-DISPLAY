import unittest
from odin_display.checks import ON, OFF, UNKNOWN, Sequence, new_plan, validate
from odin_display.hybrid import compile_models, assess, quantiles


def fixture(ambiguous=False):
    plan = new_plan()
    ids = ["A","B","C","D"]
    plan["masks"] = [{"id":mid,"roi":[i*.25,0,.2,.2],"manual":{}} for i,mid in enumerate(ids)]
    dark = (0,)*100
    light = (255,)*100
    partial = (0,)*80+(255,)*20
    risky = (0,)*12+(255,)*88
    refs = {-1:{mid:dark for mid in ids},
            0:{"A":light,"B":light,"C":dark,"D":partial},
            1:{"A":dark,"B":dark,"C":light,"D":risky if ambiguous else partial}}
    plan["board_off"] = {mid:quantiles(p) for mid,p in refs[-1].items()}
    for i in range(2):
        plan["checks"].append({"name":str(i),"stable_ms":300,
            "states":{mid:ON if refs[i][mid]==light else OFF for mid in ids},
            "reference":{mid:quantiles(p) for mid,p in refs[i].items()}})
    return plan,refs


class HybridTests(unittest.TestCase):
    def test_off_only_model_and_real_extra_on(self):
        p,refs=fixture()
        models=compile_models(p,refs)
        self.assertEqual(set(models),{"D"})
        self.assertEqual(validate(p,models),[])
        self.assertEqual(assess(models["D"],refs[0]["D"],0)[0],OFF)
        self.assertEqual(assess(models["D"],(255,)*100,0)[0],ON)

    def test_ambiguous_reference_never_off(self):
        p,refs=fixture(True)
        model=compile_models(p,refs)["D"]
        self.assertFalse(model["templates"][1]["safe"])
        self.assertEqual(assess(model,refs[1]["D"],1)[0],UNKNOWN)

    def test_missing_photo_does_not_unlock(self):
        p,refs=fixture()
        del refs[-1]
        models=compile_models(p,refs)
        self.assertTrue(validate(p,models))

    def test_existing_conflicting_pair_not_bypassed(self):
        p,refs=fixture()
        p["masks"][-1]["manual"][ON]=[255,255]
        self.assertNotIn("D",compile_models(p,refs))
        self.assertTrue(validate(p))

    def test_strict_sequence_with_spatial_evidence(self):
        p,refs=fixture()
        s=Sequence(p,compile_models(p,refs))
        for phase,start in [(-1,0),(0,.5),(1,1.)]:
            for i in range(4):
                s.feed((phase,i),start+i*.11,{mid:quantiles(v) for mid,v in refs[phase].items()},refs[phase])
        self.assertEqual(s.status,"OK")

    def test_no_spatial_evidence_no_approval(self):
        p,refs=fixture()
        s=Sequence(p,compile_models(p,refs))
        for i in range(4):
            s.feed(i,i*.11,{mid:quantiles(v) for mid,v in refs[-1].items()})
        self.assertEqual(s.status,"ARMAR_OFF")
