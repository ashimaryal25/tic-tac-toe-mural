# Camera-Guided Wall-Plotter Tic-Tac-Toe

A physical Tic-Tac-Toe game between a person and a wall-mounted drawing robot.

The human plays **X**. A camera finds the new mark, Minimax picks an **O**, and an ESP32 wall plotter draws it. After drawing, the camera checks that the O actually landed in the commanded cell before the next turn starts.

![Wall-Plotter Tic-Tac-Toe demo](assets/demo.gif)

## Loop

```text
player draws X → camera → OpenCV → Minimax → plotter commands → ESP32 → camera verifies O
```

1. Wait for the scene to go still, then take several frames.
2. Find the board, warp it top-down, and accept exactly one new X in an empty cell.
3. Record the move, pick an O, convert it to plotter coordinates.
4. Upload the batch to the ESP32, verify the file, run it, wait for park.
5. Confirm an O is visible in that cell. If the camera is unsure, stop. Ink cannot be undone.

The camera reports a candidate. The game engine owns the board.

## Vision

Code: [`app/vision/`](app/vision/).

A new game searches the full frame for the grid and warps it to a 3×3. During a game, cached corners are reused only if the thirds still line up. If the camera or board moved, the frame is rejected. Mid-game relocalisation is not implemented yet.

A human move is accepted only when the view is stable, several frames agree, exactly one empty cell has a new X, and the engine says the move is legal.

## Plotter control

The laptop talks to the ESP32 over the Mural HTTP API: wait until ready, upload the batch, download it again to check the bytes, start a run, poll until it finishes, confirm park.

Discovery tries `mural.local`, then scans the laptop hotspot. You can also pass an address:

```powershell
python app/play.py --parked --existing --plotter-url 192.168.137.13
```

If the ESP32 resets while parked, the app can continue. If it resets while moving, the gondola position is unknown and the game stops until someone parks it by hand.

## Firmware

Based on [nikivanov/mural](https://github.com/nikivanov/mural). Upstream finished a drawing, went home, and called `ESP.restart()`. That is fine for one-off jobs. Tic-Tac-Toe needs the grid plus each O as separate batches in one session, so a restart after every batch would drop calibration.

This firmware instead raises the pen, parks, marks the run complete, and stays up for the next upload. `/getState` adds `bootId`, `runId`, `runStatus`, `progress`, and `readyForUpload` so the laptop can tell a finished run from a reboot. Uploads are refused while a drawing is active. `/stop` halts motion but keeps motor holding torque.

Upstream Mural is CC BY-NC 4.0. See [`firmware/LICENSE.md`](firmware/LICENSE.md).

## Hardware

ESP32, two steppers + TMC2209s, pen servo, suspended gondola, laptop, webcam, wall board.

## Run

```powershell
git clone https://github.com/ashimaryal25-ops/tic-tac-toe-mural.git
cd tic-tac-toe-mural
python -m pip install -r requirements.txt
```

Do not launch this unless the plotter is powered, supported, calibrated, and safe to move. `--parked` means the gondola is physically at park right now.

```powershell
python app/play.py --parked              # draw a new grid first
python app/play.py --parked --existing   # keep the grid already on the board
```

`--camera INDEX` selects the webcam (default `1`).

Demo-install numbers (measure your own machine; do not copy these blindly):

| Setting | Demo |
|---|---:|
| Top distance | 1300 mm |
| Board | 300 mm at 240, 70 |
| Command height | 550 mm |
| Park | 390, 530 |
| Pen-down | 50° |

For public play, make the grid permanent and start with `--existing`. Erase marks between games. One game per launch; auto next-game is not built yet.

## Safety

This gondola hangs from motors. Do not drop holding torque unless you are supporting it. Disconnect wall power before touching wiring. Never plug or unplug a stepper while its driver is powered. Use `/stop` to halt with torque; use the power switch for a real cut. Supervise it around people.

## Tests

```powershell
python -m unittest discover -s tests -v
```

No camera, ESP32, or plotter. `tests.test_vision` and `tests.test_game_loop` can be run on their own.

## Layout

```text
app/            game loop, vision, Minimax, Mural client
firmware/       continuous-batch ESP32 firmware
prototypes/     terminal + browser path simulator
tests/
```

The physical loop has been run end to end. Left: wait for a clean board, start the next game without relaunching, relocalise mid-game if the camera moves.
