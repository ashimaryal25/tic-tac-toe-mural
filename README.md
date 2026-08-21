# Camera-Guided Wall-Plotter Tic-Tac-Toe

A physical Tic-Tac-Toe game played between a person and a wall-mounted drawing robot.

The human starts each game as **X**, and the plotter responds as **O**. A camera detects the human's move, a Minimax opponent chooses a response, and an ESP32-controlled wall plotter draws the O. After drawing, the camera checks that the O actually appeared in the intended cell before the game continues.

![Wall-Plotter Tic-Tac-Toe demo](assets/demo.gif)

## How it works

```mermaid
flowchart LR
    Player["Player draws X"] --> Camera["Camera captures board"]
    Camera --> Vision["OpenCV validates move"]
    Vision --> Game["Game engine + Minimax"]
    Game --> Commands["Plotter path generation"]
    Commands --> ESP["ESP32 Mural firmware"]
    ESP --> Plotter["Plotter draws O"]
    Plotter --> Verify["Camera verifies O"]
    Verify --> Player
```

A complete turn:

1. The camera waits for the scene to become still.
2. Several frames are captured instead of trusting one image.
3. The board is located and warped into a top-down square.
4. The software checks that exactly one valid X appeared in an empty cell.
5. The game engine records the move and Minimax chooses the response.
6. The O is converted into physical plotter coordinates.
7. The command batch is uploaded to the ESP32 and checked before execution.
8. The plotter draws the O and returns to its park position.
9. The camera checks that an O is visible in the commanded cell.
10. Only after verification does the next human turn begin.

If the camera is uncertain, the plotter does not guess. It waits or stops, because an incorrect move drawn in ink cannot be undone automatically.

The camera reports a candidate move. The game engine decides whether that move is legal. The camera does not get to invent the logical board.

## Computer vision

The vision pipeline lives in [`app/vision/`](app/vision/).

### Board localisation

At the start of each new game, the application searches the full camera frame for the Tic-Tac-Toe grid. It does not depend on a permanently hard-coded camera crop. The detected grid is transformed into a canonical top-down square so the rest of the system can work with consistent 3×3 cell coordinates.

The camera can be repositioned between games if:

- the complete grid remains visible
- the grid has enough contrast against the board
- perspective distortion is not extreme
- the view is clear enough for the internal grid lines to be found

During an active game, the detected corners are retained so every turn uses consistent cell boundaries. Before cached geometry is trusted, the system checks that the grid still appears at the expected thirds of the transformed image. If the camera or board moves and the saved geometry no longer matches, the frame is rejected instead of being read with the wrong cell boundaries.

Automatic mid-game relocalisation is planned but is not implemented yet.

### Reading a human move

The human always plays X. The plotter always plays O. The game engine already knows every move it has accepted and every O the plotter has commanded, so the camera looks for exactly one new X in a cell the engine considers empty.

A human move is accepted only when:

- the camera view is stable
- the board geometry is valid
- multiple frames agree
- exactly one previously empty cell contains a new X
- the resulting board is a legal continuation of the stored game

Multiple changed cells, an obscured board, or an ambiguous mark are rejected.

### Verifying the robot

After the plotter draws an O, the camera does a separate visual check of the commanded cell. The game continues only if the expected O is confirmed. A missing mark, wrong mark, unstable localisation, or camera failure stops the loop instead of silently corrupting the board.

That check can catch the pen failing to touch, a faint or incomplete O, the plotter drawing in the wrong cell, the board or camera moving during the drawing, or the camera losing a reliable view of the grid. Diagnostic images and detection data are saved when useful.

## Game engine

The game engine maintains the board independently of the camera and plotter. The human takes the first turn as X. Minimax searches the remaining legal moves and selects an optimal O, so the robot will either win or force a draw.

## Plotter control

The laptop communicates with the ESP32 through the Mural HTTP API. For each drawing batch it:

1. waits for the firmware to report that it is ready
2. uploads the generated command file
3. downloads it again and checks that the contents match
4. starts a new identified run
5. polls the run state until the drawing finishes
6. confirms that the plotter has returned to its known park position

The drawing commands contain pen-up, pen-down, and coordinate movements understood by the Mural firmware.

### Run tracking

The firmware exposes a boot ID, run ID, run status, drawing progress, active phase, and whether it is ready for another upload. Those values let the application distinguish a completed drawing from a reset, interrupted request, stale response, or failed run.

### Reset recovery

A reset between completed batches can be recovered when the gondola was already known to be parked. A reset during movement is different. The motors may stop at an arbitrary physical position while the firmware loses its coordinate state. In that situation the application refuses to guess where the gondola is. It has to be physically returned to park before the game is launched again.

### Plotter discovery

The launcher first checks `mural.local`. If mDNS is stale or unavailable, it scans the laptop hotspot for a device exposing the expected Mural API. It starts only when it can identify one valid plotter.

A numeric address can also be supplied:

```powershell
python app/play.py --parked --existing --plotter-url 192.168.137.13
```

## Firmware changes for continuous gameplay

The firmware in this repository is based on [nikivanov/mural](https://github.com/nikivanov/mural). The original drawing lifecycle was designed for one-off jobs, not an interactive game.

### Original Mural behaviour

After an uploaded command file finished, the original runner completed the drawing, returned the gondola home, and called `ESP.restart()`. That restart reset the runner's internal state, but it also rebooted the ESP32 after every batch.

Tic-Tac-Toe cannot use that lifecycle. Drawing the grid and each individual O requires a separate command batch. Restarting after every batch would repeatedly lose volatile calibration and interrupt the game loop.

### Continuous multi-batch drawing

Completing a batch no longer restarts the ESP32. At the end of a drawing, the modified firmware:

1. raises the pen
2. moves the gondola to the configured park position
3. closes the command file
4. marks the run as completed
5. keeps the ESP32 and HTTP server running
6. waits for the next upload

The Python application can therefore upload and execute the grid, multiple O moves, and any end-of-game drawing as separate batches during one continuous session.

### Game-integration API

`/getState` is extended with the fields needed to control a physical game safely:

- `apiVersion` identifies the expected API contract
- `bootId` changes whenever the ESP32 restarts
- `resetReason` reports the ESP32 reset category
- `runId` identifies each drawing execution
- `runStatus` reports idle, running, completed, aborted, or error
- `progress` reports command-batch completion
- `readyForUpload` indicates whether another batch can be accepted
- `parkX` and `parkY` expose the configured park position

### Validated uploads

The application sends only one drawing batch at a time. It waits for the current drawing to finish and for the camera to verify the O before generating or uploading another move. The firmware also refuses uploads while a drawing is active. An incoming file is stored and checked before it can be executed. An incomplete or malformed upload is discarded.

### Torque-preserving soft stop

`/stop` halts an active batch without casually disabling the motors that support the suspended gondola. A soft stop:

- halts the current movement
- keeps motor holding torque
- raises the pen
- cleans up the active tasks
- marks the run as aborted

A software stop is not the same as physically removing power.

The upstream Mural firmware is licensed under CC BY-NC 4.0. Its licence is included in [`firmware/LICENSE.md`](firmware/LICENSE.md).

## Hardware

- an ESP32
- two stepper motors
- two TMC2209 stepper drivers
- a pen-lifting servo
- a vertically suspended gondola
- a laptop running the Python application
- a webcam facing the board
- a wall-mounted drawing surface

## Installation

Python 3.10 or newer is recommended.

```powershell
git clone https://github.com/ashimaryal25-ops/tic-tac-toe-mural.git
cd tic-tac-toe-mural
python -m pip install -r requirements.txt
```

The Python application uses OpenCV for image processing, NumPy for image and geometry operations, and Requests for communication with the ESP32.

## Running the physical game

Do not run the physical launcher unless the plotter is powered, supported, calibrated, and safe to move. `--parked` is an assertion that the gondola is physically at the configured park position right now.

To draw a new grid before starting:

```powershell
python app/play.py --parked
```

To use a permanent grid or a grid already on the board:

```powershell
python app/play.py --parked --existing
```

Useful options:

```text
--camera INDEX          Select the board camera; the default is 1
--plotter-url URL       Use a specific ESP32 address instead of discovery
--existing              Keep the existing grid
--parked                Assert that the gondola is currently at park
```

## Demo installation calibration

These values belong to the installation shown in the demo. They are not universal plotter settings. Measure and calibrate another machine before commanding it to move.

| Setting | Demo installation |
|---|---:|
| Top distance | 1300 mm |
| Board size | 300 mm |
| Board X position | 240 mm |
| Board Y position | 70 mm |
| Command height | 550 mm |
| Park position | 390, 530 |
| Pen-down angle | 50° |

A different frame, motor spacing, belt arrangement, board position, gondola, marker, or servo may require different values. Before using another installation: measure its geometry, complete firmware calibration, pick a safe park position, test movement with the pen raised, verify that requested coordinates match real movement, calibrate pen-up and pen-down angles, and test a small drawing before starting a game.

## Exhibition setup

For repeated public games, the grid can be made permanent using tape, vinyl, paint, or another flat, camera-visible material. Start with `--existing` so the plotter draws only its Os.

The grid should be flat, high-contrast, large enough for visitors, and inside the plotter's calibrated drawing area. The camera may be repositioned between games because the application localises the board again when a new game starts. During an active game, avoid moving the camera or board. The current version rejects invalid saved geometry but does not yet automatically localise again and resume the same game.

After a game, all Xs and Os must be erased before the next player begins.

Suggested exhibition sign:

> **Game over!**
>
> Please erase all Xs and Os inside the grid before starting the next game.
>
> Do not erase, cover, or move the grid.

Automatic clean-board detection and automatic next-game startup are planned. The current application handles one game per launch.

## Safety

This is a vertically suspended drawing machine. The motors provide the holding torque that keeps the gondola in position.

- Never casually disable or de-energise the motors while the gondola is suspended.
- Support the gondola before removing power.
- Disconnect wall power before touching a driver, motor cable, or other wiring.
- Never connect or disconnect a stepper motor while its driver is powered.
- Keep hands and loose clothing away while the machine is moving.
- Use a software stop to halt motion while preserving motor torque.
- Use the physical power switch for a true emergency power cut.
- After manual jogging, always stop both motors.
- Do not use `--parked` unless the gondola is physically at the configured park coordinate.
- Supervise the machine whenever members of the public can approach it.

The application fails closed when it cannot prove the plotter's position or execution state, but software is not a substitute for physical supervision.

## Testing

```powershell
python -m unittest discover -s tests -v
```

The test suite does not contact the camera, ESP32, or physical plotter.

```powershell
python -m unittest tests.test_vision
python -m unittest tests.test_game_loop
```

## Repository structure

```text
app/
├── main.py             Production application entry point
├── play.py             Physical-game launcher
├── game_runner.py      Turn lifecycle and recovery orchestration
├── game.py             Tic-Tac-Toe rules
├── minmax.py           Optimal AI opponent
├── engine.py           Game and drawing integration
├── commands.py         Plotter command generation
├── mural_client.py     ESP32 discovery and HTTP control
├── cv_runtime.py       Camera retry and verification policy
├── tracker_state.py    Persistent board and CV state
└── vision/
    ├── camera.py       Camera startup and stable frame capture
    ├── localization.py Board detection and perspective correction
    ├── classify.py     Cell and mark classification
    ├── readers.py      Multi-frame board and move readers
    └── warp.py         Perspective-warp helpers

firmware/               Modified ESP32 wall-plotter firmware
prototypes/terminal/    Original terminal-controlled prototype
prototypes/simulator/   Browser plotter-path simulator
tests/                  Vision and integrated-loop tests
assets/                 README media
```

## Project status

The complete physical loop has been demonstrated: the camera localises the board, a human X is detected, Minimax selects an O, the command batch reaches the ESP32, the plotter draws the O, the camera verifies the result, and the plotter returns to park.

The core game works. Remaining work is for smoother public use:

- wait for a clean board after a game before allowing the next one
- start the next game without restarting the application
- mid-game relocalisation if the camera or board moves
- clearer visitor guidance for drawing and erasing
- longer-duration testing of camera, Wi-Fi, firmware, and mechanics
- more consistent pen contact and O shape across the board
