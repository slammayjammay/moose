# Moose

Basic mouse gestures in Linux. Uses
[MooseGesture](https://github.com/asweigart/moosegesture) to classify mouse
movements into a series of cardinal (U,D,L,R) and diagonal (UL,UR,DL,DR)
directions, only applicable while middle mouse button is held.

Save specific movements using `./record` or hand-writing them. Then write a
script to be run when movements are performed, see [Usage](#usage).

## Install

```sh
$ git clone https://github.com/slammayjammay/moose
$ cd moose
$ pip install -e .
$ ./listen
```

## Usage

Run `./listen` to begin movement detection, draw a shape, see the output.

Separately run `./record`, draw a shape, save it providing optional name (to be
used later).

For example recording a shape draw up right, down right, left, saving it via
`s triangle` save it to `~/.config/moose/bindings.json`:

```json
{
  "version": 1,
  "bindings": [
    {
      "name": "triangle",
      "gesture": "UR DR L"
    }
  ]
}
```

## Actions

Write a script that's called for every mouse movement regardless of whether it
matches a recording, `~/.config/moose/on-gesture`. Env vars are set for each
call:

- `MOOSE_SOURCE`: what input drew the shape: `mouse` or `touchpad`
- `MOOSE_GESTURE`: the movement drawn
- `MOOSE_MATCH`: the recording it matched if any, otherwise empty
- `MOOSE_NAME`: the name of the recording it matched if any, otherwise empty
- `MOOSE_DISTANCE`: how close the match is to the recording. "0" is exact, "1"
  means the drawn shape is one edit away from the recording.

```sh
#!/bin/bash

if [[ "$MOOSE_NAME" == "triangle" ]]; then
    echo triangle > ~/triangle
fi
```
