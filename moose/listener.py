"""The listener: grabs the mice, watches the touchpads, and reacts to every
finished gesture from either.

A mouse hold with no strokes is a plain middle click and is passed on to
apps, except while a recorder is waiting, when it is ignored. A touchpad
swipe with no strokes is ignored: the compositor already saw the touch and
handles taps itself. A gesture goes to the waiting recorder if there is one;
otherwise it is matched against the saved bindings, the result is logged, and
the on-gesture hook, if any, is run.
"""
import functools
import logging
import selectors

from moose import devices, ipc
from moose.hold import HoldTracker
from moose.match import find_match
from moose.recognize import recognize
from moose.store import BindingStore
from moose.swipe import SwipeTracker, counts_per_unit

log = logging.getLogger(__name__)

MOUSE = "mouse"
TOUCHPAD = "touchpad"


class Listener:
    def __init__(self, store: BindingStore, socket_path, hook=None, touchpad_scale=1.0):
        self.store = store
        self.socket_path = socket_path
        self.hook = hook
        self.touchpad_scale = touchpad_scale

    def run(self):
        """Serve until interrupted. Raises ipc.AlreadyRunning or devices.NoDevicesError."""
        with (
            selectors.DefaultSelector() as selector,
            ipc.RecorderServer(self.socket_path, selector) as server,
            devices.open_devices() as (mice, touchpads),
        ):
            self._selector = selector
            self._server = server
            for mouse in mice:
                tracker = HoldTracker(functools.partial(self._on_path, MOUSE, mouse.click))
                selector.register(mouse, selectors.EVENT_READ, functools.partial(
                    self._read, mouse, functools.partial(self._feed_mouse, mouse, tracker),
                ))
            for pad in touchpads:
                tracker = SwipeTracker(
                    functools.partial(self._on_path, TOUCHPAD, None),
                    counts_per_unit(*pad.axes(), self.touchpad_scale),
                    pad.state,
                )
                selector.register(pad, selectors.EVENT_READ, functools.partial(
                    self._read, pad, tracker.feed,
                ))
            self.store.current()  # load now, so file problems show up at startup
            log.info("listening")
            while True:
                for key, _ in selector.select():
                    key.data()

    def _read(self, device, feed):
        """Pass each of a device's waiting events to feed."""
        try:
            for ev in device.read():
                feed(ev)
        except BlockingIOError:
            pass
        except OSError as err:  # unplugged
            log.warning("lost %s (%s): %s", device.path, device.name, err)
            self._selector.unregister(device)
            device.close()

    @staticmethod
    def _feed_mouse(mouse, tracker, ev):
        if tracker.feed(ev):
            mouse.forward(ev)

    def _on_path(self, source, click, path):
        """Handle a finished gesture's path from source. click, if given, is
        what to do instead when the path holds no stroke."""
        gesture = recognize(path)

        if self._server.waiting:
            if gesture:
                self._server.send(gesture)
            else:
                log.debug("ignored a %s gesture without strokes while recording", source)
            return

        if not gesture:
            if click is not None:
                click()
            return

        match = find_match(gesture, self.store.current())
        if match is None:
            log.info("%s: no match for %r", source, str(gesture))
        elif match.exact:
            log.info("%s: matched %s %r (exact)", source, match.binding.name, str(match.binding.gesture))
        else:
            log.info(
                "%s: matched %s %r (%d off, drew %r)",
                source, match.binding.name, str(match.binding.gesture), match.distance, str(gesture),
            )

        if self.hook is not None:
            self.hook.run(gesture, match, source)
