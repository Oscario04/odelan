// Orbe de partículas: reacciona al estado de Jarvis (reposo, pensando, esperando autorización, hablando).
(() => {
  const canvas = document.getElementById("orb");
  const ctx = canvas.getContext("2d");
  const N = 700;
  const pts = [];
  const golden = Math.PI * (3 - Math.sqrt(5));
  for (let i = 0; i < N; i++) {
    const y = 1 - (i / (N - 1)) * 2;
    const r = Math.sqrt(1 - y * y);
    const t = golden * i;
    pts.push({ x: Math.cos(t) * r, y, z: Math.sin(t) * r, j: Math.random() * Math.PI * 2 });
  }

  const STATES = {
    idle:     { color: [76, 201, 255], speed: 0.0025, pulse: 0.015, jitter: 0.00 },
    listening:{ color: [90, 255, 200], speed: 0.006, pulse: 0.07, jitter: 0.015 },
    thinking: { color: [120, 220, 255], speed: 0.012, pulse: 0.05, jitter: 0.03 },
    waiting:  { color: [255, 181, 71], speed: 0.004, pulse: 0.04, jitter: 0.00 },
    speaking: { color: [140, 230, 255], speed: 0.006, pulse: 0.10, jitter: 0.01 },
  };
  let target = STATES.idle;
  const cur = { ...STATES.idle, color: [...STATES.idle.color] };
  let angle = 0, time = 0, dpr = 1, w = 0, h = 0;

  function resize() {
    dpr = window.devicePixelRatio || 1;
    w = canvas.clientWidth; h = canvas.clientHeight;
    canvas.width = w * dpr; canvas.height = h * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }
  window.addEventListener("resize", resize);
  resize();

  const lerp = (a, b, k) => a + (b - a) * k;

  function frame() {
    for (const k of ["speed", "pulse", "jitter"]) cur[k] = lerp(cur[k], target[k], 0.05);
    cur.color = cur.color.map((c, i) => lerp(c, target.color[i], 0.05));
    angle += cur.speed; time += 0.016;

    ctx.clearRect(0, 0, w, h);
    const R = Math.min(w, h) * 0.28 * (1 + Math.sin(time * 3.2) * cur.pulse);
    const cx = w / 2, cy = h * (window.ORB_CENTER_Y || 0.45);
    const cos = Math.cos(angle), sin = Math.sin(angle);
    const tilt = 0.35, ct = Math.cos(tilt), st = Math.sin(tilt);
    const [r, g, b] = cur.color.map(Math.round);

    const glow = ctx.createRadialGradient(cx, cy, R * 0.2, cx, cy, R * 1.6);
    glow.addColorStop(0, `rgba(${r},${g},${b},0.10)`);
    glow.addColorStop(1, "rgba(0,0,0,0)");
    ctx.fillStyle = glow;
    ctx.fillRect(0, 0, w, h);

    for (const p of pts) {
      const jit = 1 + Math.sin(time * 6 + p.j) * cur.jitter;
      let x = p.x * cos - p.z * sin, z = p.x * sin + p.z * cos, y = p.y;
      const y2 = y * ct - z * st; z = y * st + z * ct; y = y2;
      const depth = (z + 1) / 2;
      ctx.fillStyle = `rgba(${r},${g},${b},${0.15 + depth * 0.75})`;
      const s = 0.6 + depth * 1.6;
      ctx.fillRect(cx + x * R * jit - s / 2, cy + y * R * jit - s / 2, s, s);
    }
    requestAnimationFrame(frame);
  }
  requestAnimationFrame(frame);

  window.Orb = { set(state) { target = STATES[state] || STATES.idle; } };
})();
