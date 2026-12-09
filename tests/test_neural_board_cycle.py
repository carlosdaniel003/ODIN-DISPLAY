import unittest

from odin_display.board_cycle import BoardCycle


class BoardCycleTests(unittest.TestCase):
    def test_all_checks_ok_and_return_to_hi(self):
        cycle=BoardCycle(("HI","BT","USB","FM","AUX"))
        token=0
        for i,check in enumerate(cycle.sequence.checks):
            self.assertEqual(cycle.sequence.current,check)
            for j in range(3):
                token+=1
                event=cycle.observe(token,token*.11,check,check)
                self.assertEqual(event,None if j<2 else ("OK" if i==4 else "ADVANCE"))
        self.assertEqual(cycle.verdict,"OK")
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
                self.assertEqual(cycle.observe(100,10,"DEFEITO",check),"NG")
                cycle.reset()
                self.assertTrue(cycle.rejected)
                self.assertEqual(cycle.sequence.current,check)
                self.assertEqual(cycle.sequence.confirmed,prior)
                for token,stamp,label in ((101,10.1,"OFF"),(102,10.2,"OFF"),
                                          (103,10.3,"INCERTO"),(104,10.4,check)):
                    self.assertIsNone(cycle.observe(token,stamp,label,check))
                    self.assertTrue(cycle.rejected)
                for j in range(6):
                    result=cycle.observe(105+j,11+j*.2,"OFF",check)
                    self.assertEqual(result,"RELEASE" if j==5 else None)
                self.assertFalse(cycle.rejected)
                self.assertEqual(cycle.sequence.current,"HI")
                self.assertEqual(cycle.sequence.confirmed,())

    def test_frame_gap_and_interrupt_restart_off_evidence(self):
        cycle=BoardCycle(("HI","BT"))
        cycle.observe(1,0,"DEFEITO","HI")
        cycle.observe(2,.1,"OFF","HI")
        cycle.observe(3,.5,"OFF","HI")
        cycle.interrupt()
        cycle.observe(4,1.2,"OFF","HI")
        self.assertIsNone(cycle.observe(4,2.2,"OFF","HI")) # duplicate token
        cycle.observe(5,2.3,"OFF","HI") # gap resets
        for j in range(1,6):
            event=cycle.observe(5+j,2.3+j*.2,"OFF","HI")
            self.assertEqual(event,"RELEASE" if j==5 else None)
