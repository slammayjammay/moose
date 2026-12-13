"""Reading and writing the bindings file.

The file is JSON:

    {"version": 1, "bindings": [{"name": "back", "gesture": "D R UL"}, ...]}

Writes replace the file atomically (write a temp file, then rename), so a
reader never sees a half-written file.
"""
import json
import logging
import os
import tempfile
from pathlib import Path

from moose.binding import Binding

FORMAT_VERSION = 1

log = logging.getLogger(__name__)


class BindingsFileError(Exception):
    """The bindings file exists but cannot be read or understood."""


def read_bindings(path: Path):
    """All bindings in path. A missing file means no bindings.

    Raises BindingsFileError if the file is unreadable or malformed.
    """
    try:
        text = path.read_text()
    except FileNotFoundError:
        return []
    except OSError as err:
        raise BindingsFileError(f"cannot read {path}: {err}") from err
    try:
        data = json.loads(text)
        if not isinstance(data, dict) or not isinstance(data.get("bindings"), list):
            raise ValueError('expected an object with a "bindings" list')
        version = data.get("version")
        if version != FORMAT_VERSION:
            raise ValueError(f"unsupported version {version!r}, expected {FORMAT_VERSION}")
        return [Binding.from_dict(entry) for entry in data["bindings"]]
    except ValueError as err:  # json.JSONDecodeError is a ValueError too
        raise BindingsFileError(f"{path} is malformed: {err}") from err


def write_bindings(path: Path, bindings):
    """Replace path with the given bindings, atomically."""
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {"version": FORMAT_VERSION, "bindings": [b.to_dict() for b in bindings]}
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(data, f, indent=2)
            f.write("\n")
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise


class BindingStore:
    """The bindings file at path, re-read whenever it changes on disk."""

    def __init__(self, path: Path):
        self.path = path
        self._bindings = []
        self._stamp = object()  # never equal to a real stamp: forces the first load

    def current(self):
        """The bindings as they are on disk now.

        Reloads if the file changed since the last call. If the file has
        become unreadable, logs the error and keeps the last good bindings.
        """
        stamp = self._file_stamp()
        if stamp != self._stamp:
            self._stamp = stamp
            try:
                self._bindings = read_bindings(self.path)
                log.info("loaded %d binding(s) from %s", len(self._bindings), self.path)
            except BindingsFileError as err:
                log.error("%s; keeping the %d binding(s) loaded before", err, len(self._bindings))
        return self._bindings

    def add(self, binding: Binding):
        """Append binding to the file. Refuses to touch a malformed file."""
        write_bindings(self.path, [*read_bindings(self.path), binding])

    def _file_stamp(self):
        """Changes whenever the file is written or replaced; None if it doesn't exist."""
        try:
            st = self.path.stat()
        except FileNotFoundError:
            return None
        return (st.st_ino, st.st_mtime_ns, st.st_size)
