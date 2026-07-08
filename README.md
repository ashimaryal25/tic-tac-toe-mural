# 🤖 Plotter Tic-Tac-Toe (Mural Edition)

An autonomous, unbeatable Tic-Tac-Toe robot designed to interface with the [Mural Wall Plotter](https://github.com/nikivanov/mural). 

This project bridges the gap between software algorithms, computer vision, and physical hardware. It uses a Minimax-powered AI to calculate optimal game moves and generates physical geometric paths (G-code style commands) to drive a pen plotter to physically draw its counter-moves on a wall or paper.

## 🌟 System Architecture

The project is built with a clean, modular architecture separating the game logic from the physical hardware implementation:

1. **Computer Vision (Input)**: The system is designed to use a camera (via OpenCV) to monitor a physical grid and detect when a human draws an "X". *(Currently implemented as a terminal prompt for testing)*.
2. **Minimax AI (Logic)**: An unbeatable AI opponent that evaluates all possible future game states to ensure it never loses. It will always either win or force a draw.
3. **Geometry Generator (Processing)**: Translates the AI's logical move (e.g., `row 0, col 2`) into physical 2D coordinates and paths for drawing perfect circles ("O").
4. **Hardware Interface (Output)**: Converts the geometric paths into specific plotting commands (`p0` for pen up, `p1` for pen down, and exact X/Y coordinates) to drive the Mural wall plotter.

## 🚀 Current State (Hardware Mock)

The project is currently fully functional as a simulated software backend. You can play against the AI in your terminal, and the program will print the exact hardware commands it *would* send to the plotter.

### How to run the simulation:

1. Clone the repository.
2. Ensure you have Python 3 installed.
3. Run the main game loop:
```bash
python main.py
```
4. Enter the row and column (0-2) where you want to draw your "X". Watch the AI instantly calculate its move and generate the physical plotting instructions!

## 📁 File Structure

- `main.py` - The core application loop integrating the game, AI, and plotter output.
- `game.py` - The standard Tic-Tac-Toe game engine (win conditions, board validation).
- `minmax.py` - The AI logic utilizing the Minimax algorithm.
- `patterns.py` - Defines the physical dimensions and geometric paths for the game board, X's, and O's.
- `commands.py` - Translates geometric paths into sequential plotter/stepper motor commands.
- `plotter_mock.py` - Simulates the serial connection to the hardware, printing the generated commands to the console.

## 🛣️ Roadmap

- [x] Build core game engine and unbeatable Minimax AI.
- [x] Create geometric path generation for robotic drawing.
- [x] Build mock hardware interface for testing commands.
- [ ] **Phase 2:** Integrate OpenCV to automatically detect human moves via a webcam.
- [ ] **Phase 3:** Replace `plotter_mock.py` with PySerial to stream commands directly to the Mural hardware.
