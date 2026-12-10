"""Pure visual board-cycle policy; no UI, capture, or electrical claims."""
from .neural_sequence import NeuralSequence

OFF_RELEASE_SECONDS = 1.0


class BoardCycle:
    def __init__(self, checks):
        self.sequence = NeuralSequence(checks)
        self._off = NeuralSequence(("OFF",), confirm_seconds=OFF_RELEASE_SECONDS)
        self._defect = NeuralSequence(("DEFEITO",))
        self.verdict = None

    @property
    def rejected(self):
        return self.verdict == "NG"

    def interrupt(self):
        self.sequence.reset_candidate()
        self._off.reset()
        self._defect.reset()

    def reset(self):
        """Invalidate evidence; a latched NG can only be released by OFF."""
        self.interrupt()
        if not self.rejected:
            self.sequence.reset()
            self.verdict = None

    def observe(self, token, received, label, expected, *, confirmed_segment_fault=False):
        """Segment faults already satisfy their own temporal/signature gate."""
        if self.rejected:
            if self._off.observe(token, received, label, "OFF"):
                self.verdict = None
                self.reset()
                return "RELEASE"
            return None
        if label == "DEFEITO":
            self.sequence.reset_candidate()
            if confirmed_segment_fault or self._defect.observe(token, received, label, "DEFEITO"):
                self.verdict = "NG"
                self.interrupt()
                return "NG"
            return None
        self._defect.reset()
        if not self.sequence.observe(token, received, label, expected):
            return None
        if len(self.sequence.confirmed) == len(self.sequence.checks):
            self.verdict = "OK"
            self.sequence.reset()
            return "OK"
        self.verdict = None
        return "ADVANCE"
