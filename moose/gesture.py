"""The Gesture value type, shared by every other module."""
from dataclasses import dataclass

# The eight directions MooseGesture reports, clockwise from up.
DIRECTIONS = ("U", "UR", "R", "DR", "D", "DL", "L", "UL")


@dataclass(frozen=True)
class Gesture:
    """An ordered sequence of strokes, e.g. Gesture(("D", "R", "UL")).

    Immutable and hashable. An empty gesture (no strokes) is falsy, which is
    what a plain click without movement produces.
    """

    strokes: tuple[str, ...] = ()

    def __post_init__(self):
        strokes = tuple(self.strokes)
        bad = [s for s in strokes if s not in DIRECTIONS]
        if bad:
            raise ValueError(f"unknown direction(s) {bad}; expected some of {DIRECTIONS}")
        object.__setattr__(self, "strokes", strokes)

    @classmethod
    def parse(cls, text):
        """Gesture from space-separated directions, e.g. "D R UL"."""
        return cls(tuple(text.split()))

    def __str__(self):
        return " ".join(self.strokes)

    def __len__(self):
        return len(self.strokes)

    def __iter__(self):
        return iter(self.strokes)
