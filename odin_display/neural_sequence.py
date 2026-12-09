"""Pure supervised visual sequence; never a board verdict or power detector."""
CONFIRM_FRAMES = 3
CONFIRM_SECONDS = .2
MAX_GAP = .5


class NeuralSequence:
    def __init__(self, checks, *, confirm_seconds=CONFIRM_SECONDS):
        self.checks = tuple(checks)
        if not self.checks or len(set(self.checks)) != len(self.checks):
            raise ValueError("Sequência de CHECKS inválida.")
        self.confirm_seconds = confirm_seconds
        self.reset()

    @property
    def current(self):
        return self.checks[min(self.index, len(self.checks)-1)]

    @property
    def confirmed(self):
        return self.checks[:self.index]

    def reset_candidate(self):
        self.count = 0
        self.first = self.last = self.token = None

    def reset(self):
        self.index = 0
        self.reset_candidate()

    def observe(self, token, received, label, expected):
        """Return True only on new confirmation; distinct, consecutive observations."""
        if self.index == len(self.checks):
            return False
        if label != expected:
            self.reset_candidate()
            return False
        if self.token is not None and token <= self.token:
            return False
        if self.last is None or received < self.last or received-self.last > MAX_GAP:
            self.reset_candidate()
        if self.count == 0:
            self.first = received
        self.count += 1
        self.last, self.token = received, token
        if self.count >= CONFIRM_FRAMES and received-self.first >= self.confirm_seconds-1e-9:
            self.index += 1
            self.reset_candidate()
            return True
        return False
