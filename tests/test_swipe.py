"""Tests for moose.swipe: which finger sequences make a swipe, and its path.

Run from the repository root with `python -m unittest`.

Most tests drive a FakePad, which writes the events a real touchpad would.
TraceTest replays traces of a real touchpad saved by tests/capture.py.
"""
import json
import unittest
from pathlib import Path

from evdev import AbsInfo, InputEvent, ecodes as e

from moose.recognize import recognize
from moose.swipe import LAND_WINDOW, LIFT_WINDOW, SwipeTracker, counts_per_unit

TOOL_KEYS = {
    1: e.BTN_TOOL_FINGER,
    2: e.BTN_TOOL_DOUBLETAP,
    3: e.BTN_TOOL_TRIPLETAP,
    4: e.BTN_TOOL_QUADTAP,
    5: e.BTN_TOOL_QUINTTAP,
}
TRACES = Path(__file__).parent / "traces"

# Comfortably inside and outside the landing and lifting windows.
QUICK = 0.03
SLOW_LAND = LAND_WINDOW + 0.1
SLOW_LIFT = LIFT_WINDOW + 0.1


class FakePad:
    """A touchpad writing events into a SwipeTracker, one frame at a time.

    Units are mouse counts (scale 1), and every frame is 10 ms after the
    last unless told otherwise.
    """

    def __init__(self, fingers=0, slot=0):
        self.swipes = []  # every path the tracker reported
        self.fingers = fingers
        self.slot = slot
        self.tracker = SwipeTracker(self.swipes.append, (1.0, 1.0), self.state)
        self.t = 100.0
        self.contacts = {}  # slot -> (x, y)
        self._next_id = 1

    def state(self):
        """What the device reports when asked: held keys and selected slot."""
        return ([TOOL_KEYS[self.fingers]] if self.fingers else []), self.slot

    @property
    def gestures(self):
        """What each reported swipe was recognized as, without empty ones."""
        return [str(g) for g in map(recognize, self.swipes) if g]

    # --- single frames -------------------------------------------------------

    def frame(self, fingers=None, touch=None, lift=(), move=None, after=0.01):
        """One frame: lift contacts, touch new ones at {slot: (x, y)}, move
        every contact by (dx, dy), and set the finger count."""
        self.t += after
        for slot in lift:
            self._select(slot)
            self._send(e.EV_ABS, e.ABS_MT_TRACKING_ID, -1)
            del self.contacts[slot]
        for slot, (x, y) in (touch or {}).items():
            self._select(slot)
            self._send(e.EV_ABS, e.ABS_MT_TRACKING_ID, self._next_id)
            self._next_id += 1
            self._position(slot, x, y)
        if move:
            for slot, (x, y) in sorted(self.contacts.items()):
                self._select(slot)
                self._position(slot, x + move[0], y + move[1])
        if fingers is not None and fingers != self.fingers:
            if self.fingers:
                self._send(e.EV_KEY, TOOL_KEYS[self.fingers], 0)
            if fingers:
                self._send(e.EV_KEY, TOOL_KEYS[fingers], 1)
            self.fingers = fingers
        self._send(e.EV_SYN, e.SYN_REPORT, 0)

    def _select(self, slot):
        if slot != self.slot:
            self._send(e.EV_ABS, e.ABS_MT_SLOT, slot)
            self.slot = slot

    def _position(self, slot, x, y):
        self._send(e.EV_ABS, e.ABS_MT_POSITION_X, x)
        self._send(e.EV_ABS, e.ABS_MT_POSITION_Y, y)
        self.contacts[slot] = (x, y)

    def _send(self, type_, code, value):
        sec = int(self.t)
        self.tracker.feed(InputEvent(sec, round((self.t - sec) * 1e6), type_, code, value))

    # --- gestures ------------------------------------------------------------

    def land(self, fingers=3, stagger=0.0):
        """Put fingers down next to each other: all in one frame, or one per
        frame, stagger seconds apart."""
        new = [s for s in range(5) if s not in self.contacts][:fingers - len(self.contacts)]
        if not stagger:
            self.frame(fingers, touch={s: (500 + 40 * s, 500) for s in new})
            return
        for s in new:
            self.frame(len(self.contacts) + 1, touch={s: (500 + 40 * s, 500)}, after=stagger)

    def lift(self, leave=0, stagger=0.0):
        """Lift fingers until leave are down: all in one frame, or one per
        frame, stagger seconds apart."""
        going = sorted(self.contacts, reverse=True)[:len(self.contacts) - leave]
        if not stagger:
            self.frame(leave, lift=going)
            return
        for i, s in enumerate(going):
            self.frame(len(self.contacts) - 1, lift=[s], after=0.01 if i == 0 else stagger)

    def lose_events(self, lift=False):
        """The kernel drops events: SYN_DROPPED, then what happened meanwhile
        is never sent (with lift, every finger lifted), then a SYN_REPORT."""
        self._send(e.EV_SYN, e.SYN_DROPPED, 0)
        if lift:
            self.contacts.clear()
            self.fingers = 0
        self.frame()

    def drag(self, dx, dy, steps=10):
        """Move every finger by (dx, dy) in total, over steps frames."""
        for _ in range(steps):
            self.frame(move=(dx / steps, dy / steps))


class SwipeTest(unittest.TestCase):
    def test_swipe(self):
        pad = FakePad()
        pad.land()
        pad.drag(200, 0)
        pad.lift()
        self.assertEqual(pad.gestures, ["R"])

    def test_several_strokes(self):
        pad = FakePad()
        pad.land()
        pad.drag(150, -150)
        pad.drag(150, 150)
        pad.drag(-300, 0)
        pad.lift()
        self.assertEqual(pad.gestures, ["UR DR L"])

    def test_fingers_landing_and_lifting_one_by_one(self):
        pad = FakePad()
        pad.land(stagger=QUICK)
        pad.drag(0, 200)
        pad.lift(stagger=QUICK)
        self.assertEqual(pad.gestures, ["D"])

    def test_movement_while_landing_and_lifting_is_left_out(self):
        pad = FakePad()
        pad.land(2, stagger=0.01)
        pad.drag(0, -200, steps=3)  # 2 fingers: not part of the swipe
        pad.land(3)
        pad.drag(200, 0)
        pad.frame(2, lift=[2], move=(0, 200))  # moving as a finger lifts
        pad.drag(0, 200, steps=3)  # 2 fingers again
        pad.lift()
        self.assertEqual(pad.gestures, ["R"])
        self.assertEqual(pad.swipes[0][-1], (200, 0))

    def test_one_finger_left_resting(self):
        pad = FakePad()
        pad.land()
        pad.drag(-200, 0)
        pad.lift(leave=1, stagger=QUICK)
        self.assertEqual(pad.gestures, ["L"])

    def test_tap_is_reported_without_strokes(self):
        pad = FakePad()
        pad.land()
        pad.lift()
        self.assertEqual(len(pad.swipes), 1)
        self.assertEqual(pad.gestures, [])

    def test_contact_restarting_in_a_slot_does_not_jump(self):
        # One finger lifts as another lands, both in slot 1, far apart; the
        # count stays 3, so the swipe goes on but must not jump to the new finger.
        pad = FakePad()
        pad.land()
        pad.drag(100, 0)
        pad.frame(lift=[1], touch={1: (-5000, -5000)})
        pad.drag(100, 0)
        pad.lift()
        # Check the path itself: MooseGesture skips a single long jump, so
        # the gesture alone would not show one.
        self.assertEqual(pad.swipes[0][-1], (200, 0))

    def test_touchpad_tracking_fewer_fingers_than_it_counts(self):
        # Some touchpads report 3 fingers but positions for only 2.
        pad = FakePad()
        pad.frame(3, touch={0: (500, 500), 1: (540, 500)})
        pad.drag(0, -200)
        pad.lift()
        self.assertEqual(pad.gestures, ["U"])


class NotASwipeTest(unittest.TestCase):
    def assertNoSwipe(self, pad):
        self.assertEqual(pad.swipes, [])

    def test_fingers_landing_too_slowly(self):
        pad = FakePad()
        pad.land(2, stagger=0.01)
        pad.drag(0, 200, steps=round(SLOW_LAND / 0.01))  # two-finger scrolling
        pad.land(3)
        pad.drag(200, 0)
        pad.lift()
        self.assertNoSwipe(pad)

    def test_third_finger_landing_late_on_still_fingers(self):
        # Two still fingers send nothing, so the next frame is the third landing.
        pad = FakePad()
        pad.land(2)
        pad.t += SLOW_LAND
        pad.land(3)
        pad.drag(200, 0)
        pad.lift()
        self.assertNoSwipe(pad)

    def test_four_fingers(self):
        pad = FakePad()
        pad.land(4)
        pad.drag(200, 0)
        pad.lift()
        self.assertNoSwipe(pad)

    def test_four_fingers_landing_then_one_lifting(self):
        pad = FakePad()
        pad.land(2)
        pad.land(4)
        pad.lift(leave=3)
        pad.drag(200, 0)
        pad.lift()
        self.assertNoSwipe(pad)

    def test_fourth_finger_during_swipe(self):
        pad = FakePad()
        pad.land()
        pad.drag(200, 0)
        pad.land(4)
        pad.lift(leave=3)
        pad.drag(200, 0)
        pad.lift()
        self.assertNoSwipe(pad)

    def test_dip_to_two_fingers_and_back(self):
        pad = FakePad()
        pad.land()
        pad.drag(200, 0)
        pad.lift(leave=2)
        pad.land(3)
        pad.drag(200, 0)
        pad.lift()
        self.assertNoSwipe(pad)

    def test_staying_at_two_fingers(self):
        pad = FakePad()
        pad.land()
        pad.drag(200, 0)
        pad.lift(leave=2)
        pad.frame(after=SLOW_LIFT)
        pad.lift()
        self.assertNoSwipe(pad)

    def test_still_fingers_staying_at_two_then_lifting_together(self):
        # Still fingers send nothing, so the next frame is the lift itself.
        pad = FakePad()
        pad.land()
        pad.drag(200, 0)
        pad.lift(leave=2)
        pad.t += SLOW_LIFT
        pad.lift()
        self.assertNoSwipe(pad)

    def test_lost_events(self):
        pad = FakePad()
        pad.land()
        pad.drag(200, 0)
        pad.lose_events()
        pad.drag(200, 0)
        pad.lift()
        self.assertNoSwipe(pad)

    def test_fingers_already_down_at_start(self):
        pad = FakePad(fingers=3)
        pad.drag(200, 0)
        pad.frame(0)
        self.assertNoSwipe(pad)


class RecoveryTest(unittest.TestCase):
    """After something that isn't a swipe, the next real one still works."""

    def check(self, not_a_swipe):
        pad = FakePad()
        not_a_swipe(pad)
        pad.lift()
        pad.land()
        pad.drag(0, 200)
        pad.lift()
        self.assertEqual(pad.gestures, ["D"])

    def test_after_four_fingers(self):
        self.check(lambda pad: (pad.land(4), pad.drag(200, 0), pad.lift(leave=3), pad.drag(200, 0)))

    def test_after_slow_landing(self):
        self.check(lambda pad: (pad.land(2), pad.frame(after=SLOW_LAND), pad.land(3)))

    def test_after_lost_events(self):
        self.check(lambda pad: (pad.land(), pad.lose_events()))

    def test_after_lifting_while_events_were_lost(self):
        # Only asking the device shows the fingers are gone.
        self.check(lambda pad: (pad.land(), pad.drag(200, 0), pad.lose_events(lift=True)))


class CountsPerUnitTest(unittest.TestCase):
    def test_uses_resolution(self):
        x = AbsInfo(0, 0, 3000, 0, 0, 30)
        y = AbsInfo(0, 0, 2000, 0, 0, 40)
        sx, sy = counts_per_unit(x, y)
        self.assertAlmostEqual(sx * 30, sy * 40)  # 1 mm is the same either way

    def test_scale_shortens_the_travel(self):
        x = y = AbsInfo(0, 0, 3000, 0, 0, 30)
        self.assertAlmostEqual(counts_per_unit(x, y, 2.0)[0], 2 * counts_per_unit(x, y)[0])

    def test_without_resolution(self):
        x = AbsInfo(0, 0, 3000, 0, 0, 0)
        y = AbsInfo(0, 0, 2000, 0, 0, 0)
        sx, sy = counts_per_unit(x, y)
        self.assertGreater(sx, 0)
        self.assertEqual(sx, sy)


class TraceTest(unittest.TestCase):
    """Replays each trace in tests/traces and checks the gestures it makes."""

    def test_traces(self):
        traces = sorted(TRACES.glob("*.jsonl"))
        if not traces:
            self.skipTest("no traces saved yet; see tests/capture.py")
        for trace in traces:
            with self.subTest(trace=trace.name):
                header, events = load_trace(trace)
                swipes = []
                tracker = SwipeTracker(
                    swipes.append,
                    counts_per_unit(_axis(header["x"]), _axis(header["y"]), header["scale"]),
                    lambda: (header["keys"], header["slot"]),
                )
                for ev in events:
                    tracker.feed(InputEvent(*ev))
                gestures = [str(g) for g in map(recognize, swipes) if g]
                self.assertEqual(gestures, header["expect"])


def _axis(spec):
    minimum, maximum, resolution = spec
    return AbsInfo(0, minimum, maximum, 0, 0, resolution)


def load_trace(path):
    """A trace's header and its events, as lists of [sec, usec, type, code, value]."""
    with open(path) as f:
        header = json.loads(f.readline())
        return header, [json.loads(line) for line in f if line.strip()]


if __name__ == "__main__":
    unittest.main()
