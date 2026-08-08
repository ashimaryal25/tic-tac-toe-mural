# Wall-Plotter Tic-Tac-Toe

Development stages for an autonomous wall-plotter Tic-Tac-Toe game.

## Demo

![Wall-plotter Tic-Tac-Toe demo](assets/demo.gif)

## Prototypes

- [`prototypes/terminal`](prototypes/terminal) — terminal-controlled game with plotter-command previews.
- [`prototypes/simulator`](prototypes/simulator) — terminal-controlled game with browser animation of the generated plotter paths.

## Computer vision

[`app/vision.py`](app/vision.py) is the computer-vision slice used by the physical
camera game. It is a direct transport of the implementation that was developed and
debugged against the real webcam and wall board: the algorithms, thresholds,
function signatures, status strings and return shapes are unchanged. Only code
unreachable from the live camera path was removed: the earlier `analyze_board`
still-image classifier and its helpers, the synthetic board generators, the
standalone CLI, and a few vestigial members left with no caller once those went
(`crop_to_roi`, `BoardReference.reset_reference`). Equivalence with the original
is verified by a side-by-side differential over the preserved camera fixtures.

It is a library, not a command-line tool. The pieces are:

- `locate_board(img)` searches a full camera frame for the four-line grid and
  returns a perspective-normalized top-down warp plus a `located` / `not-found`
  info dict. Localization fails closed — an uncertain frame is never treated as
  a board.
- `BoardReference` establishes and retains validated fixed-camera geometry across
  frames, and exports it (`export_geometry`) so a later run can reuse the same
  corners instead of relocalizing.
- `validate_normalized_grid` confirms cached geometry still puts the grid lines
  at exact thirds before that geometry is trusted.
- `classify_normalized_board` reads `X` / `O` / empty from a canonical board using
  each cell's own median brightness — an absolute state reader, not frame
  differencing.
- `read_board_state`, `read_new_human_move` and `verify_robot_cell` are the
  multi-frame readers: they take a five-frame burst, reject a moving scene, and
  respectively read a complete legal board, accept exactly one new human `X` in an
  engine-empty cell, or verify the robot's `O` in the one commanded cell. None of
  them mutate game state.
- `CameraSession` opens and warms the webcam once (DirectShow, then
  MediaFoundation, then Any), locks exposure/white-balance/focus with readback
  verification, and provides bounded reads until it is closed;
  `capture_camera_frame` is the one-shot convenience wrapper.
- `save_move_diagnostic` persists the frame, its warp and the debug payload for an
  accepted or rejected scan.

Run the deterministic CV checks with:

```powershell
python -m pip install -r requirements.txt
```

```powershell
python -m unittest tests.test_vision
```

## Integrated game loop

The production loop is in [`app/main.py`](app/main.py). It combines the game
engine, the live-camera reader, plotter command generation, state persistence,
and the plotter HTTP client. The integrated application is camera-driven; the
terminal and still-image test paths are intentionally not included.

Use [`app/play.py`](app/play.py) only when the physical plotter and external
camera are deliberately connected and ready. For safe local verification, run:

```powershell
python -m unittest discover -s tests -v
```

No physical plotter, camera or network is contacted by this test suite.

## Firmware

The ESP32 firmware that runs the plotter is in [`firmware/`](firmware). It's
built on [nikivanov/mural](https://github.com/nikivanov/mural), which is
licensed CC BY-NC 4.0 — so that part isn't mine, and the licence is kept in
[`firmware/LICENSE.md`](firmware/LICENSE.md).

What I added on top is the bit the game talks to: the `/getState` fields that
let the app notice when the plotter reboots mid-drawing, plus park handling and
resume calibration so a lost position fails safe instead of guessing. That work
is its own commit if you want to see exactly what changed.

### Physical launch and reset recovery

The production launcher verifies `mural.local` against the Mural `/getState`
API and, when mDNS is stale after a reboot, discovers the plotter's new DHCP
address by scanning the local hotspot. The verified numeric URL is then pinned
for that game process. `--plotter-url http://<current-ip>` remains available as
an explicit override; a bare IP such as `--plotter-url 192.168.137.250` also
works. The launcher uses the full-grid-proven pen-down angle `50`; lower-angle
calibration experiments are not production defaults. It does not send a
calibration line or automatic positioning move.

After any reset, use `--parked` only when the gondola is physically at the known
park coordinate `(390,530)` **right now**. If a reset happened during a draw,
the stopped point is not park and the firmware coordinates are lost; return the
gondola to the known park before launching. Then start a fresh-board game with:

```powershell
python app/play.py --parked
```

To retain a grid already on the wall:

```powershell
python app/play.py --parked --existing
```
