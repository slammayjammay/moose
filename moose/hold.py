"""Tracking one mouse's middle-button holds.

Pure logic: it is fed input events and decides, for each one, whether it
should be forwarded to apps. When the button is released it hands the path
drawn during the hold to a callback. It never reads or writes devices, and
never decides what the path means.

Paths are in raw mouse counts, read before the system applies pointer
acceleration or sensitivity, so acceleration plays no part here. Because of
that, how far the hand must move to draw a stroke depends on the mouse:
MooseGesture needs a stroke of MIN_STROKE_LENGTH units (see recognize.py),
which is a shorter movement on a more sensitive (higher DPI) mouse. If
strokes turn out too easy to trigger, raise MIN_STROKE_LENGTH or scale the
path before recognizing it.
"""
from evdev import ecodes as e

# Shortest distance between recorded points, in mouse counts. MooseGesture
# reads direction from the line between neighbouring points, and expects them
# to be spaced like on-screen cursor positions: points much closer than this
# point every which way from hand wobble, and a single gap as long as a whole
# stroke is skipped. Spacing by distance keeps the gaps the same at any speed.
MIN_POINT_DISTANCE = 10


class PathBuilder:
    """The pointer's path during one hold, relative to the press point.

    Movement is always accumulated, but a point is recorded only once the
    pointer is MIN_POINT_DISTANCE from the last one. The final position is
    always recorded by finish().
    """

    def __init__(self):
        self.x = self.y = 0
        self.points = [(0, 0)]

    def move(self, dx, dy):
        self.x += dx
        self.y += dy

    def sample(self):
        """Record the current position if it is far enough from the last point."""
        last_x, last_y = self.points[-1]
        if (self.x - last_x) ** 2 + (self.y - last_y) ** 2 >= MIN_POINT_DISTANCE ** 2:
            self.points.append((self.x, self.y))

    def finish(self):
        """Record the final position and return the complete path."""
        if (self.x, self.y) != self.points[-1]:
            self.points.append((self.x, self.y))
        return self.points


class HoldTracker:
    """Watches one mouse's events for holds of button.

    on_release(path) is called each time the button is released. The button's
    own press and release are never forwarded: whoever handles the path
    decides whether to send a click in their place.

    This is intended: the button is taken over entirely, so apps never see it
    held down. Middle press-and-drag (autoscroll, panning) does not reach
    them; a hold without a gesture becomes a plain click on release.
    """

    def __init__(self, on_release, button=e.BTN_MIDDLE):
        self.on_release = on_release
        self.button = button
        self._path = None  # a PathBuilder while the button is held

    def feed(self, ev):
        """Process one event. Returns True if it should be forwarded to apps."""
        if ev.type == e.EV_KEY and ev.code == self.button:
            if ev.value == 1:
                self._path = PathBuilder()
            elif ev.value == 0 and self._path is not None:
                path = self._path.finish()
                self._path = None
                self.on_release(path)
            return False

        if self._path is not None:
            if ev.type == e.EV_REL and ev.code == e.REL_X:
                self._path.move(ev.value, 0)
            elif ev.type == e.EV_REL and ev.code == e.REL_Y:
                self._path.move(0, ev.value)
            elif ev.type == e.EV_SYN and ev.code == e.SYN_REPORT:
                # One report can move both axes; sample only once it is complete.
                self._path.sample()

        return True
