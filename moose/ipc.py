"""How the recorder gets a gesture from the listener, over a Unix socket.

Only the listener touches the mice. A recorder connects to the listener's
socket; connecting is the request. The listener sends the next gesture drawn
to that recorder instead of matching it, then closes the connection.

Messages are JSON objects, one per line, each with a "type":

    {"type": "gesture", "gesture": "D R UL"}
    {"type": "busy"}    another recorder is already waiting

New message types or fields can be added without breaking either side.
"""
import contextlib
import errno
import json
import logging
import os
import selectors
import socket

from moose.gesture import Gesture

log = logging.getLogger(__name__)


class ListenerUnavailable(Exception):
    """No listener is running, or it stopped before sending a gesture."""


class ListenerBusy(Exception):
    """Another recorder is already waiting for a gesture."""


class AlreadyRunning(Exception):
    """Another listener is serving the socket."""


def _encode(message):
    return (json.dumps(message) + "\n").encode()


# --- listener side ---------------------------------------------------------


class RecorderServer:
    """The listener's end of the socket.

    Registers itself, and any recorder connection, with the given selector.
    Each registration's data is a zero-argument callable to run when that
    socket is readable, so the listener's loop just calls key.data().
    """

    def __init__(self, socket_path, selector: selectors.BaseSelector):
        self.socket_path = socket_path
        self.selector = selector
        self._client = None  # the waiting recorder's connection, if any
        self._sock = _bind(socket_path)
        selector.register(self._sock, selectors.EVENT_READ, self._accept)
        log.info("waiting for recorders on %s", socket_path)

    @property
    def waiting(self):
        """True while a recorder is waiting for a gesture."""
        return self._client is not None

    def send(self, gesture: Gesture):
        """Give gesture to the waiting recorder and end its connection."""
        try:
            self._client.sendall(_encode({"type": "gesture", "gesture": str(gesture)}))
            log.info("sent %r to recorder", str(gesture))
        except OSError as err:
            log.warning("recorder went away before its gesture could be sent: %s", err)
        self._drop_client()

    def close(self):
        self._drop_client()
        with contextlib.suppress(KeyError, ValueError):
            self.selector.unregister(self._sock)
        self._sock.close()
        with contextlib.suppress(FileNotFoundError):
            os.unlink(self.socket_path)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def _accept(self):
        conn, _ = self._sock.accept()
        if self.waiting:
            log.info("refused a second recorder: one is already waiting")
            with contextlib.suppress(OSError):
                conn.sendall(_encode({"type": "busy"}))
            conn.close()
            return
        self._client = conn
        self.selector.register(conn, selectors.EVENT_READ, self._client_readable)
        log.debug("recorder connected")

    def _client_readable(self):
        # Recorders send nothing, so readable means the recorder hung up.
        try:
            data = self._client.recv(4096)
        except OSError:
            data = b""
        if not data:
            log.debug("recorder disconnected")
            self._drop_client()

    def _drop_client(self):
        if self._client is None:
            return
        with contextlib.suppress(KeyError, ValueError):
            self.selector.unregister(self._client)
        self._client.close()
        self._client = None


def _bind(socket_path):
    """A listening socket at socket_path, replacing a stale one left by a crash."""
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        try:
            sock.bind(str(socket_path))
        except OSError as err:
            if err.errno != errno.EADDRINUSE:
                raise
            if not _is_stale(socket_path):
                raise AlreadyRunning(f"another listener is using {socket_path}") from err
            os.unlink(socket_path)
            sock.bind(str(socket_path))
        os.chmod(socket_path, 0o600)
        sock.listen()
        return sock
    except BaseException:
        sock.close()
        raise


def _is_stale(socket_path):
    """True if socket_path exists but nothing is accepting connections on it."""
    probe = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        probe.connect(str(socket_path))
    except ConnectionRefusedError:
        return True
    except OSError:
        return False
    finally:
        probe.close()
    return False


# --- recorder side ---------------------------------------------------------


def request_gesture(socket_path):
    """Wait for the user to draw a gesture, and return it.

    Blocks until the listener sends one. Raises ListenerUnavailable or
    ListenerBusy.
    """
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        try:
            sock.connect(str(socket_path))
        except (FileNotFoundError, ConnectionRefusedError) as err:
            raise ListenerUnavailable(f"no listener on {socket_path}; is `moose listen` running?") from err
        with sock.makefile("r") as stream:
            line = stream.readline()
    if not line:
        raise ListenerUnavailable("the listener stopped before a gesture was drawn")
    message = json.loads(line)
    kind = message.get("type")
    if kind == "busy":
        raise ListenerBusy("another recorder is already waiting for a gesture")
    if kind == "gesture":
        return Gesture.parse(message["gesture"])
    raise ValueError(f"unexpected message from listener: {message!r}")
