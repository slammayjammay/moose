"""Path to Gesture, using MooseGesture."""
import moosegesture

from moose.gesture import Gesture

# Shortest movement, in mouse counts, that MooseGesture counts as a stroke.
# Its own default is 60. It has no setting for this, so the module variable
# is set directly; it is read on every call.
MIN_STROKE_LENGTH = 45
moosegesture._MIN_STROKE_LEN = MIN_STROKE_LENGTH


def recognize(path):
    """The gesture drawn along path, a list of (x, y) points.

    Returns an empty Gesture if the path is too short to contain a stroke.
    """
    return Gesture(tuple(moosegesture.getGesture(path)))
