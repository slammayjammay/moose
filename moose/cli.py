"""Command-line entry point: `python -m moose listen|record`."""
import argparse
import logging
import logging.handlers
import math
import signal
import sys
from pathlib import Path

from moose import paths

LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"
LOG_MAX_BYTES = 1_000_000
LOG_BACKUPS = 3


def main(argv=None):
    args = _parser().parse_args(argv)
    try:
        return args.command(args)
    except KeyboardInterrupt:
        print(file=sys.stderr)
        return 130


def _parser():
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument(
        "--bindings", type=Path, default=paths.bindings_file(),
        help="saved bindings file (default: %(default)s)",
    )
    shared.add_argument(
        "--socket", type=Path, default=paths.socket_file(),
        help="socket the recorder and listener talk over (default: %(default)s)",
    )
    shared.add_argument("-v", "--verbose", action="store_true", help="log debug detail")

    parser = argparse.ArgumentParser(prog="moose", description="Mouse and touchpad gestures.")
    commands = parser.add_subparsers(title="commands", required=True, metavar="COMMAND")

    listen = commands.add_parser(
        "listen", parents=[shared], help="watch the mice and touchpads and react to gestures",
    )
    listen.add_argument(
        "--log-file", type=Path, default=paths.log_file(),
        help="also log here, rotated at 1 MB (default: %(default)s)",
    )
    listen.add_argument(
        "--on-gesture", type=_absolute_path, metavar="SCRIPT",
        help="absolute path of a script to run after every gesture, given it in "
             "MOOSE_GESTURE, MOOSE_NAME, MOOSE_MATCH, MOOSE_DISTANCE and MOOSE_SOURCE "
             f"(default: {paths.hook_file()}, if it exists)",
    )
    listen.add_argument(
        "--touchpad-scale", type=_positive_number, default=1.0, metavar="FACTOR",
        help="touchpad sensitivity: 2 draws a gesture with half the finger travel, "
             "0.5 needs twice as much (default: %(default)s)",
    )
    listen.set_defaults(command=_listen)

    record = commands.add_parser(
        "record", parents=[shared], help="draw a gesture and save it as a binding",
    )
    record.set_defaults(command=_record)
    return parser


def _absolute_path(text):
    path = Path(text)
    if not path.is_absolute():
        raise argparse.ArgumentTypeError(f"must be an absolute path, got {text!r}")
    return path


def _positive_number(text):
    try:
        value = float(text)
    except ValueError:
        value = 0
    if not (value > 0 and math.isfinite(value)):
        raise argparse.ArgumentTypeError(f"must be a number above 0, got {text!r}")
    return value


def _setup_logging(verbose, log_file=None, quiet=False):
    """Log to stderr, and to log_file if given. quiet shows only warnings on stderr."""
    level = logging.DEBUG if verbose else logging.INFO
    stderr = logging.StreamHandler()
    stderr.setLevel(logging.WARNING if quiet and not verbose else level)
    handlers = [stderr]
    if log_file is not None:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.handlers.RotatingFileHandler(
            log_file, maxBytes=LOG_MAX_BYTES, backupCount=LOG_BACKUPS,
        ))
    logging.basicConfig(level=level, format=LOG_FORMAT, handlers=handlers)


def _listen(args):
    _setup_logging(args.verbose, args.log_file)
    # Imported here so `record` works without evdev installed.
    from moose import devices, ipc
    from moose.hook import Hook, HookError
    from moose.listener import Listener
    from moose.store import BindingStore

    log = logging.getLogger("moose")
    hook_path = args.on_gesture
    if hook_path is None and paths.hook_file().exists():
        hook_path = paths.hook_file()
    try:
        hook = Hook(hook_path) if hook_path is not None else None
    except HookError as err:
        log.error("%s", err)
        return 1
    if hook is not None:
        log.info("running %s after every gesture", hook.path)

    # Turn `kill` into a normal exit, so the devices are released and the socket removed.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
        Listener(BindingStore(args.bindings), args.socket, hook, args.touchpad_scale).run()
    except (ipc.AlreadyRunning, devices.NoDevicesError) as err:
        log.error("%s", err)
        return 1
    except KeyboardInterrupt:
        log.info("stopped")
        return 0


def _record(args):
    _setup_logging(args.verbose, quiet=True)
    from moose import recorder
    from moose.store import BindingStore

    return recorder.run(BindingStore(args.bindings), args.socket)
