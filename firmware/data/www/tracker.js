(function () {
  const els = {
    canvas: document.getElementById("trackerCanvas"),
    status: document.getElementById("statusText"),
    planeWidth: document.getElementById("planeWidthInput"),
    planeHeight: document.getElementById("planeHeightInput"),
    totalDistance: document.getElementById("totalDistanceInput"),
    gridStep: document.getElementById("gridStepInput"),
    boardX: document.getElementById("boardXInput"),
    boardY: document.getElementById("boardYInput"),
    cellSize: document.getElementById("cellSizeInput"),
    markMargin: document.getElementById("markMarginInput"),
    progress: document.getElementById("progressText"),
    pen: document.getElementById("penText"),
    position: document.getElementById("positionText"),
    drawn: document.getElementById("drawnText"),
    count: document.getElementById("countText"),
    errorCount: document.getElementById("errorCountText"),
    commands: document.getElementById("commandsInput"),
    report: document.getElementById("reportOutput"),
  };

  const ctx = els.canvas.getContext("2d");

  const state = {
    parsed: null,
    index: 0,
    x: 0,
    y: 0,
    penDown: false,
    running: false,
    timer: 0,
    segments: [],
    executedDistance: 0,
  };

  function numberFromInput(input, fallback) {
    const value = Number(input.value);
    return Number.isFinite(value) ? value : fallback;
  }

  function commandDistance(a, b) {
    return Math.hypot(b.x - a.x, b.y - a.y);
  }

  function serializeCommandFile(meta, commands) {
    const lines = [`d${trimNumber(meta.totalDistance)}`, `h${trimNumber(meta.height)}`];
    for (const command of commands) {
      if (command.type === "pen") {
        lines.push(command.down ? "p1" : "p0");
      } else {
        lines.push(`${trimNumber(command.x)} ${trimNumber(command.y)}`);
      }
    }
    return lines.join("\n");
  }

  function trimNumber(value) {
    return Number(value.toFixed(2)).toString();
  }

  function parseCommandFile(text, planeWidth) {
    const rawLines = text.split(/\r?\n/);
    const lines = rawLines.map((line) => line.trim()).filter(Boolean);
    const errors = [];
    const warnings = [];
    const commands = [];

    let totalDistance = 0;
    let height = 0;
    if (!lines[0] || !/^d-?\d+(\.\d+)?$/.test(lines[0])) {
      errors.push("Line 1 must be d<number>.");
    } else {
      totalDistance = Number(lines[0].slice(1));
    }

    if (!lines[1] || !/^h-?\d+(\.\d+)?$/.test(lines[1])) {
      errors.push("Line 2 must be h<number>.");
    } else {
      height = Number(lines[1].slice(1));
      if (height <= 0) errors.push("h must be greater than zero.");
    }

    let cursor = { x: 0, y: 0 };
    let penDown = false;
    let measuredTotal = 0;
    let measuredDraw = 0;
    let minX = 0;
    let minY = 0;
    let maxX = Math.max(1, planeWidth);
    let maxY = Math.max(1, height);

    for (let i = 2; i < lines.length; i++) {
      const line = lines[i];
      if (line === "p0" || line === "p1") {
        penDown = line === "p1";
        commands.push({ type: "pen", down: penDown, line: i + 1, raw: line });
        continue;
      }

      const match = line.match(/^(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)$/);
      if (!match) {
        errors.push(`Line ${i + 1} is not p0, p1, or "x y".`);
        continue;
      }

      const move = {
        type: "move",
        x: Number(match[1]),
        y: Number(match[2]),
        penDown,
        line: i + 1,
        raw: line,
      };
      const dist = commandDistance(cursor, move);
      measuredTotal += dist;
      if (penDown) measuredDraw += dist;
      cursor = { x: move.x, y: move.y };
      minX = Math.min(minX, move.x);
      minY = Math.min(minY, move.y);
      maxX = Math.max(maxX, move.x);
      maxY = Math.max(maxY, move.y);
      commands.push(move);
    }

    if (commands.length === 0) {
      warnings.push("No motion commands after d/h.");
    }
    if (Math.abs(totalDistance - measuredTotal) > 1 && totalDistance !== 0) {
      warnings.push(`d says ${trimNumber(totalDistance)}, measured travel is ${trimNumber(measuredTotal)}.`);
    }
    if (minX < 0 || minY < 0) {
      warnings.push(`Path uses negative coordinates: min ${trimNumber(minX)}, ${trimNumber(minY)}.`);
    }
    if (planeWidth > 0 && maxX > planeWidth) {
      warnings.push(`Path X max ${trimNumber(maxX)} exceeds plane width ${trimNumber(planeWidth)}.`);
    }
    if (height > 0 && maxY > height) {
      warnings.push(`Path Y max ${trimNumber(maxY)} exceeds h ${trimNumber(height)}.`);
    }

    return {
      totalDistance,
      height,
      measuredTotal,
      measuredDraw,
      commands,
      bounds: { minX, minY, maxX, maxY },
      errors,
      warnings,
    };
  }

  function buildGridCommands() {
    const x = numberFromInput(els.boardX, 60);
    const y = numberFromInput(els.boardY, 40);
    const cell = numberFromInput(els.cellSize, 100);
    const size = cell * 3;
    const commands = [];
    for (let i = 1; i <= 2; i++) {
      commands.push({ type: "pen", down: false });
      commands.push({ type: "move", x: x + cell * i, y });
      commands.push({ type: "pen", down: true });
      commands.push({ type: "move", x: x + cell * i, y: y + size });
      commands.push({ type: "pen", down: false });
      commands.push({ type: "move", x, y: y + cell * i });
      commands.push({ type: "pen", down: true });
      commands.push({ type: "move", x: x + size, y: y + cell * i });
    }
    commands.push({ type: "pen", down: false });
    return commands;
  }

  function buildXMove(row, col) {
    const x = numberFromInput(els.boardX, 60) + col * numberFromInput(els.cellSize, 100);
    const y = numberFromInput(els.boardY, 40) + row * numberFromInput(els.cellSize, 100);
    const cell = numberFromInput(els.cellSize, 100);
    const margin = numberFromInput(els.markMargin, 22);
    return [
      { type: "pen", down: false },
      { type: "move", x: x + margin, y: y + margin },
      { type: "pen", down: true },
      { type: "move", x: x + cell - margin, y: y + cell - margin },
      { type: "pen", down: false },
      { type: "move", x: x + cell - margin, y: y + margin },
      { type: "pen", down: true },
      { type: "move", x: x + margin, y: y + cell - margin },
      { type: "pen", down: false },
    ];
  }

  function buildOMove(row, col) {
    const cell = numberFromInput(els.cellSize, 100);
    const margin = numberFromInput(els.markMargin, 22);
    const cx = numberFromInput(els.boardX, 60) + col * cell + cell / 2;
    const cy = numberFromInput(els.boardY, 40) + row * cell + cell / 2;
    const radius = cell / 2 - margin;
    const commands = [{ type: "pen", down: false }];
    const steps = 28;
    for (let i = 0; i <= steps; i++) {
      const angle = (Math.PI * 2 * i) / steps;
      const move = {
        type: "move",
        x: cx + Math.cos(angle) * radius,
        y: cy + Math.sin(angle) * radius,
      };
      commands.push(move);
      if (i === 0) commands.push({ type: "pen", down: true });
    }
    commands.push({ type: "pen", down: false });
    return commands;
  }

  function withMeasuredDistance(commands, height) {
    let cursor = { x: 0, y: 0 };
    let total = 0;
    for (const command of commands) {
      if (command.type === "move") {
        total += commandDistance(cursor, command);
        cursor = command;
      }
    }
    return { totalDistance: total, height };
  }

  function loadGenerated(commands) {
    const height = numberFromInput(els.planeHeight, 400);
    const meta = withMeasuredDistance(commands, height);
    els.totalDistance.value = Math.round(meta.totalDistance);
    els.commands.value = serializeCommandFile(meta, commands);
    validateAndReset();
  }

  function validateAndReset() {
    stopPlayback();
    const planeWidth = numberFromInput(els.planeWidth, 600);
    const parsed = parseCommandFile(els.commands.value, planeWidth);
    state.parsed = parsed;
    els.totalDistance.value = trimNumber(parsed.totalDistance || parsed.measuredTotal);
    if (parsed.height > 0) els.planeHeight.value = trimNumber(parsed.height);
    state.index = 0;
    state.x = 0;
    state.y = 0;
    state.penDown = false;
    state.segments = [];
    state.executedDistance = 0;
    renderReport(parsed);
    updateStatus(parsed.errors.length ? "error" : "ready");
    updateStats();
    draw();
  }

  function renderReport(parsed) {
    const lines = [];
    if (parsed.errors.length === 0) {
      lines.push("OK: command file parsed.");
    } else {
      lines.push("ERRORS:");
      lines.push(...parsed.errors.map((error) => `- ${error}`));
    }
    if (parsed.warnings.length) {
      lines.push("");
      lines.push("WARNINGS:");
      lines.push(...parsed.warnings.map((warning) => `- ${warning}`));
    }
    lines.push("");
    lines.push(`commands: ${parsed.commands.length}`);
    lines.push(`d: ${trimNumber(parsed.totalDistance)}`);
    lines.push(`h: ${trimNumber(parsed.height)}`);
    lines.push(`measured travel: ${trimNumber(parsed.measuredTotal)}`);
    lines.push(`measured draw: ${trimNumber(parsed.measuredDraw)}`);
    lines.push(`bounds: x ${trimNumber(parsed.bounds.minX)}..${trimNumber(parsed.bounds.maxX)}, y ${trimNumber(parsed.bounds.minY)}..${trimNumber(parsed.bounds.maxY)}`);
    els.report.textContent = lines.join("\n");
    els.errorCount.textContent = String(parsed.errors.length);
  }

  function updateStatus(value) {
    els.status.textContent = value;
    els.status.className = `status ${value === "error" ? "error" : value === "running" ? "running" : ""}`;
  }

  function updateStats() {
    const parsed = state.parsed;
    const count = parsed ? parsed.commands.length : 0;
    const progress = count ? Math.round((state.index / count) * 100) : 0;
    els.progress.textContent = `${progress}%`;
    els.pen.textContent = state.penDown ? "down" : "up";
    els.position.textContent = `${trimNumber(state.x)}, ${trimNumber(state.y)}`;
    els.drawn.textContent = trimNumber(state.executedDistance);
    els.count.textContent = String(count);
  }

  function stepOnce() {
    if (!state.parsed || state.parsed.errors.length) return false;
    if (state.index >= state.parsed.commands.length) {
      updateStatus("done");
      return false;
    }
    const command = state.parsed.commands[state.index++];
    if (command.type === "pen") {
      state.penDown = command.down;
    } else {
      const from = { x: state.x, y: state.y };
      const to = { x: command.x, y: command.y };
      const distance = commandDistance(from, to);
      state.segments.push({ from, to, penDown: state.penDown, line: command.line });
      state.x = to.x;
      state.y = to.y;
      state.executedDistance += distance;
    }
    updateStats();
    draw();
    return true;
  }

  function play() {
    if (!state.parsed) validateAndReset();
    if (!state.parsed || state.parsed.errors.length) return;
    if (state.index >= state.parsed.commands.length) resetRun();
    state.running = true;
    updateStatus("running");
    const tick = () => {
      if (!state.running) return;
      if (!stepOnce()) {
        state.running = false;
        return;
      }
      const delay = state.penDown ? 90 : 35;
      state.timer = window.setTimeout(tick, delay);
    };
    tick();
  }

  function stopPlayback() {
    state.running = false;
    if (state.timer) window.clearTimeout(state.timer);
    state.timer = 0;
  }

  function resetRun() {
    stopPlayback();
    state.index = 0;
    state.x = 0;
    state.y = 0;
    state.penDown = false;
    state.segments = [];
    state.executedDistance = 0;
    updateStatus(state.parsed && state.parsed.errors.length ? "error" : "ready");
    updateStats();
    draw();
  }

  function updateCommandMetadata() {
    const lines = els.commands.value.split(/\r?\n/);
    while (lines.length < 2) lines.push("");
    lines[0] = `d${trimNumber(numberFromInput(els.totalDistance, 0))}`;
    lines[1] = `h${trimNumber(numberFromInput(els.planeHeight, 400))}`;
    els.commands.value = lines.join("\n");
    validateAndReset();
  }

  function fitPlaneToCommands() {
    const parsed = parseCommandFile(els.commands.value, numberFromInput(els.planeWidth, 600));
    const margin = 25;
    els.planeWidth.value = Math.ceil(Math.max(1, parsed.bounds.maxX + margin));
    els.planeHeight.value = Math.ceil(Math.max(1, parsed.bounds.maxY + margin));
    els.totalDistance.value = Math.round(parsed.measuredTotal);
    updateCommandMetadata();
  }

  function draw() {
    const rect = els.canvas.getBoundingClientRect();
    const dpr = window.devicePixelRatio || 1;
    els.canvas.width = Math.max(1, Math.floor(rect.width * dpr));
    els.canvas.height = Math.max(1, Math.floor(rect.height * dpr));
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, rect.width, rect.height);

    const width = Math.max(1, numberFromInput(els.planeWidth, 600));
    const height = Math.max(1, numberFromInput(els.planeHeight, 400));
    const pad = 42;
    const scale = Math.min((rect.width - pad * 2) / width, (rect.height - pad * 2) / height);
    const origin = { x: pad, y: pad };

    ctx.fillStyle = "#ffffff";
    ctx.fillRect(0, 0, rect.width, rect.height);
    drawPlane(origin, width, height, scale);
    drawPending(origin, scale);
    drawSegments(origin, scale);
    drawPen(origin, scale);
  }

  function drawPlane(origin, width, height, scale) {
    const grid = Math.max(5, numberFromInput(els.gridStep, 50));
    ctx.save();
    ctx.strokeStyle = "#ebe7e1";
    ctx.lineWidth = 1;
    ctx.beginPath();
    for (let x = 0; x <= width; x += grid) {
      ctx.moveTo(origin.x + x * scale, origin.y);
      ctx.lineTo(origin.x + x * scale, origin.y + height * scale);
    }
    for (let y = 0; y <= height; y += grid) {
      ctx.moveTo(origin.x, origin.y + y * scale);
      ctx.lineTo(origin.x + width * scale, origin.y + y * scale);
    }
    ctx.stroke();

    ctx.strokeStyle = "#1c1917";
    ctx.lineWidth = 1.5;
    ctx.strokeRect(origin.x, origin.y, width * scale, height * scale);
    ctx.fillStyle = "#1c1917";
    ctx.font = "12px Cascadia Mono, Consolas, monospace";
    ctx.fillText("(0,0)", origin.x, origin.y - 10);
    ctx.fillText(`x ${trimNumber(width)}`, origin.x + width * scale - 42, origin.y - 10);
    ctx.fillText(`y ${trimNumber(height)}`, origin.x + 6, origin.y + height * scale - 8);
    ctx.restore();
  }

  function drawPending(origin, scale) {
    if (!state.parsed) return;
    let cursor = { x: 0, y: 0 };
    let penDown = false;
    ctx.save();
    for (const command of state.parsed.commands) {
      if (command.type === "pen") {
        penDown = command.down;
        continue;
      }
      if (penDown) {
        ctx.strokeStyle = "rgba(217, 119, 6, 0.32)";
        ctx.lineWidth = 1.5;
        ctx.beginPath();
        ctx.moveTo(origin.x + cursor.x * scale, origin.y + cursor.y * scale);
        ctx.lineTo(origin.x + command.x * scale, origin.y + command.y * scale);
        ctx.stroke();
      }
      cursor = { x: command.x, y: command.y };
    }
    ctx.restore();
  }

  function drawSegments(origin, scale) {
    ctx.save();
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    for (const segment of state.segments) {
      ctx.strokeStyle = segment.penDown ? "#0f766e" : "#9ca3af";
      ctx.lineWidth = segment.penDown ? 2.6 : 1.4;
      ctx.beginPath();
      ctx.moveTo(origin.x + segment.from.x * scale, origin.y + segment.from.y * scale);
      ctx.lineTo(origin.x + segment.to.x * scale, origin.y + segment.to.y * scale);
      ctx.stroke();
    }
    ctx.restore();
  }

  function drawPen(origin, scale) {
    ctx.save();
    ctx.fillStyle = state.penDown ? "#0f766e" : "#1c1917";
    ctx.beginPath();
    ctx.arc(origin.x + state.x * scale, origin.y + state.y * scale, 5, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
  }

  function wireEvents() {
    document.getElementById("applyMetaButton").addEventListener("click", updateCommandMetadata);
    document.getElementById("fitButton").addEventListener("click", fitPlaneToCommands);
    document.getElementById("gridSampleButton").addEventListener("click", () => loadGenerated(buildGridCommands()));
    document.getElementById("xSampleButton").addEventListener("click", () => loadGenerated(buildGridCommands().concat(buildXMove(1, 1))));
    document.getElementById("oSampleButton").addEventListener("click", () => loadGenerated(buildGridCommands().concat(buildOMove(0, 2))));
    document.getElementById("validateButton").addEventListener("click", validateAndReset);
    document.getElementById("playButton").addEventListener("click", play);
    document.getElementById("pauseButton").addEventListener("click", () => {
      stopPlayback();
      updateStatus("paused");
    });
    document.getElementById("stepButton").addEventListener("click", () => {
      if (!state.parsed) validateAndReset();
      stepOnce();
    });
    document.getElementById("resetButton").addEventListener("click", resetRun);
    document.getElementById("copyButton").addEventListener("click", () => navigator.clipboard.writeText(els.commands.value));
    els.commands.addEventListener("input", () => {
      window.clearTimeout(state.inputTimer);
      state.inputTimer = window.setTimeout(validateAndReset, 250);
    });
    [els.planeWidth, els.planeHeight, els.gridStep].forEach((input) => input.addEventListener("input", draw));
    window.addEventListener("resize", draw);
  }

  wireEvents();
  loadGenerated(buildGridCommands().concat(buildXMove(1, 1), buildOMove(0, 2)));
})();
