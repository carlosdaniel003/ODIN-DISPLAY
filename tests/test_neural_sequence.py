import unittest

from odin_display.neural_sequence import NeuralSequence


class NeuralSequenceTests(unittest.TestCase):
    def test_stable_distinct_frames_and_order(self):
        seq=NeuralSequence(("HI","BT"))
        self.assertFalse(seq.observe(1,10,"HI","HI"))
        self.assertFalse(seq.observe(1,10.1,"HI","HI"))
        self.assertFalse(seq.observe(2,10.1,"HI","HI"))
        self.assertTrue(seq.observe(3,10.2,"HI","HI"))
        self.assertEqual(seq.current,"BT")
        self.assertEqual(seq.confirmed,("HI",))
        self.assertFalse(seq.observe(4,10.3,"BLUETOOTH","BLUETOOTH"))
        self.assertFalse(seq.observe(5,10.4,"OFF","BLUETOOTH"))
        self.assertEqual(seq.current,"BT")
        for token, stamp in ((6,10.5),(7,10.6)):
            self.assertFalse(seq.observe(token,stamp,"BLUETOOTH","BLUETOOTH"))
        self.assertTrue(seq.observe(8,10.7,"BLUETOOTH","BLUETOOTH"))
        self.assertEqual(seq.confirmed,("HI","BT"))
        self.assertFalse(seq.observe(9,10.8,"OFF","BLUETOOTH"))
        self.assertEqual(seq.current,"BT")
        seq.reset()
        self.assertEqual(seq.confirmed,())
        self.assertEqual(seq.current,"HI")

    def test_gap_uncertainty_and_defect_do_not_confirm(self):
        seq=NeuralSequence(("HI","BT"))
        seq.observe(1,0,"HI","HI")
        seq.observe(2,.1,"HI","HI")
        self.assertFalse(seq.observe(3,1,"HI","HI"))
        for token,label in ((4,"INCERTO"),(5,"DEFEITO"),(6,"OUTRO_OK"),(7,"OFF")):
            self.assertFalse(seq.observe(token,1+token/10,label,"HI"))
        self.assertEqual(seq.confirmed,())
