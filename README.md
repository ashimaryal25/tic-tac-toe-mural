# Camera-Guided Wall-Plotter Tic-Tac-Toe

A physical Tic-Tac-Toe game played between a person and a wall-mounted drawing robot.

The human starts each game as **X**, and the plotter responds as **O**—the conventional turn order in Tic-Tac-Toe. A camera detects the human's move, a Minimax opponent chooses a response, and an ESP32-controlled wall plotter draws the O. After drawing, the camera checks that the O actually appeared in the intended cell before the game continues.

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

A complete turn is:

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

If the camera is uncertain, the plotter does not guess. It waits or stops safely because an incorrect move drawn in ink cannot be undone automatically.

## The system

This project closes a loop between software and physical hardware:

- Computer vision finds a board that may be rotated or viewed in perspective.
- Multi-frame checks reject hands, movement, glare, and uncertain detections.
- The game engine maintains the authoritative board state.
- Minimax provides an opponent that cannot be beaten.
- Drawing geometry is converted into commands for a suspended two-motor plotter.
- The laptop communicates with an ESP32 over a local Wi-Fi connection.
- Command uploads and physical O marks are verified.
- Plotter resets and uncertain physical positions are handled conservatively.
- Board state and camera geometry can be saved for diagnostics and recovery.
- The included firmware extends Mural from a restart-after-each-drawing workflow into a persistent, multi-batch drawing service with run tracking, validated uploads, parking, soft-stop support, and reset detection.

The individual components are deliberately kept understandable. Most of the difficulty is making all of them agree about the real state of the physical board.

## Computer vision

The vision pipeline lives in [`app/vision/`](app/vision/).

### Board localisation

At the start of each new game, the application searches the full camera frame for the Tic-Tac-Toe grid.

It does not depend on a permanently hard-coded camera crop. The detected grid is transformed into a canonical top-down square so the rest of the system can work with consistent 3×3 cell coordinates.

This means the camera can be repositioned between games, provided:

- the complete grid remains visible;
- the grid has enough contrast against the board;
- perspective distortion is not extreme; and
- the view is clear enough for the internal grid lines to be found.

During an active game, the detected corners are retained so every turn uses consistent cell boundaries. Before cached geometry is trusted, the system checks that the grid still appears at the expected thirds of the transformed image.

If the camera or board moves during a game and the saved geometry no longer matches, the frame is rejected instead of being interpreted using incorrect cell boundaries.

Automatic mid-game relocalisation is planned but is not implemented yet.

### Reading a human move

The human always plays X, while the plotter always plays O. Keeping these roles fixed makes the physical game easy to follow and tells the software what kind of new human mark to expect.

The game engine already knows every move it has accepted and every O the plotter has commanded. The camera therefore looks for exactly one new X in a cell that the engine considers empty.

A human move is accepted only when:

- the camera view is stable;
- the board geometry is valid;
- multiple frames agree;
- exactly one previously empty cell contains a new X; and
- the resulting board is a legal continuation of the stored game.

Multiple changed cells, an obscured board, or an ambiguous mark are rejected.

The camera does not silently update the logical game state. It reports a candidate move, and the game engine decides whether that move is legal.

### Verifying the robot

After the plotter draws an O, the camera performs a separate visual check of the commanded cell.

The game continues only if the expected O is confirmed. A missing mark, wrong mark, unstable localisation, or camera failure stops the loop instead of silently corrupting the board state.

This check can catch physical failures such as:

- the pen failing to touch the board;
- a faint or incomplete O;
- the plotter drawing in the wrong cell;
- the board or camera moving during the drawing; or
- the camera losing a reliable view of the grid.

Diagnostic images and detection data are saved when useful so failures can be inspected later.

## Game engine

The game engine maintains the board independently of the camera and plotter.

The human takes the first turn as X. Minimax searches the remaining legal moves and selects an optimal O response, so the robot will either win or force a draw.

Separating game state from image recognition is important: the camera observes the physical board, but it does not get to invent the logical state of the game.

## Plotter control

The laptop communicates with the ESP32 through the Mural HTTP API.

For each drawing batch, the application:

1. waits for the firmware to report that it is ready;
2. uploads the generated command file;
3. downloads it again and checks that the contents match;
4. starts a new identified run;
5. polls the run state until the drawing finishes; and
6. confirms that the plotter has returned to its known park position.

The drawing commands contain pen-up, pen-down, and coordinate movements understood by the Mural firmware.

### Run tracking

The firmware exposes a boot ID, run ID, run status, drawing progress, active phase, and whether it is ready for another upload. These values let the application distinguish a completed drawing from a reset, interrupted request, stale response, or failed run.

### Reset recovery

A reset between completed drawing batches can be recovered when the gondola was already known to be parked.

A reset during movement is different. The motors may stop at an arbitrary physical position while the firmware loses its coordinate state. In that situation, the application refuses to guess where the gondola is.

The gondola must be physically returned to the known park position before the game is launched again.

### Plotter discovery

The launcher first checks `mural.local`. If mDNS is stale or unavailable, it scans the laptop hotspot for a device exposing the expected Mural API. It starts only when it can identify one valid plotter.

A numeric address can also be supplied explicitly:

```powershell
python app/play.py --parked --existing --plotter-url 192.168.137.13
```

## Firmware changes for continuous gameplay

The firmware in this repository is based on [nikivanov/mural](https://github.com/nikivanov/mural), but the original drawing lifecycle was designed for one-off jobs rather than an interactive game.

A core part of this project was adapting the original one-drawing Mural firmware for continuous, interactive use.

### Original Mural behaviour

After an uploaded command file finished, the original runner:

1. completed the drawing;
2. returned the gondola home; and
3. called `ESP.restart()`.

The restart reset the runner's internal state and command-file position, but it also restarted the ESP32 after every drawing batch.

Tic-Tac-Toe cannot use that lifecycle. Drawing the grid and each individual O requires a separate command batch. Restarting after every batch would repeatedly lose volatile calibration and interrupt the continuous game loop.

### Continuous multi-batch drawing

This project changes the runner so completing a batch no longer restarts the ESP32.

At the end of a drawing, the modified firmware:

1. raises the pen;
2. moves the gondola to the configured park position;
3. closes the command file;
4. marks the run as completed;
5. keeps the ESP32 and HTTP server running; and
6. waits in the drawing phase for the next upload.

The Python application can therefore upload and execute the grid, multiple O moves, and any end-of-game drawing as separate batches during one continuous session.

### Game-integration API

The firmware extends `/getState` with the information required to control a physical game safely:

- `apiVersion` identifies the expected API contract.
- `bootId` changes whenever the ESP32 restarts.
- `resetReason` reports the ESP32 reset category.
- `runId` identifies each drawing execution.
- `runStatus` reports whether a run is idle, running, completed, aborted, or in error.
- `progress` reports command-batch completion.
- `readyForUpload` indicates whether another batch can be accepted.
- `parkX` and `parkY` expose the configured park position.

These fields let the laptop distinguish a completed drawing from a reboot, stale response, interrupted request, or unexpected execution.

### Validated uploads

The application sends only one drawing batch at a time. It waits for the current drawing to finish and for the camera to verify the O before generating or uploading another move.

The firmware also refuses uploads while a drawing is active. When it is ready, an incoming file is temporarily stored and checked before it can be executed. An incomplete or malformed upload is discarded.

### Torque-preserving soft stop

The firmware adds a `/stop` endpoint for stopping an active batch without casually disabling the motors supporting the suspended gondola.

A soft stop:

- halts the current movement;
- keeps motor holding torque;
- raises the pen;
- cleans up the active tasks; and
- marks the run as aborted.

A software stop is not the same as physically removing power.

### Reset detection and recovery

Removing the intentional end-of-batch restart does not mean unexpected resets are ignored.

If the ESP32 restarts between batches while the gondola was confirmed at park, the application can detect the changed `bootId`, restore calibration, and continue.

If the ESP32 restarts during movement, the physical position is uncertain. The application detects the reset, stops the game, and refuses automatic recovery until the gondola is physically returned to its known park position.

## Hardware

The physical installation consists of:

- an ESP32;
- two stepper motors;
- two TMC2209 stepper drivers;
- a pen-lifting servo;
- a vertically suspended gondola;
- a laptop running the Python application;
- a webcam facing the board; and
- a wall-mounted drawing surface.

The upstream Mural firmware is licensed under CC BY-NC 4.0. Its licence is included in [`firmware/LICENSE.md`](firmware/LICENSE.md).

## Installation

Python 3.10 or newer is recommended.

```powershell
git clone https://github.com/ashimaryal25-ops/tic-tac-toe-mural.git
cd tic-tac-toe-mural
python -m pip install -r requirements.txt
```

The Python application uses OpenCV for image processing, NumPy for image and geometry operations, and Requests for communication with the ESP32.

## Running the physical game

> Do not run the physical launcher unless the plotter is powered, supported, calibrated, and safe to move.

The launcher requires confirmation that the gondola is physically at the configured park position.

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

`--parked` is an assertion about the real machine. It must not be used unless the gondola is physically at the configured park coordinate.

## Demo installation calibration

> The following values belong to the installation shown in the demo. They are not universal plotter settings. Measure and calibrate another machine before commanding it to move.

| Setting | Demo installation |
|---|---:|
| Top distance | 1300 mm |
| Board size | 300 mm |
| Board X position | 240 mm |
| Board Y position | 70 mm |
| Command height | 550 mm |
| Park position | 390, 530 |
| Pen-down angle | 50° |

A different frame, motor spacing, belt arrangement, board position, gondola, marker, or servo may require different values.

Before using another installation:

1. measure its physical geometry;
2. complete the firmware calibration procedure;
3. determine a safe and repeatable park position;
4. test movement with the pen raised;
5. verify that requested coordinates match real movement;
6. calibrate the pen-up and pen-down angles; and
7. test a small drawing before starting a game.

Do not copy the demo values blindly.

## Exhibition setup

For repeated public games, the grid can be made permanent using tape, vinyl, paint, or another flat, camera-visible material.

Start the application with `--existing` so the plotter draws only its Os:

```powershell
python app/play.py --parked --existing
```

The grid should be flat, clearly visible, high-contrast, large enough for visitors to use comfortably, and positioned inside the plotter's calibrated drawing area.

The camera may be repositioned between games because the application localises the board again when a new game starts.

During an active game, avoid moving the camera or board. The current version rejects invalid saved geometry but does not yet automatically localise the board again and resume the same game.

### Instructions for players

After a game, all Xs and Os must be erased before the next player begins.

Suggested exhibition sign:

> **Game over!**
>
> Please erase all Xs and Os inside the grid before starting the next game.
>
> Do not erase, cover, or move the grid.

The permanent grid remains in place between games.

Automatic clean-board detection and automatic next-game startup are planned additions. The current application handles one game per launch.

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

Run the complete software test suite with:

```powershell
python -m unittest discover -s tests -v
```

The test suite does not contact the camera, ESP32, or physical plotter.

Run only the computer-vision tests with:

```powershell
python -m unittest tests.test_vision
```

Run only the integrated game-loop tests with:

```powershell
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

The complete physical loop has been demonstrated successfully:

- the camera localises the board;
- a human X is detected;
- Minimax selects an O;
- the command batch reaches the ESP32;
- the plotter draws the O;
- the camera verifies the result; and
- the plotter returns to park.

The core game works. The remaining work is focused on making repeated public use smoother and more resilient.

### Planned exhibition improvements

- **Automatic clean-board waiting:** after a game, wait until all Xs and Os have been erased before allowing the next game to start.
- **Automatic next-game startup:** begin a new game without restarting the application once a clean permanent grid is confirmed.
- **Mid-game automatic relocalisation:** if the camera or board moves, pause move detection, find the grid again from the full frame, validate the visible board against the stored game state, and safely resume.
- **Visitor guidance:** provide clear instructions for drawing moves and cleaning the board.
- **Long-duration testing:** run repeated games to expose camera, Wi-Fi, firmware, or mechanical failures.
- **Physical calibration:** continue improving pen contact and O shape consistency across the complete board.
