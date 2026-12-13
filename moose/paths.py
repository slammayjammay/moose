"""Default file locations, following the XDG base directory spec.

Both commands take their defaults from here, so they always agree.
"""
import os
import tempfile
from pathlib import Path

APP = "moose"


def _xdg_dir(var, fallback):
    """The directory named by $var if it is set to an absolute path, else fallback."""
    value = os.environ.get(var, "")
    return Path(value) if os.path.isabs(value) else fallback


def bindings_file():
    """Where saved bindings live: $XDG_CONFIG_HOME/moose/bindings.json."""
    return _xdg_dir("XDG_CONFIG_HOME", Path.home() / ".config") / APP / "bindings.json"


def hook_file():
    """The on-gesture hook, used if it exists: $XDG_CONFIG_HOME/moose/on-gesture."""
    return _xdg_dir("XDG_CONFIG_HOME", Path.home() / ".config") / APP / "on-gesture"


def log_file():
    """Where the listener logs: $XDG_STATE_HOME/moose/moose.log."""
    return _xdg_dir("XDG_STATE_HOME", Path.home() / ".local" / "state") / APP / "moose.log"


def socket_file():
    """Where the listener waits for recorders: $XDG_RUNTIME_DIR/moose.sock.

    $XDG_RUNTIME_DIR is private to the user. Without it, fall back to a
    per-user name in the temp directory.
    """
    runtime = os.environ.get("XDG_RUNTIME_DIR", "")
    if os.path.isabs(runtime):
        return Path(runtime) / f"{APP}.sock"
    return Path(tempfile.gettempdir()) / f"{APP}-{os.getuid()}.sock"
