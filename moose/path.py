"""PathBuilder: turns a stream of movements into the points of a path.

Shared by the mouse (hold.py) and the touchpad (swipe.py). Both feed it
movement in the same unit, mouse counts, so the spacing below and
MooseGesture's MIN_STROKE_LENGTH (see recognize.py) mean the same for both.
"""

# Shortest distance between recorded points, in mouse counts. MooseGesture
# reads direction from the line between neighbouring points, and expects them
# to be spaced like on-screen cursor positions: points much closer than this
# point every which way from hand wobble, and a single gap as long as a whole
# stroke is skipped. Spacing by distance keeps the gaps the same at any speed.
MIN_POINT_DISTANCE = 10


class PathBuilder:
    """The path drawn during one gesture, relative to where it started.

    Movement is always accumulated, but a point is recorded only once the
    position is MIN_POINT_DISTANCE from the last one. The final position is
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
