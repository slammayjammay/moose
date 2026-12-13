"""Find the saved binding a drawn gesture means.

Rules:
  - distance 0 (identical strokes) always matches;
  - distance 1 matches only if the drawn gesture has FUZZY_MIN_STROKES or more;
  - anything further does not match.

Distance is the Levenshtein (edit) distance: how many strokes must be
inserted, deleted or changed to turn one gesture into the other.
"""
from dataclasses import dataclass

import moosegesture

from moose.binding import Binding
from moose.gesture import Gesture

FUZZY_MIN_STROKES = 5
FUZZY_MAX_DISTANCE = 1


@dataclass(frozen=True)
class Match:
    binding: Binding
    distance: int

    @property
    def exact(self):
        return self.distance == 0


def distance(a: Gesture, b: Gesture):
    """Edit distance between two gestures."""
    return moosegesture.levenshteinDistance(a.strokes, b.strokes)


def allowed_distance(gesture: Gesture):
    """The largest distance at which gesture may still match a binding."""
    return FUZZY_MAX_DISTANCE if len(gesture) >= FUZZY_MIN_STROKES else 0


def find_match(gesture: Gesture, bindings):
    """The closest binding within the allowed distance, or None.

    An exact match is returned as soon as it is found. Among equally close
    inexact matches, the first in bindings wins.
    """
    limit = allowed_distance(gesture)
    best = None
    for binding in bindings:
        d = distance(gesture, binding.gesture)
        if d == 0:
            return Match(binding, 0)
        if d <= limit and (best is None or d < best.distance):
            best = Match(binding, d)
    return best
