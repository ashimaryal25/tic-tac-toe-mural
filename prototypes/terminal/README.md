# Terminal prototype

The first playable prototype. A human enters Tic-Tac-Toe moves in the terminal, the minimax AI responds, and the mock plotter prints previews of the board and O drawing commands.

This stage does not use a camera, browser simulator, ESP32, or physical plotter.

## Run

```powershell
cd C:\Users\hp\Downloads\tactoeplotter\prototypes\terminal
python main.py
```

Enter the row and column separately using values from `0` to `2`.

## Files

- `main.py` — terminal game loop.
- `game.py` — board rules and win detection.
- `minmax.py` — unbeatable AI.
- `patterns.py` — board, X, and O geometry.
- `commands.py` — plotter-format command generation.
- `plotter_mock.py` — terminal command preview; it does not contact hardware.
