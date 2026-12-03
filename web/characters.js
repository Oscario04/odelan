// Personajes originales para Jarvis, dibujados en canvas 2D (sin librerías ni imágenes).
// Uso:  const p = JarvisCharacters.create(canvas, "mayordomo" | "robot" | "particulas");
//       p.set("idle" | "listening" | "thinking" | "waiting" | "speaking");
//       p.level(0..1)   // volumen de la voz en este instante: mueve la boca
(() => {
  const BASE = { eye: 1, brow: 0, lx: 0, ly: 0, lean: 0, tilt: 0, hand: 0, holo: 0, ears: 0, face: 1 };
  const STATES = {
    idle:      { ...BASE, color: [104, 190, 255], face: 0 },
    listening: { ...BASE, color: [98, 232, 196], eye: 1.25, brow: 0.7, lean: 1, tilt: 0.08, ears: 1 },
    thinking:  { ...BASE, color: [156, 170, 255], eye: 0.85, brow: 0.35, lx: 0.75, ly: -0.8, tilt: -0.05, holo: 1 },
    waiting:   { ...BASE, color: [255, 184, 84], eye: 1.1, brow: 0.5, hand: 1 },
    speaking:  { ...BASE, color: [134, 216, 255], brow: 0.15 },
  };
  const W = 300, H = 360, TAU = Math.PI * 2;
  const INK = "#0b1b30";
  const lerp = (a, b, k) => a + (b - a) * k;
  const col = (c, a = 1) => `rgba(${c[0] | 0},${c[1] | 0},${c[2] | 0},${a})`;
  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)");

  function rr(c, x, y, w, h, r) {
    c.beginPath();
    c.roundRect(x, y, w, h, Math.min(r, Math.abs(w) / 2, Math.abs(h) / 2));
  }

  // Trazo con halo barato (dos pasadas en lugar de shadowBlur, que gasta mucha GPU)
  function glow(c, C, width = 1.6, alpha = 0.95) {
    c.strokeStyle = col(C, alpha * 0.16); c.lineWidth = width + 6; c.stroke();
    c.strokeStyle = col(C, alpha); c.lineWidth = width; c.stroke();
  }

  function mirror(c, draw) {
    draw();
    c.save(); c.translate(W, 0); c.scale(-1, 1); draw(); c.restore();
  }

  function openHand(c, x, y, scale, fill, edge, alpha) {
    if (alpha < 0.02) return;
    c.save();
    c.globalAlpha *= alpha;
    c.translate(x, y); c.scale(scale, scale); c.rotate(0.08);
    const parts = [
      () => rr(c, -17, -8, 34, 36, 13),
      () => rr(c, -17, -33, 7.5, 36, 4),
      () => rr(c, -8, -40, 7.5, 42, 4),
      () => rr(c, 1, -38, 7.5, 40, 4),
      () => rr(c, 10, -30, 7, 34, 4),
    ];
    const thumb = () => { c.save(); c.translate(-15, 14); c.rotate(-0.8); rr(c, -4, -24, 8, 28, 4); c.restore(); };
    c.strokeStyle = edge; c.lineWidth = 3; c.lineJoin = "round";
    for (const part of [...parts, thumb]) { part(); c.stroke(); }
    c.fillStyle = fill;
    for (const part of [...parts, thumb]) { part(); c.fill(); }
    rr(c, -14, 30, 28, 10, 3); c.fillStyle = edge; c.fill();
    c.restore();
  }

  function bowTie(c, x, y, s, fill, knot) {
    c.save(); c.translate(x, y); c.scale(s, s);
    c.fillStyle = fill;
    for (const d of [-1, 1]) {
      c.beginPath(); c.moveTo(0, 0);
      c.bezierCurveTo(d * 8, -5, d * 18, -13, d * 24, -10);
      c.quadraticCurveTo(d * 27, 0, d * 24, 10);
      c.bezierCurveTo(d * 18, 13, d * 8, 5, 0, 0);
      c.fill();
    }
    rr(c, -5, -6, 10, 12, 4); c.fillStyle = knot; c.fill();
    c.restore();
  }

  // ---------------------------------------------------------------- 1. Mayordomo holográfico
  function makeButler() {
    return (c, p) => {
      const C = p.color;
      c.lineCap = "round"; c.lineJoin = "round";
      c.save();
      c.translate(0, p.breath * 1.6);

      // Cuello y saco
      c.beginPath(); c.moveTo(130, 228); c.lineTo(128, 276); c.lineTo(150, 298); c.lineTo(172, 276); c.lineTo(170, 228);
      c.fillStyle = INK; c.fill(); c.fillStyle = col(C, 0.1); c.fill(); glow(c, C, 1.2, 0.6);
      c.beginPath(); c.moveTo(22, 366);
      c.bezierCurveTo(26, 308, 70, 292, 124, 274); c.lineTo(150, 302); c.lineTo(176, 274);
      c.bezierCurveTo(230, 292, 274, 308, 278, 366); c.closePath();
      c.fillStyle = INK; c.fill(); c.fillStyle = col(C, 0.14); c.fill(); glow(c, C);
      c.beginPath(); c.moveTo(126, 278); c.lineTo(150, 356); c.lineTo(174, 278); c.lineTo(150, 302); c.closePath();
      c.fillStyle = col(C, 0.34); c.fill();
      mirror(c, () => {
        c.beginPath(); c.moveTo(124, 275); c.lineTo(102, 308); c.lineTo(119, 315); c.lineTo(150, 360);
        glow(c, C, 1.4, 0.8);
      });
      c.fillStyle = INK;
      for (const y of [318, 335]) { c.beginPath(); c.arc(150, y, 2, 0, TAU); c.fill(); }

      // Cabeza
      c.save();
      c.translate(150, 238); c.rotate(p.tilt); c.scale(1 + p.lean * 0.05, 1 + p.lean * 0.05); c.translate(-150, -238);
      c.translate(p.lx * 3, p.ly * 2 + p.lean * 3 + p.mouth * 1.2);
      mirror(c, () => { c.beginPath(); c.ellipse(97, 162, 6, 12, 0.1, 0, TAU); c.fillStyle = INK; c.fill(); glow(c, C, 1.2, 0.7); });
      c.beginPath(); c.moveTo(98, 138);
      c.bezierCurveTo(96, 190, 108, 222, 132, 240 + p.mouth * 3);
      c.quadraticCurveTo(150, 250 + p.mouth * 4, 168, 240 + p.mouth * 3);
      c.bezierCurveTo(192, 222, 204, 190, 202, 138);
      c.bezierCurveTo(202, 66, 98, 66, 98, 138);
      c.fillStyle = INK; c.fill(); c.fillStyle = col(C, 0.16); c.fill(); glow(c, C);

      // Cabello peinado hacia atrás
      c.beginPath(); c.moveTo(97, 150);
      c.bezierCurveTo(86, 98, 110, 64, 156, 66);
      c.bezierCurveTo(198, 66, 214, 100, 203, 150);
      c.bezierCurveTo(200, 128, 194, 112, 180, 102);
      c.bezierCurveTo(160, 112, 130, 108, 116, 100);
      c.bezierCurveTo(106, 114, 100, 130, 97, 150);
      c.fillStyle = INK; c.fill(); c.fillStyle = col(C, 0.42); c.fill(); glow(c, C, 1.3);
      for (const d of [0, 1, 2]) {
        c.beginPath(); c.moveTo(119 + d * 5, 99 - d * 5);
        c.bezierCurveTo(138 + d * 4, 102 - d * 9, 166, 98 - d * 8, 186 + d * 2, 100 - d * 3);
        c.strokeStyle = col(C, 0.5); c.lineWidth = 1; c.stroke();
      }

      // Cejas, ojos y nariz
      const by = 141 - p.brow * 6;
      c.strokeStyle = col(C); c.lineWidth = 3.2;
      c.beginPath(); c.moveTo(112, by + 3); c.quadraticCurveTo(125, by - 5, 139, by + 1); c.stroke();
      c.beginPath(); c.moveTo(161, by + 1 - p.holo * 3); c.quadraticCurveTo(175, by - 6 - p.holo * 4, 188, by + 2 - p.holo * 2); c.stroke();
      const open = Math.max(0.04, p.eye * (1 - p.blink));
      for (const x of [126, 174]) {
        c.save();
        c.beginPath(); c.moveTo(x - 13, 160);
        c.quadraticCurveTo(x, 160 - 15 * open, x + 13, 160);
        c.quadraticCurveTo(x, 160 + 11 * open, x - 13, 160);
        c.fillStyle = col(C, 0.3); c.fill(); c.strokeStyle = col(C); c.lineWidth = 1.5; c.stroke();
        c.clip();
        c.beginPath(); c.arc(x + p.lx * 6, 159 + p.ly * 3.5, 5.6, 0, TAU); c.fillStyle = "#f4fbff"; c.fill();
        c.beginPath(); c.arc(x + p.lx * 6, 159 + p.ly * 3.5, 2.5, 0, TAU); c.fillStyle = INK; c.fill();
        c.restore();
      }
      c.beginPath(); c.moveTo(151, 164); c.lineTo(145, 191); c.quadraticCurveTo(150, 196, 157, 191);
      c.strokeStyle = col(C, 0.7); c.lineWidth = 1.4; c.stroke();

      // Boca y bigote
      const m = p.mouth;
      if (m > 0.04) {
        c.beginPath(); c.ellipse(150, 219 + m * 3, 13 - m * 2, 1.5 + m * 8.5, 0, 0, TAU);
        c.fillStyle = "#050d18"; c.fill(); c.strokeStyle = col(C); c.lineWidth = 1.5; c.stroke();
      } else {
        c.beginPath(); c.moveTo(137, 218); c.quadraticCurveTo(150, 223, 163, 217);
        c.strokeStyle = col(C); c.lineWidth = 1.8; c.stroke();
      }
      mirror(c, () => {
        c.beginPath(); c.moveTo(150, 204);
        c.bezierCurveTo(141, 198, 128, 202, 117, 212 - m * 1.5);
        c.bezierCurveTo(130, 213, 142, 212, 150, 208);
        c.closePath(); c.fillStyle = col(C, 0.9); c.fill();
      });

      // Monóculo: su rasgo propio. Gira al pensar.
      c.beginPath(); c.arc(174, 159, 21, 0, TAU);
      c.fillStyle = col(C, 0.1); c.fill(); glow(c, C, 2);
      c.save(); c.translate(174, 159); c.rotate(p.spin);
      for (let i = 0; i < 12; i++) {
        c.rotate(TAU / 12);
        c.beginPath(); c.moveTo(24, 0); c.lineTo(i % 3 ? 26.5 : 30, 0);
        c.strokeStyle = col(C, 0.9); c.lineWidth = 1.5; c.stroke();
      }
      c.restore();
      c.beginPath(); c.moveTo(194, 168); c.bezierCurveTo(216, 196, 206, 250, 194, 286);
      c.strokeStyle = col(C, 0.5); c.lineWidth = 1; c.stroke();
      c.restore();

      bowTie(c, 150, 289, 1, "#f0f8ff", col(C));
      c.restore();

      // Cubo holográfico al pensar
      if (p.holo > 0.02) {
        c.save(); c.globalAlpha = p.holo; c.translate(250, 84 + p.breath * 3);
        const pts = [];
        for (const x of [-1, 1]) for (const y of [-1, 1]) for (const z of [-1, 1]) {
          const a = p.spin * 0.8, X = x * Math.cos(a) - z * Math.sin(a), Z = x * Math.sin(a) + z * Math.cos(a);
          pts.push([X * 15, (y * 0.9 + Z * 0.35) * 15, x, y, z]);
        }
        c.beginPath();
        for (let i = 0; i < 8; i++) for (let j = i + 1; j < 8; j++) {
          const d = (pts[i][2] !== pts[j][2]) + (pts[i][3] !== pts[j][3]) + (pts[i][4] !== pts[j][4]);
          if (d === 1) { c.moveTo(pts[i][0], pts[i][1]); c.lineTo(pts[j][0], pts[j][1]); }
        }
        glow(c, C, 1.4); c.restore();
      }
      openHand(c, 244, lerp(400, 248, p.hand), 1.05, "#f0f8ff", col(C), p.hand);

      // Líneas de barrido: recortan el dibujo, así también se ven sobre fondo transparente
      c.save();
      c.globalCompositeOperation = "destination-out"; c.fillStyle = "rgba(0,0,0,.17)";
      for (let y = (p.t * 9) % 4; y < H; y += 4) c.fillRect(0, y, W, 1);
      c.restore();
    };
  }

  // ---------------------------------------------------------------- 2. Robot compacto
  function makeRobot() {
    return (c, p) => {
      const C = p.color, shell = "#e6edf5", shade = "#a9b9cb", glass = "#0a1829";
      c.lineCap = "round";
      c.beginPath(); c.ellipse(150, 347, 46 - p.breath * 4, 6, 0, 0, TAU); c.fillStyle = "rgba(0,0,0,.32)"; c.fill();
      c.save(); c.translate(0, p.breath * 4);

      const body = c.createLinearGradient(100, 240, 200, 330);
      body.addColorStop(0, "#f8fbff"); body.addColorStop(0.6, shell); body.addColorStop(1, shade);
      c.beginPath(); c.ellipse(150, 280, 47, 51, 0, 0, TAU); c.fillStyle = body; c.fill();
      c.beginPath(); c.arc(150, 292, 11, 0, TAU); c.fillStyle = glass; c.fill();
      c.beginPath(); c.arc(150, 292, 5.5 + p.mouth * 3, 0, TAU); c.fillStyle = col(C); c.fill();

      // Manos flotantes
      c.fillStyle = shell;
      c.beginPath(); c.ellipse(84, 288 - p.breath * 3, 13, 17, 0.25, 0, TAU); c.fill();
      c.save(); c.globalAlpha = 1 - p.hand;
      c.beginPath(); c.ellipse(216, 288 - p.breath * 3, 13, 17, -0.25, 0, TAU); c.fill(); c.restore();
      openHand(c, lerp(216, 246, p.hand), lerp(288, 262, p.hand), 0.95, shell, "#5f7389", p.hand);

      // Cabeza
      c.save();
      c.translate(150, 228); c.rotate(p.tilt * 1.7); c.scale(1 + p.lean * 0.05, 1 + p.lean * 0.05); c.translate(-150, -228);
      mirror(c, () => {
        // Orejas-sensor: se abren y se iluminan al escuchar
        const x = 62 - p.ears * 7;
        rr(c, x - 9, 126, 22, 46, 11); c.fillStyle = shade; c.fill();
        rr(c, x - 5, 134, 8, 30, 4); c.fillStyle = col(C, 0.45 + p.ears * 0.55); c.fill();
        for (const k of [0, 1]) {
          const a = p.ears * (0.55 + 0.45 * Math.sin(p.t * 5 - k * 1.3));
          c.beginPath(); c.arc(x - 4, 149, 20 + k * 10, Math.PI * 0.76, Math.PI * 1.24);
          c.strokeStyle = col(C, Math.max(0, a)); c.lineWidth = 2.5; c.stroke();
        }
      });
      const head = c.createLinearGradient(90, 78, 210, 225);
      head.addColorStop(0, "#ffffff"); head.addColorStop(0.55, shell); head.addColorStop(1, shade);
      rr(c, 66, 78, 168, 142, 62); c.fillStyle = head; c.fill();
      rr(c, 82, 98, 136, 104, 46); c.fillStyle = glass; c.fill();
      c.save(); c.clip();
      c.beginPath(); c.ellipse(112, 100, 52, 20, -0.25, 0, TAU); c.fillStyle = "rgba(255,255,255,.09)"; c.fill();
      c.restore();

      const open = Math.max(0.07, p.eye * (1 - p.blink));
      for (const s of [-1, 1]) {
        const x = 150 + s * 29 + p.lx * 11, y = 141 + p.ly * 10, h = 31 * open;
        c.save(); c.translate(x, y); c.rotate(s * p.brow * -0.1);
        rr(c, -14, -h / 2 - 4, 28, h + 8, 14); c.fillStyle = col(C, 0.16); c.fill();
        rr(c, -10, -h / 2, 20, h, 10); c.fillStyle = col(C); c.fill();
        if (open > 0.5) { c.beginPath(); c.arc(3.5, -h / 4, 3.2, 0, TAU); c.fillStyle = "#fff"; c.fill(); }
        c.restore();
      }
      const mx = 150 + p.lx * 7, my = 179 + p.ly * 5, m = p.mouth;
      if (m > 0.04) {
        rr(c, mx - 13 + m * 2, my - 2 - m * 7, 26 - m * 4, 4 + m * 15, 10); c.fillStyle = col(C); c.fill();
      } else {
        c.beginPath(); c.moveTo(mx - 10, my);
        c.quadraticCurveTo(mx, my + lerp(8, 0, Math.max(p.hand, p.holo)), mx + 10, my);
        c.strokeStyle = col(C); c.lineWidth = 3.5; c.stroke();
      }
      c.restore();
      bowTie(c, 150, 238, 0.82, "#1d3f66", col(C));

      if (p.holo > 0.02) {
        for (let i = 0; i < 3; i++) {
          const a = p.spin * 1.2 + (i * TAU) / 3;
          c.beginPath(); c.arc(150 + Math.cos(a) * 32, 52 + Math.sin(a) * 9, 5 + Math.sin(a) * 1.8, 0, TAU);
          c.fillStyle = col(C, p.holo * (0.65 + Math.sin(a) * 0.35)); c.fill();
        }
      }
      c.restore();
    };
  }

  // ---------------------------------------------------------------- 3. Rostro de partículas
  function makeParticles() {
    const N = 2100, pts = [], golden = Math.PI * (3 - Math.sqrt(5));
    const face = [];
    const add = (n, fn, tag = "", bright = 1) => {
      for (let i = 0; i < n; i++) { const [x, y, z] = fn(i / n, i); face.push({ x, y, z, tag, bright }); }
    };
    const halfWidth = (y) => (y < -0.1 ? 0.74 * Math.sqrt(Math.max(0, 1 - ((y + 0.1) / 0.95) ** 2))
                                       : 0.74 * Math.pow(Math.max(0, 1 - ((y + 0.1) / 1.14) ** 2.3), 0.62));
    add(190, (u) => { const y = -1.04 + u * 2.07, s = face.length % 2 ? 1 : -1; return [s * halfWidth(y), y, 0]; }, "", 0.8);
    for (const s of [-1, 1]) {
      add(70, (u) => [s * 0.31 + Math.cos(u * TAU) * 0.16, -0.14 + Math.sin(u * TAU) * 0.075, 0.5], "eye");
      add(34, (u, i) => { const r = 0.052 * Math.sqrt(u); return [s * 0.31 + Math.cos(i * golden) * r, -0.14 + Math.sin(i * golden) * r, 0.54]; }, "iris");
      add(44, (u) => [s * (0.13 + u * 0.36), -0.33 - Math.sin(u * Math.PI) * 0.055, 0.48], "brow");
    }
    add(44, (u) => [-0.015 - u * 0.04, -0.08 + u * 0.36, 0.56 + u * 0.14]);
    add(26, (u) => [-0.1 + u * 0.2, 0.3 + Math.sin(u * Math.PI) * 0.04, 0.6]);
    add(75, (u) => [-0.23 + u * 0.46, 0.53 - Math.sin(u * Math.PI) * 0.035, 0.5], "up");
    add(75, (u) => [-0.23 + u * 0.46, 0.53 + Math.sin(u * Math.PI) * 0.05, 0.5], "low");
    // Piel: líneas de contorno curvadas por el volumen de la cara, como un escaneo 3D
    const total = N - face.length, ROWS = 34;
    const widths = Array.from({ length: ROWS }, (_, r) => halfWidth(-1 + (r + 0.5) * (2 / ROWS)));
    const sum = widths.reduce((m, v) => m + v, 0);
    for (let r = 0; r < ROWS; r++) {
      const y0 = -1 + (r + 0.5) * (2 / ROWS), n = Math.round((widths[r] / sum) * total);
      for (let i = 0; i < n && face.length < N; i++) {
        const u = ((i + 0.5) / n) * 2 - 1;
        const round = Math.sqrt(1 - u * u) * Math.sqrt(Math.max(0, 1 - (y0 / 1.06) ** 2));
        const x = Math.sin((u * Math.PI) / 2) * widths[r];
        const nose = Math.exp(-((x / 0.09) ** 2) - ((y0 - 0.14) / 0.2) ** 2);
        const z = 0.5 * round + 0.16 * nose, y = y0 + z * 0.16;
        const onFeature = (Math.abs(Math.abs(x) - 0.31) < 0.19 && Math.abs(y + 0.14) < 0.1)
                       || (Math.abs(x) < 0.26 && Math.abs(y - 0.53) < 0.1);
        face.push({ x, y, z, tag: "skin", bright: onFeature ? 0.06 : 0.34 + (1 - round) * 0.28 + nose * 0.25 });
      }
    }
    while (face.length < N) face.push({ ...face[face.length - ROWS] });
    const fingers = [[-0.2, 0.36], [-0.07, 0.46], [0.06, 0.44], [0.19, 0.32]];
    for (let i = 0; i < N; i++) {
      const y = 1 - (i / (N - 1)) * 2, r = Math.sqrt(1 - y * y), a = golden * i;
      const q = { ...face[i], sx: Math.cos(a) * r, sy: y, sz: Math.sin(a) * r, delay: Math.random() * 0.45, hand: null };
      if (q.tag === "skin" && i % 4 === 0) { // una cuarta parte de la "piel" forma la mano al pedir permiso
        const k = Math.random();
        if (k < 0.4) q.hand = [(Math.random() - 0.5) * 0.46, 0.02 + Math.random() * 0.4];
        else if (k < 0.88) { const f = fingers[(Math.random() * 4) | 0]; q.hand = [f[0] + (Math.random() - 0.5) * 0.08, -Math.random() * f[1]]; }
        else { const u = Math.random(); q.hand = [-0.22 - u * 0.2, 0.24 - u * 0.26]; }
      }
      pts.push(q);
    }

    return (c, p) => {
      const C = p.color, R = 102, cx = 150, cy = 172 + p.breath * 2;
      const g = c.createRadialGradient(cx, cy, 10, cx, cy, 150);
      g.addColorStop(0, col(C, 0.16)); g.addColorStop(1, col(C, 0));
      c.fillStyle = g; c.fillRect(0, 0, W, H);

      const rot = p.slow, cr = Math.cos(rot), sr = Math.sin(rot);
      const yaw = p.lx * 0.42 + Math.sin(p.t * 0.7) * 0.06, cyw = Math.cos(yaw), syw = Math.sin(yaw);
      const pitch = p.ly * 0.25, ct = Math.cos(p.tilt), st = Math.sin(p.tilt);
      const zoom = 1 + p.lean * 0.07, open = Math.max(0.05, p.eye * (1 - p.blink));

      for (const q of pts) {
        let f = Math.min(1, Math.max(0, (p.face * 1.45 - q.delay)));
        f = f * f * (3 - 2 * f);
        const ox = q.sx * cr - q.sz * sr, oz = q.sx * sr + q.sz * cr, oy = q.sy;
        let { x, y, z } = q;
        if (q.tag === "eye") y = -0.14 + (y + 0.14) * open;
        else if (q.tag === "iris") { y = -0.14 + (y + 0.14) * Math.min(1, open) + p.ly * 0.03; x += p.lx * 0.07; }
        else if (q.tag === "brow") y -= p.brow * 0.07;
        else if (q.tag === "up") y -= p.mouth * 0.05 * (1 - (x / 0.25) ** 2);
        else if (q.tag === "low") y += p.mouth * 0.2 * (1 - (x / 0.25) ** 2);
        let fx = x * cyw + z * syw, fz = z * cyw - x * syw, fy = y + z * pitch;
        [fx, fy] = [fx * ct - fy * st, fx * st + fy * ct];
        let X = cx + lerp(ox * 0.86, fx * 1.12 * zoom, f) * R;
        let Y = cy + lerp(oy * 0.86, fy * 1.12 * zoom, f) * R;
        let bright = lerp(0.2 + ((oz + 1) / 2) * 0.7, q.bright * (0.75 + fz * 0.4), f);
        if (q.hand && p.hand > 0.01) {
          X = lerp(X, 252 + q.hand[0] * 88, p.hand); Y = lerp(Y, 268 + q.hand[1] * 88, p.hand);
          bright = lerp(bright, 0.95, p.hand);
        }
        if (p.holo > 0.01 && q.tag === "skin") { // al pensar, la "piel" fluye alrededor
          X += Math.sin(p.t * 2 + q.sy * 7) * 7 * p.holo; Y += Math.cos(p.t * 1.7 + q.sx * 7) * 5 * p.holo;
        }
        const s = 0.9 + bright * 1.2;
        c.fillStyle = col(C, Math.min(1, bright));
        c.fillRect(X - s / 2, Y - s / 2, s, s);
      }
    };
  }

  const KINDS = { mayordomo: makeButler, robot: makeRobot, particulas: makeParticles };

  // Movimiento común a todos los personajes (2D y 3D): estados, mirada, parpadeo, respiración y boca
  function createRig(render) {
    let target = STATES.idle, wanted = 0, raf = 0, last = 0, nextBlink = 2, blinkAt = -1, nextLook = 2, wx = 0, wy = 0;
    const p = { ...STATES.idle, color: [...STATES.idle.color], mouth: 0, blink: 0, breath: 0, spin: 0, slow: 0, t: 0, calm: false };

    function frame(now) {
      raf = requestAnimationFrame(frame);
      if (now - last < 31) return; // ~30 fps: se ve fluido y deja la GPU libre para el modelo
      const dt = Math.min(0.1, (now - last) / 1000); last = now; p.t += dt;
      const k = 1 - Math.exp(-dt * 7), calm = reduced.matches;
      p.calm = calm;

      if (p.t > nextLook) { // mira alrededor de vez en cuando
        wx = (Math.random() - 0.5) * 0.9; wy = (Math.random() - 0.5) * 0.4;
        nextLook = p.t + 1.6 + Math.random() * 2.6;
      }
      const roam = calm || target !== STATES.idle ? 0 : 1;
      for (const key of Object.keys(BASE)) {
        const goal = target[key] + (key === "lx" ? wx * roam : key === "ly" ? wy * roam : 0);
        p[key] = lerp(p[key], goal, k);
      }
      p.color = p.color.map((v, i) => lerp(v, target.color[i], k));
      p.mouth = lerp(p.mouth, wanted, 1 - Math.exp(-dt * (wanted > p.mouth ? 30 : 16)));
      if (p.t > nextBlink) { blinkAt = p.t; nextBlink = p.t + 2.2 + Math.random() * 3.4; }
      const b = (p.t - blinkAt) / 0.2;
      p.blink = blinkAt >= 0 && b < 1 ? Math.sin(b * Math.PI) : 0;
      p.breath = calm ? 0 : Math.sin(p.t * 1.7);
      p.spin += calm ? 0 : dt * (0.25 + p.holo * 2.6);
      p.slow += calm ? 0 : dt * 0.22;
      render(p);
    }
    raf = requestAnimationFrame(frame);

    return {
      set(state) { target = STATES[state] || STATES.idle; if (state !== "speaking") wanted = 0; },
      level(v) { wanted = Math.min(1, Math.max(0, v)); },
      destroy() { cancelAnimationFrame(raf); },
    };
  }

  function create(canvas, kind) {
    const c = canvas.getContext("2d");
    const draw = (KINDS[kind] || makeButler)();
    return createRig((p) => {
      const dpr = Math.min(2, window.devicePixelRatio || 1), w = canvas.clientWidth, h = canvas.clientHeight;
      if (!w || !h) return;
      if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
        canvas.width = Math.round(w * dpr); canvas.height = Math.round(h * dpr);
      }
      const s = Math.min(w / W, h / H);
      c.setTransform(1, 0, 0, 1, 0, 0);
      c.clearRect(0, 0, canvas.width, canvas.height);
      c.setTransform(dpr * s, 0, 0, dpr * s, (dpr * (w - W * s)) / 2, (dpr * (h - H * s)) / 2);
      draw(c, p);
    });
  }

  window.JarvisCharacters = { create, createRig, kinds: Object.keys(KINDS), states: Object.keys(STATES) };
})();
