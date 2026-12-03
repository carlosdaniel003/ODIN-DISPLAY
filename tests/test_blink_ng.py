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


    def test_uncertain_other_masks_do_not_erase_known_defect(self):
        # Six illuminated expected segments, four reliable and one uncertain
        # unrelated to the missing segment. Unknown changes across frames.
        p=plan()
        p["checks"][1]["states"]["6"]=ON
        p["checks"][1]["states"]["7"]=ON
        p["checks"][1].pop("blinking")
        s=Sequence(p,auto_ng=True)
        feed(s,"00000000",0)
        feed(s,"11000000",.5)
        for start in (1,3):
            for i in range(9):
                feed(s,"0011101?" if i%2 else "00111011",start+i*.11,1)
            if start==1:
                self.assertEqual(s.auto_diagnostic["pulses"],1)
                feed(s,"0000000?",2,9)
        self.assertEqual(s.status,"NG")
        self.assertEqual(s.failed,[("5",ON,OFF)])

    def test_near_dark_ng_only_and_no_ok_relaxation(self):
        from test_checks import LIGHT,DARK
        p=plan()
        p["checks"][1].pop("blinking")
        s=Sequence(p,auto_ng=True)
        feed(s,"00000000",0)
        feed(s,"11000000",.5)
        lo,hi=s.limits["5"]
        sample=[15,lo+2]
        for start in (1,3):
            for i in range(9):
                now=start+i*.11
                readings={str(j):LIGHT if v=="1" else DARK for j,v in enumerate("00111000")}
                readings["5"]=sample
                s.feed(round(now*10000),now,readings)
            if start==1:
                feed(s,"00000000",2,9)
        self.assertEqual(s.status,"NG")
        self.assertEqual(s.failed,[("5",ON,OFF)])
        self.assertEqual(s.observed["5"],"unknown")
        self.assertIn("5",s.auto_diagnostic["near_dark_ids"])
        self.assertEqual(build_view(s,1).masks[5].observed,OFF)
        self.assertTrue(s.blink_trace)

    def test_mid_brightness_does_not_invent_ng(self):
        s=armed()
        feed(s,"00111?00",1,9)
        feed(s,"00000000",2,9)
        feed(s,"00111?00",3,9)
        self.assertEqual(s.status,"AGUARDANDO")

    def test_other_known_on_during_dark_interval_resets(self):
        s=armed()
        feed(s,"00111000",1,9)
        feed(s,"11000000",2,9)
        feed(s,"00111000",3,9)
        self.assertEqual(s.status,"AGUARDANDO")


    def test_recorded_30_mask_counts_and_two_short_evidence_windows(self):
        # Reproduction of the counts in the 2026-12-03 recording, not raw
        # camera replay: 18 expected ON, missing 025 and five uncertain ON.
        from odin_display.checks import new_plan
        from test_checks import LIGHT,DARK,MID
        p=new_plan()
        ids=[f"MASK_{i:03d}" for i in range(1,31)]
        on={1,2,3,5,8,9,10,11,16,17,18,21,22,23,24,25,26,27}
        # Expected ON IDs are transcribed from the video's OFF diagnostic.
        # Other phase patterns and samples below are synthetic fixtures.
        for i,mid in enumerate(ids):
            p["masks"].append({"id":mid,"roi":[(i%10)*.1,(i//10)*.3,.08,.2],
                               "manual":{ON:[230,250],OFF:[5,20]}})
        for name,lit in (("HI",{2,3,12,13,14,15,20}),("BLUETOOTH",on),
                         ("USB",{6,7,12,14,15,19,20}),("FM",{6,7,12,13,14,28,29}),
                         ("AUX",{6,7,12,13,19,28,30})):
            p["checks"].append({"name":name,"states":{mid:ON if i in lit else OFF
                for i,mid in enumerate(ids,1)},"reference":{},"stable_ms":300})
        s=Sequence(p,auto_ng=True)
        def frame(t,lit,unknown=(),missing=()):
            readings={mid:MID if i in unknown else LIGHT if i in lit and i not in missing else DARK
                      for i,mid in enumerate(ids,1)}
            s.feed(round(t*10000),t,readings)
        for i in range(4):
            frame(i*.11,set())
        for i in range(4):
            frame(.5+i*.11,{2,3,12,13,14,15,20})
        unknown=(8,11,17,18,26)
        for i in range(3):
            frame(1+i*.11,on,unknown,(25,))
        self.assertEqual(s.auto_diagnostic["lit_conforming"],12)
        self.assertEqual(s.auto_diagnostic["lit_required"],12)
        self.assertEqual(s.auto_diagnostic["pulses"],1)
        self.assertEqual(s.status,"AGUARDANDO")
        for i in range(6):
            frame(1.33+i*.11,on,unknown,(25,))
        for i in range(6):
            frame(2+i*.11,set())
        for i in range(3):
            frame(2.66+i*.11,on,unknown,(25,))
        self.assertEqual(s.status,"NG")
        self.assertEqual(s.failed,[("MASK_025",ON,OFF)])
        self.assertEqual(s.results,["OK","NG","PENDENTE","PENDENTE","PENDENTE"])

    def test_two_frames_do_not_confirm_pulse(self):
        s=armed()
        feed(s,"00111000",1,2)
        self.assertEqual(s.auto_diagnostic["pulses"],0)

    def test_blink_ng_duration_does_not_relax_ok_duration(self):
        s=armed()
        feed(s,"00111100",1,3)
        self.assertEqual(s.status,"AGUARDANDO")
        feed(s,"00111100",1.33,1)
        self.assertEqual(s.results,["OK","OK","PENDENTE"])


    def test_weak_sample_does_not_count_or_erase_same_defect(self):
        from odin_display.blink_policy import BlinkEvidence
        b=BlinkEvidence()
        key=("MASK_025",ON,OFF)
        witnesses=("A","B","C")
        self.assertFalse(b.observe(key,1.0,"candidate",.2,witnesses))
        self.assertFalse(b.observe(key,1.1,"weak_transition",.2,witnesses))
        self.assertEqual(b.run_count,1)
        self.assertEqual(b.run_ms(1.1),0)
        self.assertFalse(b.observe(key,1.2,"candidate",.2,witnesses))
        self.assertEqual(b.pulses,0)
        self.assertFalse(b.observe(key,1.3,"candidate",.2,witnesses))
        self.assertEqual(b.pulses,1)
        for i in range(5):
            b.observe(None,1.5+i*.1,"off",.2)
        self.assertFalse(b.observe(key,2.0,"candidate",.2,witnesses))
        self.assertFalse(b.observe(key,2.1,"weak_transition",.2,witnesses))
        self.assertFalse(b.observe(key,2.2,"candidate",.2,witnesses))
        self.assertTrue(b.observe(key,2.3,"candidate",.2,witnesses))

    def test_weak_sample_with_different_defect_resets(self):
        from odin_display.blink_policy import BlinkEvidence
        b=BlinkEvidence()
        witnesses=("A","B","C")
        b.observe(("MASK_025",ON,OFF),1,"candidate",.2,witnesses)
        b.observe(("MASK_026",ON,OFF),1.1,"weak_transition",.2,witnesses)
        self.assertEqual(b.run_count,0)
        self.assertEqual(b.pulses,0)


    def test_recorded_short_off_interval_at_110ms_sampling(self):
        # 600 ms ON / 400 ms OFF observed in the second video. Sweep
        # sampling offsets; actual camera classifications are synthetic.
        for offset in (0,.02,.04,.06,.08,.10):
            with self.subTest(offset=offset):
                s=armed()
                for i in range(18):
                    t=1+offset+i*.11
                    phase=(t-1)%1.
                    feed(s,"00111000" if phase<.6 else "00000000",t,1)
                self.assertEqual(s.status,"NG")
                self.assertEqual(s.failed,[("5",ON,OFF)])
                self.assertGreaterEqual(s.auto_diagnostic["dark_frames"],3)
                self.assertGreaterEqual(s.auto_diagnostic["dark_ms"],180)

    def test_two_dark_frames_cannot_bridge_defect(self):
        s=armed()
        feed(s,"00111000",1,5)
        feed(s,"00000000",1.55,2)
        feed(s,"00111000",1.77,5)
        self.assertEqual(s.status,"AGUARDANDO")
        self.assertEqual(s.auto_diagnostic["last_reset"],"dark_window_insufficient")
        self.assertEqual(s.auto_diagnostic["dark_frames"],2)

    def test_short_off_and_correct_second_pulse_not_ng(self):
        s=armed()
        feed(s,"00111000",1,6)
        feed(s,"00000000",1.66,3)
        feed(s,"00111100",1.99,4)
        self.assertEqual(s.results,["OK","OK","PENDENTE"])
