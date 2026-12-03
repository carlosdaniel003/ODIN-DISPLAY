"""Independent fixture lifecycle. No camera, UI, or CHECK verdict authority."""
from dataclasses import dataclass

EMPTY, PRESENT, UNKNOWN = "empty", "present", "unknown"
WAIT_EMPTY, READY, ACTIVE, LOCKED = "wait_empty", "ready", "active", "locked"


@dataclass
class Stable:
    value: str = UNKNOWN
    since: float = 0.
    count: int = 0

    def reset(self):
        self.value, self.since, self.count = UNKNOWN, 0., 0

    def feed(self,value,now,seconds,frames):
        if value == UNKNOWN:
            self.reset()
            return UNKNOWN
        if value != self.value:
            self.value,self.since,self.count = value,now,1
        else:
            self.count += 1
        return value if self.count >= frames and now-self.since+1e-9 >= seconds else UNKNOWN


class FixtureCycle:
    """Require an observed empty support before each new board, even on boot."""
    def __init__(self):
        self.state = WAIT_EMPTY
        self.presence_filter = Stable()
        self.last_token = self.last_time = None
        self.presence = UNKNOWN
        self.activity_seen = False
        self.raw_presence = UNKNOWN
        self.uncertain_since = None

    def lock(self):
        self.state = LOCKED
        self.activity_seen = False
        self.uncertain_since = None

    def interrupt(self):
        """Loss of evidence never releases a locked board."""
        if self.state == ACTIVE:
            self.lock()
        elif self.state == READY:
            self.state = WAIT_EMPTY
        self.presence_filter.reset()
        self.presence = UNKNOWN
        self.raw_presence = UNKNOWN
        self.last_time = None
        self.uncertain_since = None

    def observe(self,token,now,presence):
        if token == self.last_token:
            return None
        lost = self.last_time is not None and (now <= self.last_time or now-self.last_time > .65)
        if lost:
            active = self.state == ACTIVE
            self.interrupt()
            if active:
                # Do not accept a new board on the same frame as a gap.
                self.last_token,self.last_time = token,now
                return "interrupted"
        self.last_token,self.last_time = token,now
        self.raw_presence = presence
        self.presence = self.presence_filter.feed(presence,now,.30,3)
        if self.presence == EMPTY:
            if self.state != READY:
                self.state = READY
                self.activity_seen = False
                return "removed"
        elif self.presence == PRESENT and self.state == READY:
            self.state = ACTIVE
            self.activity_seen = False
            return "start"
        if self.state == ACTIVE:
            # A short occlusion pauses the engine. Sustained ambiguity could
            # hide a board swap, so require actual empty support to rearm.
            if presence != PRESENT:
                self.uncertain_since = now if self.uncertain_since is None else self.uncertain_since
                if now-self.uncertain_since >= .65:
                    self.lock()
                    return "presence_lost"
            else:
                self.uncertain_since = None
        return None

    def can_sample(self):
        return (self.state == ACTIVE and self.raw_presence == PRESENT
                and self.presence == PRESENT)

    def note_activity(self,positive):
        """Latch positive optical evidence; darkness never means loss of power."""
        if self.can_sample() and positive:
            self.activity_seen = True
