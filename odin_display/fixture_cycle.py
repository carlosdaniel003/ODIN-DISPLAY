"""Independent fixture lifecycle. No camera, UI, or CHECK verdict authority."""
from dataclasses import dataclass

EMPTY, PRESENT, UNKNOWN = "empty", "present", "unknown"
WAIT_EMPTY, READY, ACTIVE, LOCKED = "wait_empty", "ready", "active", "locked"
PRESENCE_GRACE_SECONDS = 2.0
RECHECK_AFTER_SECONDS = .65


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
        self.uncertain_empty = False

    def lock(self):
        self.state = LOCKED
        self.uncertain_since = None
        self.uncertain_empty = False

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
        self.uncertain_empty = False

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
                self.uncertain_since = None
                self.uncertain_empty = False
                return "removed"
        elif self.presence == PRESENT and self.state == READY:
            self.state = ACTIVE
            self.activity_seen = False
            return "start"
        if self.state == ACTIVE:
            # Pause on uncertain presence, including the settling interval
            # before PRESENT is confirmed again. Never feed a judgment then.
            if self.presence != PRESENT:
                if self.uncertain_since is None:
                    self.uncertain_since = now
                self.uncertain_empty |= presence == EMPTY
            if self.uncertain_since is not None:
                elapsed = now-self.uncertain_since
                if elapsed+1e-9 >= PRESENCE_GRACE_SECONDS:
                    self.lock()
                    return "presence_lost"
                if self.presence == PRESENT:
                    recheck = self.uncertain_empty or elapsed+1e-9 >= RECHECK_AFTER_SECONDS
                    self.uncertain_since = None
                    self.uncertain_empty = False
                    if recheck:
                        # A hidden swap cannot be excluded. The panel must
                        # discard partial verdicts and begin at CHECK 1.
                        self.activity_seen = False
                        return "recheck"
        return None

    def can_sample(self):
        return (self.state == ACTIVE and self.raw_presence == PRESENT
                and self.presence == PRESENT and self.uncertain_since is None)

    def note_activity(self,positive):
        """Latch positive optical evidence; darkness never means loss of power."""
        if self.can_sample() and positive:
            self.activity_seen = True
