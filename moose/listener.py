"""The listener: grabs the mice and reacts to every finished hold.

A hold with no strokes is a plain middle click and is passed on to apps,
except while a recorder is waiting, when it is ignored. A gesture goes to the
waiting recorder if there is one; otherwise it is matched against the saved
bindings, the result is logged, and the on-gesture hook, if any, is run.
"""
import functools
import logging
import selectors

from moose import devices, ipc
from moose.hold import HoldTracker
from moose.match import find_match
from moose.recognize import recognize
from moose.store import BindingStore

log = logging.getLogger(__name__)


class Listener:
    def __init__(self, store: BindingStore, socket_path, hook=None):
        self.store = store
        self.socket_path = socket_path
        self.hook = hook

    def run(self):
        """Serve until interrupted. Raises ipc.AlreadyRunning or devices.NoMiceError."""
        with (
            selectors.DefaultSelector() as selector,
            ipc.RecorderServer(self.socket_path, selector) as server,
            devices.grab_mice() as mice,
        ):
            self._selector = selector
            self._server = server
            for mouse in mice:
                tracker = HoldTracker(functools.partial(self._on_release, mouse))
                selector.register(mouse, selectors.EVENT_READ, functools.partial(self._read, mouse, tracker))
            self.store.current()  # load now, so file problems show up at startup
            log.info("listening")
            while True:
                for key, _ in selector.select():
                    key.data()

    def _read(self, mouse, tracker):
        """Feed a mouse's waiting events through its tracker, forwarding what it allows."""
        try:
            for ev in mouse.read():
                if tracker.feed(ev):
                    mouse.forward(ev)
        except BlockingIOError:
            pass
        except OSError as err:  # unplugged
            log.warning("lost %s (%s): %s", mouse.path, mouse.name, err)
            self._selector.unregister(mouse)
            mouse.close()

    def _on_release(self, mouse, path):
        gesture = recognize(path)

        if self._server.waiting:
            if gesture:
                self._server.send(gesture)
            else:
                log.debug("ignored a click while recording")
            return

        if not gesture:
            mouse.click()
            return

        match = find_match(gesture, self.store.current())
        if match is None:
            log.info("no match for %r", str(gesture))
        elif match.exact:
            log.info("matched %s %r (exact)", match.binding.name, str(match.binding.gesture))
        else:
            log.info(
                "matched %s %r (%d off, drew %r)",
                match.binding.name, str(match.binding.gesture), match.distance, str(gesture),
            )

        if self.hook is not None:
            self.hook.run(gesture, match)
