import unittest

from odin_display.check_progress import check_steps
from odin_display.checks import Sequence
from test_checks import plan, LIGHT, DARK


def feed(sequence, start, token, a, b):
    for i in range(4):
        sequence.feed(token+i,start+i*.11,{"A":a,"B":b})


def texts(sequence):
    return tuple(step.text for step in check_steps(sequence))


class CheckProgressTests(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(check_steps(None), ())

    def test_off_then_advance_and_finish(self):
        s = Sequence(plan())
        self.assertEqual(texts(s), ("CHECK HI - PENDENTE", "CHECK BLUE - PENDENTE"))
        feed(s,0,1,DARK,DARK)
        self.assertEqual(texts(s), ("CHECK HI - ANALISANDO", "CHECK BLUE - PENDENTE"))
        feed(s,.5,10,LIGHT,DARK)
        self.assertEqual(texts(s), ("CHECK HI - OK", "CHECK BLUE - ANALISANDO"))
        feed(s,1,20,DARK,LIGHT)
        self.assertEqual(texts(s), ("CHECK HI - OK", "CHECK BLUE - OK"))

    def test_reject_preserves_unexecuted_steps(self):
        s = Sequence(plan())
        feed(s,0,1,DARK,DARK)
        s.confirm_phase(("on","on"))
        feed(s,.5,10,LIGHT,LIGHT)
        self.assertEqual(texts(s), ("CHECK HI - NG", "CHECK BLUE - NÃO EXECUTADO"))

    def test_cancel_preserves_approval(self):
        s = Sequence(plan())
        feed(s,0,1,DARK,DARK)
        feed(s,.5,10,LIGHT,DARK)
        s.cancel()
        self.assertEqual(texts(s), ("CHECK HI - OK", "CHECK BLUE - NÃO EXECUTADO"))
        self.assertEqual(s.status, "CANCELADO")

    def test_missing_frames_do_not_advance(self):
        s = Sequence(plan())
        feed(s,0,1,DARK,DARK)
        s.missing()
        self.assertEqual(texts(s), ("CHECK HI - ANALISANDO", "CHECK BLUE - PENDENTE"))
