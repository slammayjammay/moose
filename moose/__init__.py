"""Middle-button mouse gestures for Linux (works on Wayland via evdev).

Install with `pip install -e .` from the repository root, then:

    moose listen    grab the mice and react to gestures
    moose record    draw a gesture and save it as a binding

`moose listen` runs ~/.config/moose/on-gesture (or --on-gesture SCRIPT) after
every gesture; see moose.hook for what the script is given.

Terms used throughout the package:

    point     one (x, y) position
    path      every point recorded while the middle button was held
    stroke    one direction, e.g. "UR"
    gesture   an ordered list of strokes, e.g. "D R UL"
    binding   a saved gesture and its name, e.g. "back"
"""
