"""The on-gesture hook: a user script run after every gesture.

The script is the user's: it is run as is, in the background, and never
waited on or watched. It learns about the gesture from its environment:

    MOOSE_GESTURE    the gesture drawn, e.g. "D R U"
    MOOSE_NAME       the name of the binding it matched, e.g. "back"; empty if none
    MOOSE_MATCH      the saved gesture it matched, e.g. "D R UL"; empty if none
    MOOSE_DISTANCE   strokes off from that match, "0" if exact; empty if none
    MOOSE_SOURCE     what it was drawn with: "mouse" or "touchpad"

For example:

    #!/bin/sh
    case "$MOOSE_NAME" in
      back) xdotool key alt+Left ;;
      "")   notify-send "moose: no match for $MOOSE_GESTURE" ;;
    esac
"""
import logging
import os
import subprocess
from pathlib import Path

log = logging.getLogger(__name__)


class HookError(Exception):
    """The hook script cannot be used."""


class Hook:
    def __init__(self, path: Path):
        """Raises HookError unless path is an absolute path to an executable file."""
        if not path.is_absolute():
            raise HookError(f"hook must be an absolute path, got {path}")
        if not path.is_file() or not os.access(path, os.X_OK):
            raise HookError(f"hook {path} is not an executable file")
        self.path = path

    def run(self, gesture, match, source):
        """Start the script for gesture, its match (None if unmatched) and the
        source it was drawn with; don't wait."""
        env = {
            **os.environ,
            "MOOSE_GESTURE": str(gesture),
            "MOOSE_NAME": match.binding.name if match else "",
            "MOOSE_MATCH": str(match.binding.gesture) if match else "",
            "MOOSE_DISTANCE": str(match.distance) if match else "",
            "MOOSE_SOURCE": source,
        }
        # Start it from a short-lived child, so the script is handed to init,
        # which reaps it when it ends. The child exits at once with 0, or with
        # the errno of a failed start.
        try:
            pid = os.fork()
        except OSError as err:
            log.warning("cannot run hook %s: %s", self.path, err)
            return
        if pid == 0:
            code = 0
            try:
                subprocess.Popen(
                    [self.path], env=env, stdin=subprocess.DEVNULL, start_new_session=True,
                )
            except OSError as err:
                code = err.errno or 1
            os._exit(code)
        _, status = os.waitpid(pid, 0)
        code = os.waitstatus_to_exitcode(status)
        if code != 0:
            log.warning("cannot run hook %s: %s", self.path, os.strerror(code))
