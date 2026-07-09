# Browser simulator prototype

This prototype keeps terminal move entry and adds a browser view that animates the plotter commands. It uses only Python's standard library and browser-native HTML, CSS, and JavaScript.

It does not use a camera, ESP32, or physical plotter.

## Run

Open two PowerShell terminals.

Terminal 1:

```powershell
cd C:\Users\hp\Downloads\tactoeplotter\prototypes\simulator
python -m http.server 8000
```

Open [http://localhost:8000/tracker.html](http://localhost:8000/tracker.html).

Terminal 2:

```powershell
cd C:\Users\hp\Downloads\tactoeplotter\prototypes\simulator
python main.py
```

Enter a row and column from `0` to `2`. The game writes `tracker_state.json`; the browser shows the human X immediately and then animates only the robot's O commands. Human X marks are never included in the plotter command batch. Every simulated robot batch raises the pen, returns to home `(0,0)`, and displays its full pen-up route as a dashed gray line.
