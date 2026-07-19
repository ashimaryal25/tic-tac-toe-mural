# Wall-Plotter Tic-Tac-Toe

Development stages for an autonomous wall-plotter Tic-Tac-Toe game.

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
- `parse_roi` validates the `--cv-roi x,y,w,h` configuration option.

Run the deterministic CV checks with:

```powershell
python -m pip install -r requirements.txt
```

```powershell
python -m unittest tests.test_vision
```

No physical plotter, camera or network is contacted by the tests. The game loop,
plotter client and ESP32 firmware are added in later stages.
