"""Independent fixture lifecycle. No camera, UI, or CHECK verdict authority."""
from dataclasses import dataclass

EMPTY, PRESENT, UNKNOWN = "empty", "present", "unknown"
OFF, ON = "off", "on"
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
        self.power_filter = Stable()
        self.last_token = self.last_time = None
        self.presence = self.power = UNKNOWN
        self.powered = False
        self.raw_presence = self.raw_power = UNKNOWN

    def lock(self):
        self.state = LOCKED
        self.powered = False

    def interrupt(self):
        """Loss of evidence never releases a locked board."""
        if self.state == ACTIVE:
            self.lock()
        elif self.state == READY:
            self.state = WAIT_EMPTY
        self.presence_filter.reset()
        self.power_filter.reset()
        self.presence = self.power = UNKNOWN
        self.raw_presence = self.raw_power = UNKNOWN
        self.last_time = None

    def observe(self,token,now,presence,power):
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
        self.raw_power = power if presence == PRESENT else UNKNOWN
        self.presence = self.presence_filter.feed(presence,now,.30,3)
        self.power = self.power_filter.feed(self.raw_power,now,.10,2)
        if self.presence == EMPTY:
            if self.state != READY:
                self.state = READY
                self.powered = False
                return "removed"
        elif self.presence == PRESENT and self.state == READY:
            self.state = ACTIVE
            self.powered = False
            return "start"
        if self.state == ACTIVE and self.powered and self.power == OFF:
            self.lock()
            return "power_loss"
        return None

    def can_sample(self,arming):
        if self.state != ACTIVE or self.raw_presence != PRESENT or self.presence != PRESENT:
            return False
        # OFF before arm; after arm, require independent ON. The display
        # itself may legitimately blink while the power indicator remains ON.
        if arming:
            return self.raw_power == OFF and self.power == OFF
        if self.raw_power == ON and self.power == ON:
            self.powered = True
            return True
        return False
