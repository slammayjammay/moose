"""The recorder: asks the listener for a gesture and offers to save it.

At the prompt, `s` or `save` saves the gesture as "unnamed"; `s NAME` or
`save NAME` saves it as NAME. `r`/`retry` draws again, `q`/`quit` quits.
"""
from moose import ipc
from moose.binding import DEFAULT_NAME, Binding
from moose.store import BindingsFileError, BindingStore

COMMANDS = {"s": "save", "save": "save", "r": "retry", "retry": "retry", "q": "quit", "quit": "quit"}
PROMPT = "[s]ave [NAME], [r]etry, [q]uit: "


def run(store: BindingStore, socket_path):
    """Record until the user saves or quits. Returns an exit status."""
    while True:
        print("Draw a gesture: hold the middle button, or swipe with three fingers (Ctrl+C to quit)...")
        try:
            gesture = ipc.request_gesture(socket_path)
        except (ipc.ListenerUnavailable, ipc.ListenerBusy) as err:
            print(f"error: {err}")
            return 1

        print(f"Recorded: {gesture}")
        binding = None
        while binding is None:
            choice, name = _ask()
            if choice != "save":
                break
            try:
                binding = Binding(name or DEFAULT_NAME, gesture)
            except ValueError as err:
                print(f"error: {err}")

        if choice == "save":
            try:
                store.add(binding)
            except (BindingsFileError, OSError) as err:
                print(f"error: not saved: {err}")
                return 1
            print(f"Saved {binding.name!r} to {store.path}")
            return 0
        if choice == "quit":
            return 0


def _ask():
    """Prompt until the user gives a command. Returns (command, rest of the line).

    The command is the text before the first space; the rest is after it.
    End of input counts as quit.
    """
    while True:
        try:
            answer = input(PROMPT).strip()
        except EOFError:
            print()
            return "quit", ""
        word, _, rest = answer.partition(" ")
        command = COMMANDS.get(word.lower())
        if command is not None:
            return command, rest
