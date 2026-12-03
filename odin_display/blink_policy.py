"""Bounded evidence across the illuminated windows of a blinking CHECK.

No camera/timer access, no decision authority. Unknown transition samples
never count as lit or dark evidence. Missing frames reset the tracker.
"""
MIN_DARK = .35
MAX_DARK = 1.8
EDGE_GRACE = .30
MAX_LIT = 1.6
MIN_PULSE = .30


def is_blinking(check):
    # Backwards-compatible default for this board; explicit recipe setting wins.
    return check.get("blinking",str(check.get("name","")).strip().casefold() in ("blue","bluetooth")) is True


class BlinkEvidence:
    def __init__(self):
        self.reset()

    def reset(self):
        self.first = None
        self.first_start = None
        self.last_lit = None
        self.dark_start = self.last_dark = None
        self.dark_count = 0
        self.second = False
        self.last_known = None

    def observe(self, pattern, now, kind, stable):
        """Return True only on a second stable, matching defective lit pulse."""
        if kind == "unknown":
            if self.last_known is None or now-self.last_known > EDGE_GRACE:
                self.reset()
            return False
        if kind not in ("candidate","off"):
            self.reset()
            return False
        if self.last_known is not None and now-self.last_known > EDGE_GRACE:
            self.reset()
        self.last_known = now
        if kind == "off":
            if self.first is None:
                return False
            if self.second:
                self.reset()
                return False
            if self.dark_start is None:
                if now-self.last_lit > EDGE_GRACE or now-self.first_start > MAX_LIT:
                    self.reset()
                    return False
                self.dark_start = now
            elif now-self.last_dark > EDGE_GRACE:
                self.reset()
                return False
            self.last_dark = now
            self.dark_count += 1
            if now-self.dark_start > MAX_DARK:
                self.reset()
            return False
        # A changed defect or an intervening known pattern cannot reuse evidence.
        if self.first is not None and pattern != self.first:
            self.reset()
        if self.first is not None and self.dark_start is not None and not self.second:
            if (self.dark_count >= 3 and self.last_dark-self.dark_start+1e-9 >= MIN_DARK
                    and now-self.dark_start <= MAX_DARK
                    and now-self.last_dark <= EDGE_GRACE):
                self.second = True
            else:
                self.reset()
        self.last_known = self.last_lit = now
        if self.first is None:
            if stable:
                self.first = pattern
                self.first_start = now
            return False
        if self.second:
            return bool(stable)
        if now-self.first_start > MAX_LIT:
            self.reset()
        return False

    @property
    def pulses(self):
        return int(self.first is not None)
