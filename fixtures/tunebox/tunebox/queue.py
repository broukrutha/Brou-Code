"""The play queue: next/previous, repeat modes, shuffle without repeats, play-next."""
import random

RESTART_THRESHOLD_MS = 3000


class PlayQueue:
    def __init__(self, track_ids, seed=0):
        if not track_ids:
            raise ValueError("queue needs at least one track")
        self.order = list(track_ids)
        self.pos = 0
        self.repeat = "off"           # off | one | all
        self.shuffled = False
        self.history = []
        self._rng = random.Random(seed)
        self._original = list(track_ids)

    @property
    def current(self):
        return self.order[self.pos]

    def set_repeat(self, mode):
        if mode not in ("off", "one", "all"):
            raise ValueError(f"bad repeat mode {mode!r}")
        self.repeat = mode

    def next(self):
        """Advance and return the new current track, or None at the end (repeat off)."""
        self.history.append(self.current)
        if self.repeat == "one":
            return self.current
        if self.pos + 1 < len(self.order):
            self.pos += 1
            return self.current
        if self.repeat == "all":
            self.pos = 0
            return self.current
        return None

    def previous(self, position_ms):
        """If more than 3 s into the track, restart it; otherwise go back one track (stays at the first)."""
        if position_ms > RESTART_THRESHOLD_MS or self.pos == 0:
            return self.current
        self.pos -= 1
        return self.current

    def shuffle(self):
        """Shuffle the tracks after the current one; the current track keeps playing."""
        rest = self.order[self.pos + 1:]
        self._rng.shuffle(rest)
        self.order = self.order[:self.pos + 1] + rest
        self.shuffled = True

    def unshuffle(self):
        """Back to the original order, continuing from the current track."""
        cur = self.current
        self.order = list(self._original)
        self.pos = self.order.index(cur)
        self.shuffled = False

    def play_next(self, track_id):
        """Insert a track to play right after the current one."""
        self.order.insert(self.pos + 1, track_id)
        self._original.insert(self._original.index(self.current) + 1, track_id)

    def add_to_end(self, track_id):
        self.order.append(track_id)
        self._original.append(track_id)

    def upcoming(self, n=5):
        """The next n tracks that would play (wrapping around when repeat is 'all')."""
        out = []
        i = self.pos
        for _ in range(n):
            i += 1
            if i >= len(self.order):
                if self.repeat != "all":
                    break
                i = 0
            out.append(self.order[i])
        return out
