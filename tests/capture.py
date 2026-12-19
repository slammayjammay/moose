"""Save a touchpad's raw events as a trace, for tests/test_swipe.py to replay.

With moose installed (`pip install -e .`) and `moose listen` stopped, from
the repository root:

    python tests/capture.py tests/traces/triangle.jsonl --expect "UR DR L"

then draw on the touchpad and press Ctrl+C. Give --expect once per gesture,
in the order they were drawn; leave it out for a trace that should make none
(a swipe that ought to be abandoned, say). The touchpad is only read, never
grabbed, so the desktop keeps working while capturing.

A trace is JSON lines: a header describing the touchpad and what to expect,
then one [sec, usec, type, code, value] list per event.
"""
import argparse
import json
import sys
from pathlib import Path

from moose import devices


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("trace", type=Path, help="file to write, e.g. tests/traces/NAME.jsonl")
    parser.add_argument(
        "--expect", action="append", default=[], metavar="GESTURE",
        help='a gesture the trace should make, e.g. "UR DR L"; once per gesture',
    )
    parser.add_argument(
        "--touchpad-scale", type=float, default=1.0, metavar="FACTOR",
        help="the --touchpad-scale to replay it with (default: %(default)s)",
    )
    args = parser.parse_args(argv)

    mice, touchpads = devices.find_devices()
    for dev in mice + touchpads[1:]:
        dev.close()
    if not touchpads:
        print("no touchpad found; are you in the 'input' group?", file=sys.stderr)
        return 1
    pad = devices.Touchpad(touchpads[0])
    x, y = pad.axes()
    keys, slot = pad.state()
    header = {
        "device": pad.name,
        "x": [x.min, x.max, x.resolution],
        "y": [y.min, y.max, y.resolution],
        "keys": keys,
        "slot": slot,
        "scale": args.touchpad_scale,
        "expect": args.expect,
    }

    args.trace.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with open(args.trace, "w") as out:
        out.write(json.dumps(header) + "\n")
        print(f"Recording {pad.name}; draw, then press Ctrl+C...", file=sys.stderr)
        try:
            for ev in pad.device.read_loop():
                out.write(json.dumps([ev.sec, ev.usec, ev.type, ev.code, ev.value]) + "\n")
                count += 1
        except KeyboardInterrupt:
            pass
        finally:
            pad.close()
    print(f"\nSaved {count} events to {args.trace}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
