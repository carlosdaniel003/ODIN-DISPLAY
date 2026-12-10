import unittest

from odin_display.board_cycle import BoardCycle


class BoardCycleTests(unittest.TestCase):
    def test_all_checks_ok_and_wait_for_off_before_hi(self):
        cycle=BoardCycle(("HI","BT","USB","FM","AUX"))
        token=0
        for i,check in enumerate(cycle.sequence.checks):
            self.assertEqual(cycle.sequence.current,check)
            for j in range(3):
                token+=1
                event=cycle.observe(token,token*.11,check,check)
                self.assertEqual(event,None if j<2 else ("OK" if i==4 else "ADVANCE"))
        self.assertEqual(cycle.verdict,"OK")
        self.assertEqual(cycle.sequence.current,"AUX")
        self.assertEqual(cycle.sequence.confirmed,cycle.sequence.checks)
        self.assertTrue(cycle.waiting_off)
        cycle.reset()
        self.assertEqual(cycle.verdict,"OK")
        for token,label in ((16,"DEFEITO"),(17,"OFF"),(18,"OFF"),(19,"AUX")):
            self.assertIsNone(cycle.observe(token,token*.11,label,"AUX"))
        for j in range(6):
            event=cycle.observe(20+j,3+j*.2,"OFF","AUX")
            self.assertEqual(event,"RELEASE" if j==5 else None)
        self.assertFalse(cycle.waiting_off)
        self.assertEqual(cycle.sequence.current,"HI")
        self.assertEqual(cycle.sequence.confirmed,())

    def test_defect_in_any_check_latches_until_off(self):
        for index in range(5):
            with self.subTest(index=index):
                cycle=BoardCycle(("HI","BT","USB","FM","AUX"))
                for i in range(index):
                    check=cycle.sequence.current
                    for j in range(3):
                        cycle.observe(3*i+j,3*i*.11+j*.11,check,check)
                check=cycle.sequence.current
                prior=cycle.sequence.confirmed
                for j in range(3):
                    self.assertEqual(cycle.observe(100+j,10+j*.11,"DEFEITO",check),
                                     "NG" if j==2 else None)
                cycle.reset()
                self.assertTrue(cycle.rejected)
                self.assertEqual(cycle.sequence.current,check)
                self.assertEqual(cycle.sequence.confirmed,prior)
                for token,stamp,label in ((103,10.3,"OFF"),(104,10.4,"OFF"),
                                          (105,10.5,"INCERTO"),(106,10.6,check)):
                    self.assertIsNone(cycle.observe(token,stamp,label,check))
                    self.assertTrue(cycle.rejected)
                for j in range(6):
                    result=cycle.observe(107+j,11+j*.2,"OFF",check)
                    self.assertEqual(result,"RELEASE" if j==5 else None)
                self.assertFalse(cycle.rejected)
                self.assertEqual(cycle.sequence.current,"HI")
                self.assertEqual(cycle.sequence.confirmed,())

    def test_frame_gap_and_interrupt_restart_off_evidence(self):
        cycle=BoardCycle(("HI","BT"))
        for j in range(3):
            cycle.observe(j-1,j*.1-.2,"DEFEITO","HI")
        cycle.observe(2,.1,"OFF","HI")
        cycle.observe(3,.5,"OFF","HI")
        cycle.interrupt()
        cycle.observe(4,1.2,"OFF","HI")
        self.assertIsNone(cycle.observe(4,2.2,"OFF","HI")) # duplicate token
        cycle.observe(5,2.3,"OFF","HI") # gap resets
        for j in range(1,6):
            event=cycle.observe(5+j,2.3+j*.2,"OFF","HI")
            self.assertEqual(event,"RELEASE" if j==5 else None)

    def test_transition_single_defect_then_expected_approves(self):
        cycle=BoardCycle(("HI","BT","USB","FM","AUX"))
        for token in range(1,4):
            cycle.observe(token,token*.1,"HI","HI")
        self.assertIsNone(cycle.observe(4,.4,"DEFEITO","BLUETOOTH"))
        self.assertFalse(cycle.rejected)
        for token in range(5,8):
            event=cycle.observe(token,token*.1,"BLUETOOTH","BLUETOOTH")
            self.assertEqual(event,"ADVANCE" if token==7 else None)
        self.assertEqual(cycle.sequence.current,"USB")

    def test_primary_defect_requires_distinct_consecutive_frames_and_time(self):
        cycle=BoardCycle(("HI","BT"))
        for token,stamp in ((1,0),(1,.3),(2,.05),(3,.1)):
            self.assertIsNone(cycle.observe(token,stamp,"DEFEITO","HI"))
        self.assertFalse(cycle.rejected)
        self.assertEqual(cycle.observe(4,.2,"DEFEITO","HI"),"NG")

    def test_primary_defect_interruption_and_gap_reset(self):
        for label in ("OFF","INCERTO","OUTRO_OK","HI"):
            with self.subTest(label=label):
                cycle=BoardCycle(("HI","BT"))
                cycle.observe(1,0,"DEFEITO","HI")
                cycle.observe(2,.1,"DEFEITO","HI")
                cycle.observe(3,.2,label,"HI")
                self.assertIsNone(cycle.observe(4,.3,"DEFEITO","HI"))
                self.assertIsNone(cycle.observe(5,.4,"DEFEITO","HI"))
                self.assertEqual(cycle.observe(6,.5,"DEFEITO","HI"),"NG")
        cycle=BoardCycle(("HI","BT"))
        cycle.observe(1,0,"DEFEITO","HI")
        cycle.observe(2,.1,"DEFEITO","HI")
        self.assertIsNone(cycle.observe(3,.7,"DEFEITO","HI"))
        cycle.interrupt()
        self.assertIsNone(cycle.observe(4,.8,"DEFEITO","HI"))
        self.assertIsNone(cycle.observe(5,.9,"DEFEITO","HI"))
        self.assertEqual(cycle.observe(6,1.0,"DEFEITO","HI"),"NG")

    def test_already_confirmed_segment_fault_does_not_wait_again(self):
        cycle=BoardCycle(("HI","BT"))
        self.assertEqual(cycle.observe(3,.2,"DEFEITO","HI",
                                      confirmed_segment_fault=True),"NG")
