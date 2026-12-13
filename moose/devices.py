"""The evdev side: finding mice, grabbing them, forwarding their events.

Each grabbed mouse gets a virtual twin. Once grabbed, apps see only what is
written to the twin, so events can be held back or replaced.
"""
import contextlib
import logging

import evdev
from evdev import ecodes as e

log = logging.getLogger(__name__)


class NoMiceError(Exception):
    pass


class Mouse:
    """A grabbed physical mouse and the virtual device that forwards its events.

    Usable with selectors: it has fileno().
    """

    def __init__(self, device: evdev.InputDevice):
        self.device = device
        self.passthrough = evdev.UInput.from_device(device, name=f"{device.name} (moose)")
        try:
            device.grab()
        except OSError:
            self.passthrough.close()
            raise

    @property
    def name(self):
        return self.device.name

    @property
    def path(self):
        return self.device.path

    def fileno(self):
        return self.device.fd

    def read(self):
        """The events waiting on the device. Raises BlockingIOError if there are none."""
        return self.device.read()

    def forward(self, ev):
        """Pass one event on to apps."""
        self.passthrough.write_event(ev)

    def click(self, button=e.BTN_MIDDLE):
        """Send apps a full press and release of button."""
        for value in (1, 0):
            self.passthrough.write(e.EV_KEY, button, value)
            self.passthrough.syn()

    def close(self):
        """Release the mouse back to apps. Safe to call more than once, and after unplugging."""
        with contextlib.suppress(OSError):
            self.device.ungrab()
        with contextlib.suppress(OSError):
            self.device.close()
        with contextlib.suppress(OSError):
            self.passthrough.close()


def find_mice():
    """Every input device with a middle button and relative motion."""
    found = []
    for path in evdev.list_devices():
        dev = evdev.InputDevice(path)
        caps = dev.capabilities()
        if e.BTN_MIDDLE in caps.get(e.EV_KEY, []) and e.REL_X in caps.get(e.EV_REL, []):
            found.append(dev)
        else:
            dev.close()
    return found


@contextlib.contextmanager
def grab_mice():
    """Grab every mouse for the duration of the with block, and always release them.

    Yields a list of Mouse. Raises NoMiceError if there are none.
    """
    devices = find_mice()
    if not devices:
        raise NoMiceError("no mouse found; usually permissions: are you in the 'input' group?")
    with contextlib.ExitStack() as stack:
        for dev in devices:  # closed even if grabbing a later one fails
            stack.callback(dev.close)
        mice = []
        for dev in devices:
            mouse = Mouse(dev)
            stack.callback(mouse.close)
            mice.append(mouse)
            log.info("grabbed %s: %s", mouse.path, mouse.name)
        yield mice
