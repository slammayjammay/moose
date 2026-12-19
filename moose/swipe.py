"""Tracking three-finger swipes on one touchpad.

Pure logic, like hold.py: it is fed the touchpad's input events and hands
the path of each valid swipe to a callback. It never reads devices or decides
what a path means; the one thing it needs from the device, its state after
events were lost, comes from a function it is given.

How a touchpad reports
----------------------
The kernel sends events in frames, each ended by SYN_REPORT. A frame says:

  - how many fingers are down, as one held BTN_TOOL_* key (FINGER for 1,
    DOUBLETAP for 2, ... QUINTTAP for 5 or more). This, not the number of
    tracked contacts, is the finger count: some touchpads track the position
    of fewer fingers than they detect.
  - where each finger is, in numbered slots: ABS_MT_SLOT selects the slot the
    next ABS_MT_* events are about, ABS_MT_TRACKING_ID -1 ends that slot's
    contact and any other value starts a new one.

Only changes are sent. Every decision here is made at the end of a frame.

What counts as a swipe
----------------------
Fingers never land or lift at exactly the same moment, so even a clean swipe
passes through 1 and 2 fingers at both ends. A swipe:

  - starts when the count reaches 3 within LAND_WINDOW of the first finger
    touching an empty touchpad;
  - is drawn only by frames with exactly 3 fingers, so movement while fingers
    land and lift is left out;
  - ends when the count falls below 3 and gets below 2 within LIFT_WINDOW of
    leaving 3 (a finger left resting is fine). The path ends at the last
    3-finger frame.

It is abandoned if the count reaches 4 or more, rises again after falling,
or stays at 2 for longer than LIFT_WINDOW, and if the kernel reports lost
events. After an abandoned swipe, or fingers that landed too slowly (two
fingers scrolling, then a third added), nothing starts until the touchpad is
empty again.

Windows are timed by the events' own timestamps, never the clock, so a
decision can wait for the next frame: fingers that are still send nothing.
That delays when a swipe is reported, never whether.

Units
-----
Paths are in mouse counts, the unit hold.py uses, so MIN_POINT_DISTANCE and
MIN_STROKE_LENGTH apply unchanged. counts_per_unit() converts touchpad units
to counts through the touchpad's resolution, so the finger travel a gesture
needs is the same on every touchpad, scaled by the user's --touchpad-scale.
"""
import logging

from evdev import ecodes as e

from moose.path import PathBuilder

log = logging.getLogger(__name__)

FINGERS = 3

# Seconds allowed between the first finger landing and the third, and
# between the count leaving 3 and falling below 2.
LAND_WINDOW = 0.15
LIFT_WINDOW = 0.15

# Mouse counts per millimetre of finger travel, at --touchpad-scale 1. With
# MIN_STROKE_LENGTH at 45, a stroke needs about 7.5 mm.
COUNTS_PER_MM = 6

# Width assumed for a touchpad that doesn't report its resolution.
ASSUMED_WIDTH_MM = 100

FINGER_KEYS = {
    e.BTN_TOOL_FINGER: 1,
    e.BTN_TOOL_DOUBLETAP: 2,
    e.BTN_TOOL_TRIPLETAP: 3,
    e.BTN_TOOL_QUADTAP: 4,
    e.BTN_TOOL_QUINTTAP: 5,
}

# Tracker states.
IDLE = "idle"              # no fingers down
LANDING = "landing"        # 1 or 2 fingers down, waiting for the third
SWIPING = "swiping"        # 3 fingers down, drawing the path
LIFTING = "lifting"        # down to 2 from 3, waiting for the rest to lift
WAIT_EMPTY = "wait-empty"  # fingers down that can't start a swipe


def counts_per_unit(x_axis, y_axis, scale=1.0):
    """Mouse counts per touchpad unit, as (x, y).

    x_axis and y_axis are the touchpad's ABS_MT_POSITION_X and _Y AbsInfo.
    scale is the user's --touchpad-scale: above 1, less finger travel draws
    the same gesture.
    """
    if x_axis.resolution > 0 and y_axis.resolution > 0:
        x_per_mm, y_per_mm = x_axis.resolution, y_axis.resolution
    else:
        x_per_mm = y_per_mm = (x_axis.max - x_axis.min) / ASSUMED_WIDTH_MM
    return (COUNTS_PER_MM * scale / x_per_mm, COUNTS_PER_MM * scale / y_per_mm)


class SwipeTracker:
    """Watches one touchpad's events for three-finger swipes.

    on_swipe(path) is called for each valid swipe, with the path drawn by
    the fingers' average movement, in mouse counts. A swipe with almost no
    movement (a three-finger tap) is still reported; its path just holds no
    stroke.

    scale is (x, y) mouse counts per touchpad unit, from counts_per_unit().
    read_state() returns the touchpad's state now, as (held keys, selected
    slot); it is called once at the start and again after lost events.
    """

    def __init__(self, on_swipe, scale, read_state):
        self.on_swipe = on_swipe
        self.scale_x, self.scale_y = scale
        self.read_state = read_state
        self.state = IDLE
        self._held = set()        # BTN_TOOL_* keys held down
        self._slot = 0            # slot the next ABS_MT_* events are about
        self._contacts = {}       # slot -> [x, y], either None until reported
        self._restarted = set()   # slots whose contact began this frame
        self._last = {}           # slot -> (x, y) at the end of the last frame
        self._dropping = False    # discarding events after SYN_DROPPED
        self._path = None         # a PathBuilder while SWIPING or LIFTING
        self._since = 0.0         # when LANDING or LIFTING began
        self._resync()

    def feed(self, ev):
        """Process one event."""
        if ev.type == e.EV_SYN:
            if ev.code == e.SYN_DROPPED:
                self._dropping = True
                self._abandon("events were lost")
            elif ev.code == e.SYN_REPORT:
                if self._dropping:
                    # The kernel's rule: drop everything up to and including
                    # the next SYN_REPORT, then ask the device for its state.
                    self._dropping = False
                    self._resync()
                else:
                    self._end_frame(ev.timestamp())
        elif self._dropping:
            pass
        elif ev.type == e.EV_KEY and ev.code in FINGER_KEYS:
            if ev.value:
                self._held.add(ev.code)
            else:
                self._held.discard(ev.code)
        elif ev.type == e.EV_ABS:
            self._abs(ev.code, ev.value)

    @property
    def fingers(self):
        """How many fingers are down, as of the last event."""
        return max((FINGER_KEYS[key] for key in self._held), default=0)

    # --- events --------------------------------------------------------------

    def _abs(self, code, value):
        if code == e.ABS_MT_SLOT:
            self._slot = value
        elif code == e.ABS_MT_TRACKING_ID:
            if value == -1:
                self._contacts.pop(self._slot, None)
            else:
                self._contacts[self._slot] = [None, None]
                self._restarted.add(self._slot)
        elif code in (e.ABS_MT_POSITION_X, e.ABS_MT_POSITION_Y):
            # A slot not seen begin (lost events, or fingers down at start)
            # is adopted at its first position.
            contact = self._contacts.setdefault(self._slot, [None, None])
            contact[0 if code == e.ABS_MT_POSITION_X else 1] = value

    def _movement(self):
        """Average movement of the contacts in both this frame and the last,
        in mouse counts. Also makes this frame the last one."""
        now = {
            slot: (x, y) for slot, (x, y) in self._contacts.items()
            if x is not None and y is not None
        }
        moves = [
            (x - self._last[slot][0], y - self._last[slot][1])
            for slot, (x, y) in now.items()
            if slot in self._last and slot not in self._restarted
        ]
        self._last = now
        self._restarted.clear()
        if not moves:
            return 0.0, 0.0
        dx = sum(m[0] for m in moves) / len(moves)
        dy = sum(m[1] for m in moves) / len(moves)
        return dx * self.scale_x, dy * self.scale_y

    def _resync(self):
        """Start over from the device's state: nothing is known about contacts."""
        held, self._slot = self.read_state()
        self._held = {key for key in held if key in FINGER_KEYS}
        self._contacts.clear()
        self._restarted.clear()
        self._last = {}
        self.state = IDLE if self.fingers == 0 else WAIT_EMPTY

    # --- the rules -----------------------------------------------------------

    def _end_frame(self, now):
        n = self.fingers
        dx, dy = self._movement()

        if self.state == IDLE:
            if n == FINGERS:
                self._start()
            elif n > FINGERS:
                self.state = WAIT_EMPTY
            elif n > 0:
                self.state = LANDING
                self._since = now

        elif self.state == LANDING:
            if n == 0:
                self.state = IDLE
            elif n > FINGERS or now - self._since > LAND_WINDOW:
                log.debug("not a swipe: fingers landed too slowly, or too many")
                self.state = WAIT_EMPTY
            elif n == FINGERS:
                self._start()

        elif self.state == SWIPING:
            if n == FINGERS:
                self._path.move(dx, dy)
                self._path.sample()
            elif n > FINGERS:
                self._abandon("more than %d fingers" % FINGERS)
            elif n == FINGERS - 1:
                self.state = LIFTING
                self._since = now
            else:
                self._finish()

        elif self.state == LIFTING:
            if n >= FINGERS:
                self._abandon("fingers went down again while lifting")
            elif now - self._since > LIFT_WINDOW:
                self._abandon("stayed at %d fingers" % (FINGERS - 1))
            elif n < FINGERS - 1:
                self._finish()

        elif self.state == WAIT_EMPTY:
            if n == 0:
                self.state = IDLE

    def _start(self):
        log.debug("swipe started")
        self.state = SWIPING
        self._path = PathBuilder()

    def _finish(self):
        path = self._path.finish()
        self._path = None
        self.state = IDLE if self.fingers == 0 else WAIT_EMPTY
        self.on_swipe(path)

    def _abandon(self, reason):
        if self._path is not None:
            log.debug("swipe abandoned: %s", reason)
            self._path = None
        self.state = IDLE if self.fingers == 0 else WAIT_EMPTY
