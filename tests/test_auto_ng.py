import unittest
from odin_display.checks import ON, OFF, Sequence, new_plan
from odin_display.inspection_visual import build_view,COLORS
from test_checks import LIGHT,DARK,MID


def plan():
    p=new_plan()
    p["masks"]=[{"id":str(i),"roi":[i*.12,0,.1,.2],"manual":{ON:[230,250],OFF:[5,20]}} for i in range(8)]
    for name,pattern in (("HI","11000000"),("BLUE","00111100"),("FM","10000011")):
        p["checks"].append({"name":name,"states":{str(i):ON if v=="1" else OFF for i,v in enumerate(pattern)},"reference":{},"stable_ms":300,"blinking":False})
    return p


def feed(s,pattern,start,n=4):
    for i in range(n):
        now=start+i*.11
        values={str(j):{"1":LIGHT,"0":DARK,"?":MID}[v] for j,v in enumerate(pattern)}
        s.feed(round(now*10000),now,values)


def armed(auto=True):
    s=Sequence(plan(),auto_ng=auto)
    feed(s,"00000000",0)
    feed(s,"11000000",.5)
    return s


class AutoNGTests(unittest.TestCase):
    def test_single_missing_segment_rejects_after_persistence(self):
        s=armed()
        feed(s,"00111000",1,7)
        self.assertEqual(s.results,["OK","PENDENTE","PENDENTE"])
        feed(s,"00111000",1.77,6)
        self.assertEqual(s.status,"NG")
        self.assertEqual(s.results,["OK","NG","PENDENTE"])
        self.assertEqual(s.failed,[("5",ON,OFF)])
        self.assertEqual(s.ng_source,"auto_visual")
        v=build_view(s,1)
        self.assertIn("CHECK BLUE REPROVADO",v.headline)
        self.assertEqual([m.id for m in v.masks if m.failed],["5"])
        self.assertEqual(v.masks[5].color,COLORS["ng"])
        self.assertIn("congelado",v.caption)
        feed(s,"00111100",3,5)
        self.assertEqual(s.status,"NG")

    def test_previous_and_future_modes_do_not_reject(self):
        s=armed()
        feed(s,"11000000",1,20)
        feed(s,"10000011",3.5,20)
        feed(s,"00000000",6,20)
        self.assertEqual(s.results,["OK","PENDENTE","PENDENTE"])
        feed(s,"00111100",8.5)
        self.assertEqual(s.results,["OK","OK","PENDENTE"])
        feed(s,"00111100",9,20)
        self.assertEqual(s.status,"AGUARDANDO")
        feed(s,"10000011",11.5)
        self.assertEqual(s.status,"OK")

    def test_short_transition_approves(self):
        s=armed()
        feed(s,"00111000",1,7)
        feed(s,"00111100",1.8)
        self.assertEqual(s.results,["OK","OK","PENDENTE"])

    def test_unknown_multiple_and_gap_do_not_reject(self):
        s=armed()
        feed(s,"00111?00",1,20)
        feed(s,"00110000",3.5,20)
        self.assertEqual(s.status,"AGUARDANDO")
        feed(s,"00111000",6,8)
        feed(s,"00111000",8,8)
        self.assertEqual(s.status,"AGUARDANDO")

    def test_extra_on_and_disable(self):
        s=armed()
        feed(s,"00111110",1,13)
        self.assertEqual(s.failed,[("6",OFF,ON)])
        s=armed(False)
        feed(s,"00111000",1,20)
        self.assertEqual(s.status,"AGUARDANDO")

    def test_ambiguous_and_weak_transition(self):
        from odin_display.auto_ng import assess_candidate
        ids=tuple("abcdef")
        targets=tuple(tuple(ON if v=="1" else OFF for v in p) for p in ("100000","011100","011010"))
        pattern=tuple(ON if v=="1" else OFF for v in "011000")
        self.assertEqual(assess_candidate(ids,targets,1,pattern,set(ids))["reason"],"ambiguous")
        pattern=tuple(ON if v=="1" else OFF for v in "001000")
        self.assertNotEqual(assess_candidate(ids,targets,1,pattern,set(ids))["reason"],"candidate")

    def test_off_does_not_reject(self):
        from test_checks import plan as tiny_plan
        s=Sequence(tiny_plan(),auto_ng=True)
        for i in range(20):
            s.feed(i,i*.11,{"A":DARK,"B":DARK})
        self.assertEqual(s.status,"AGUARDANDO")
