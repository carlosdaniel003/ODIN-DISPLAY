"""Bounded evidence across illuminated windows of a blinking CHECK."""
MIN_DARK = .18
MIN_DARK_FRAMES = 3
MAX_DARK = 1.8
EDGE_GRACE = .30
MAX_LIT = 1.6
MIN_PULSE = .20


def is_blinking(check):
    return check.get("blinking",str(check.get("name","")).strip().casefold() in ("blue","bluetooth")) is True


class BlinkEvidence:
    def __init__(self):
        self.reset()

    def _clear_run(self):
        self.run_key = self.run_start = self.run_last = None
        self.run_count = 0
        self.run_witnesses = set()

    def reset(self, reason="reset"):
        self.last_reset = reason
        self.last_dark_interval_ms = None
        self.last_dark_frames = 0
        self.first = None
        self.first_start = None
        self.first_witnesses = set()
        self.last_lit = None
        self.dark_start = self.last_dark = None
        self.dark_count = 0
        self.second = False
        self.last_known = None
        self._clear_run()

    def observe(self, key, now, kind, required, witnesses=()):
        """Only stable evidence of the same specific defect on two lit pulses."""
        # One brief weak sample may be skipped, but only when it still
        # indicates the SAME defect and at least two common lit witnesses.
        # It does not increment the count or refresh the last valid timestamp.
        if (kind == "weak_transition" and key is not None
                and key == self.run_key and self.last_known is not None
                and now-self.last_known <= EDGE_GRACE
                and len(set(witnesses) & self.run_witnesses) >= 2):
            return False
        if kind == "unknown":
            self._clear_run()
            if self.last_known is None or now-self.last_known > EDGE_GRACE:
                self.reset("unknown_gap")
            return False
        if kind not in ("candidate","off"):
            self.reset(kind)
            return False
        if self.last_known is not None and now-self.last_known > EDGE_GRACE:
            self.reset("sample_gap")
        self.last_known = now
        if kind == "off":
            self._clear_run()
            if self.first is None:
                return False
            if self.second:
                self.reset("second_pulse_ended")
                return False
            if self.dark_start is None:
                if now-self.last_lit > EDGE_GRACE or now-self.first_start > MAX_LIT:
                    self.reset("lit_window_expired")
                    return False
                self.dark_start = now
            elif now-self.last_dark > EDGE_GRACE:
                self.reset("dark_sample_gap")
                return False
            self.last_dark = now
            self.dark_count += 1
            if now-self.dark_start > MAX_DARK:
                self.reset("dark_window_expired")
            return False

        witnesses = set(witnesses)
        if self.first is not None and (key != self.first or len(witnesses & self.first_witnesses)<2):
            self.reset("different_defect_or_witnesses")
        if self.first is not None and self.dark_start is not None and not self.second:
            # Three actual OFF samples cover only two sample intervals.
            # A physical 400 ms dark pulse sampled at ~110 ms often has
            # a verified span of 220–330 ms, not 350 ms.
            span = self.last_dark-self.dark_start
            count = self.dark_count
            if (count >= MIN_DARK_FRAMES and span+1e-9 >= MIN_DARK
                    and now-self.dark_start <= MAX_DARK
                    and now-self.last_dark <= EDGE_GRACE):
                self.second = True
            else:
                self.reset("dark_window_insufficient")
            self.last_dark_interval_ms = round(span*1000)
            self.last_dark_frames = count
        self.last_known = self.last_lit = now
        common = self.run_witnesses & witnesses
        if self.run_key != key or len(common)<2:
            self.run_key,self.run_start,self.run_count = key,now,1
            self.run_witnesses = witnesses
        else:
            self.run_count += 1
            self.run_witnesses = common
        self.run_last = now
        stable = (len(self.run_witnesses)>=2 and self.run_count>=3
                  and now-self.run_start+1e-9>=required)
        if self.first is None:
            if stable:
                self.first,self.first_start = key,self.run_start
                self.first_witnesses = set(self.run_witnesses)
            return False
        if self.second:
            return stable and len(self.run_witnesses & self.first_witnesses)>=2
        if now-self.first_start > MAX_LIT:
            self.reset("lit_window_expired")
        return False

    @property
    def pulses(self):
        return int(self.first is not None)

    @property
    def witnesses(self):
        return frozenset(self.first_witnesses)

    def run_ms(self,now):
        return round((self.run_last-self.run_start)*1000) if self.run_start is not None else 0


    def diagnostics(self):
        span = (round((self.last_dark-self.dark_start)*1000)
                if self.dark_start is not None else self.last_dark_interval_ms)
        return {"dark_ms":span,
                "dark_frames":self.dark_count if self.dark_start is not None else self.last_dark_frames,
                "dark_required_ms":round(MIN_DARK*1000),
                "dark_required_frames":MIN_DARK_FRAMES,
                "second_pulse":self.second,
                "last_reset":self.last_reset}
