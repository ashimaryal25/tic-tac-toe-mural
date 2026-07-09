(function () {
  const canvas = document.getElementById("plot");
  const context = canvas.getContext("2d");
  const elements = {
    status: document.getElementById("status"),
    board: document.getElementById("board"),
    label: document.getElementById("label"),
    aiMove: document.getElementById("aiMove"),
    result: document.getElementById("result"),
    pen: document.getElementById("pen"),
    position: document.getElementById("position"),
    commands: document.getElementById("commandText"),
  };

  const state = {
    commands: [],
    index: 0,
    x: 0,
    y: 0,
    penDown: false,
    segments: [],
    backgroundSegments: [],
    humanMoves: [],
    timer: null,
    lastPayload: "",
  };

  function parseCommands(lines) {
    return lines.slice(2).map((line) => {
      if (line === "p0" || line === "p1") {
        return { type: "pen", down: line === "p1" };
      }
      const match = line.match(/^(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)$/);
      if (!match) throw new Error(`Invalid command: ${line}`);
      return { type: "move", x: Number(match[1]), y: Number(match[2]) };
    });
  }

  function completedSegments(commands) {
    const segments = [];
    let x = 0;
    let y = 0;
    let penDown = false;
    for (const command of commands) {
      if (command.type === "pen") {
        penDown = command.down;
      } else {
        segments.push({ x1: x, y1: y, x2: command.x, y2: command.y, draw: penDown });
        x = command.x;
        y = command.y;
      }
    }
    return segments;
  }

  function renderBoard(rows) {
    elements.board.replaceChildren();
    rows.join("").split("").forEach((cell) => {
      const square = document.createElement("div");
      square.textContent = cell === "." ? "" : cell;
      elements.board.appendChild(square);
    });
  }

  async function loadState() {
    try {
      const response = await fetch(`tracker_state.json?t=${Date.now()}`, { cache: "no-store" });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const text = await response.text();
      if (text === state.lastPayload) return;
      state.lastPayload = text;
      const payload = JSON.parse(text);
      const lines = payload.commands || [];
      state.commands = parseCommands(lines);
      state.backgroundSegments = completedSegments(
        parseCommands(payload.background_commands || []),
      );
      state.humanMoves = payload.human_moves || [];
      elements.commands.textContent = lines.length
        ? lines.join("\n")
        : "No robot commands for this update.";
      elements.label.textContent = payload.label || "None";
      elements.aiMove.textContent = payload.ai_move ? payload.ai_move.join(", ") : "None";
      elements.result.textContent = payload.result || "Active";
      renderBoard(payload.board || ["...", "...", "..."]);
      reset();
      if (state.commands.length) {
        play();
      } else {
        elements.status.textContent = "Complete";
      }
    } catch (error) {
      elements.status.textContent = `Waiting: ${error.message}`;
    }
  }

  function reset() {
    pause();
    state.index = 0;
    state.x = 0;
    state.y = 0;
    state.penDown = false;
    state.segments = [];
    updateDetails();
    draw();
  }

  function step() {
    if (state.index >= state.commands.length) {
      pause();
      elements.status.textContent = "Complete";
      return false;
    }

    const command = state.commands[state.index++];
    if (command.type === "pen") {
      state.penDown = command.down;
    } else {
      state.segments.push({
        x1: state.x,
        y1: state.y,
        x2: command.x,
        y2: command.y,
        draw: state.penDown,
      });
      state.x = command.x;
      state.y = command.y;
    }
    updateDetails();
    draw();
    return true;
  }

  function play() {
    if (state.timer || state.commands.length === 0) return;
    elements.status.textContent = "Playing";
    const tick = () => {
      state.timer = null;
      if (step()) state.timer = window.setTimeout(tick, state.penDown ? 55 : 25);
    };
    tick();
  }

  function pause() {
    if (state.timer) window.clearTimeout(state.timer);
    state.timer = null;
  }

  function updateDetails() {
    elements.pen.textContent = state.penDown ? "Down" : "Up";
    elements.position.textContent = `${state.x}, ${state.y}`;
  }

  function point(x, y) {
    const padding = 52;
    const scale = (canvas.width - padding * 2) / 300;
    return [padding + x * scale, padding + y * scale];
  }

  function draw() {
    context.clearRect(0, 0, canvas.width, canvas.height);
    context.fillStyle = "#ffffff";
    context.fillRect(0, 0, canvas.width, canvas.height);

    context.strokeStyle = "#e7e5e4";
    context.lineWidth = 1;
    for (let coordinate = 0; coordinate <= 300; coordinate += 50) {
      const [x] = point(coordinate, 0);
      const [, y] = point(0, coordinate);
      context.beginPath();
      context.moveTo(x, point(0, 0)[1]);
      context.lineTo(x, point(0, 300)[1]);
      context.stroke();
      context.beginPath();
      context.moveTo(point(0, 0)[0], y);
      context.lineTo(point(300, 0)[0], y);
      context.stroke();
    }

    context.fillStyle = "#6b625d";
    context.font = '13px "Aptos", "Calibri", sans-serif';
    context.fillText("home (0,0)", 52, 42);

    for (const segment of state.backgroundSegments) {
      const [x1, y1] = point(segment.x1, segment.y1);
      const [x2, y2] = point(segment.x2, segment.y2);
      context.strokeStyle = segment.draw ? "#0f766e" : "#a8a29e";
      context.lineWidth = segment.draw ? 4 : 1;
      context.setLineDash(segment.draw ? [] : [5, 5]);
      context.beginPath();
      context.moveTo(x1, y1);
      context.lineTo(x2, y2);
      context.stroke();
    }
    context.setLineDash([]);

    context.strokeStyle = "#b45309";
    context.lineWidth = 4;
    for (const [row, col] of state.humanMoves) {
      const x = col * 100;
      const y = row * 100;
      for (const [startX, startY, endX, endY] of [
        [x + 25, y + 25, x + 75, y + 75],
        [x + 75, y + 25, x + 25, y + 75],
      ]) {
        const [x1, y1] = point(startX, startY);
        const [x2, y2] = point(endX, endY);
        context.beginPath();
        context.moveTo(x1, y1);
        context.lineTo(x2, y2);
        context.stroke();
      }
    }

    for (const segment of state.segments) {
      const [x1, y1] = point(segment.x1, segment.y1);
      const [x2, y2] = point(segment.x2, segment.y2);
      context.strokeStyle = segment.draw ? "#0f766e" : "#a8a29e";
      context.lineWidth = segment.draw ? 4 : 1;
      context.setLineDash(segment.draw ? [] : [5, 5]);
      context.beginPath();
      context.moveTo(x1, y1);
      context.lineTo(x2, y2);
      context.stroke();
    }
    context.setLineDash([]);

    const [penX, penY] = point(state.x, state.y);
    context.fillStyle = state.penDown ? "#0f766e" : "#44403c";
    context.beginPath();
    context.arc(penX, penY, 6, 0, Math.PI * 2);
    context.fill();
  }

  document.getElementById("play").addEventListener("click", play);
  document.getElementById("pause").addEventListener("click", () => {
    pause();
    elements.status.textContent = "Paused";
  });
  document.getElementById("reset").addEventListener("click", reset);
  document.getElementById("reload").addEventListener("click", loadState);
  window.setInterval(loadState, 1500);
  draw();
  loadState();
})();
