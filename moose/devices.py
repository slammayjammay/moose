"""The evdev side: finding mice and touchpads, and reading their events.

Each mouse is grabbed and gets a virtual twin. Once grabbed, apps see only
what is written to the twin, so events can be held back or replaced.

Touchpads are only read, never grabbed: the compositor keeps getting every
event, so the pointer, scrolling and taps work as before. Keeping the
compositor's own three-finger gestures from also reacting to a swipe is up
to the compositor (on KDE Plasma, kwin-touchpad-filter).
"""
import contextlib
import logging

import evdev
from evdev import ecodes as e

log = logging.getLogger(__name__)


class NoDevicesError(Exception):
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


class Touchpad:
    """A touchpad, read alongside the compositor. Usable with selectors: it has fileno()."""

    def __init__(self, device: evdev.InputDevice):
        self.device = device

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

    def axes(self):
        """The AbsInfo of the x and y finger positions."""
        return self.device.absinfo(e.ABS_MT_POSITION_X), self.device.absinfo(e.ABS_MT_POSITION_Y)

    def state(self):
        """The keys held now, and the slot the next ABS_MT_* events are about."""
        return self.device.active_keys(), self.device.absinfo(e.ABS_MT_SLOT).value

    def close(self):
        """Safe to call more than once, and after unplugging."""
        with contextlib.suppress(OSError):
            self.device.close()


def _is_mouse(dev):
    """A middle button and relative motion."""
    caps = dev.capabilities(absinfo=False)
    return e.BTN_MIDDLE in caps.get(e.EV_KEY, []) and e.REL_X in caps.get(e.EV_REL, [])


def _is_touchpad(dev):
    """Multitouch positions, a three-finger count, and a pointer rather than a screen."""
    caps = dev.capabilities(absinfo=False)
    axes = caps.get(e.EV_ABS, [])
    props = dev.input_props()
    return (
        all(code in axes for code in (e.ABS_MT_SLOT, e.ABS_MT_POSITION_X, e.ABS_MT_POSITION_Y))
        and e.BTN_TOOL_TRIPLETAP in caps.get(e.EV_KEY, [])
        and e.INPUT_PROP_POINTER in props
        and e.INPUT_PROP_DIRECT not in props
    )


def find_devices():
    """Every mouse and every touchpad, as two lists of evdev.InputDevice."""
    mice, touchpads = [], []
    for path in evdev.list_devices():
        dev = evdev.InputDevice(path)
        if _is_touchpad(dev):
            touchpads.append(dev)
        elif _is_mouse(dev):
            mice.append(dev)
        else:
            dev.close()
    return mice, touchpads


@contextlib.contextmanager
def open_devices():
    """Grab every mouse and open every touchpad for the duration of the with
    block, and always release them.

    Yields (list of Mouse, list of Touchpad). Raises NoDevicesError if there
    are neither.
    """
    mice, touchpads = find_devices()
    if not mice and not touchpads:
        raise NoDevicesError(
            "no mouse or touchpad found; usually permissions: are you in the 'input' group?"
        )
    with contextlib.ExitStack() as stack:
        for dev in mice + touchpads:  # closed even if grabbing a later one fails
            stack.callback(dev.close)
        grabbed = []
        for dev in mice:
            mouse = Mouse(dev)
            stack.callback(mouse.close)
            grabbed.append(mouse)
            log.info("grabbed %s: %s", mouse.path, mouse.name)
        pads = []
        for dev in touchpads:
            pad = Touchpad(dev)
            pads.append(pad)
            log.info("watching touchpad %s: %s", pad.path, pad.name)
        yield grabbed, pads
