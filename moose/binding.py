"""The Binding type: a saved gesture and the name the user gave it.

Names are optional (a binding without one is "unnamed") and need not be
unique: they are labels for the user (and the on-gesture hook), not keys. Later fields (an action) are added here and in
to_dict/from_dict.
"""
import re
from dataclasses import dataclass

from moose.gesture import Gesture

# What a name may contain: no spaces, so it is easy to match in a hook script.
NAME_PATTERN = re.compile(r"[A-Za-z0-9_-]+")
# The name of a gesture saved without one.
DEFAULT_NAME = "unnamed"


@dataclass(frozen=True)
class Binding:
    name: str
    gesture: Gesture

    def __post_init__(self):
        if not isinstance(self.name, str) or not NAME_PATTERN.fullmatch(self.name):
            raise ValueError(
                f"name must be letters, digits, \"_\" or \"-\", got {self.name!r}"
            )

    def to_dict(self):
        return {"name": self.name, "gesture": str(self.gesture)}

    @classmethod
    def from_dict(cls, data):
        """Binding from one entry of the bindings file. Raises ValueError if malformed."""
        if not isinstance(data, dict) or not isinstance(data.get("gesture"), str):
            raise ValueError(f"binding must be an object with a \"gesture\" string, got {data!r}")
        gesture = Gesture.parse(data["gesture"])
        if not gesture:
            raise ValueError("binding has an empty gesture")
        return cls(data.get("name", DEFAULT_NAME), gesture)
