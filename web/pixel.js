// Asistente en pixel art: mayordomo holográfico, varios fondos y tablero de campanillas.
// Todo se dibuja con código (sin librerías ni imágenes).
// Uso:  const p = JarvisPixel.create(canvas, { scene: true });
//       p.set("idle" | "listening" | "thinking" | "waiting" | "speaking");
//       p.level(0..1)      // volumen de la voz: mueve la boca
//       p.ring("correo")   // suena la campanilla de esa herramienta ("" = ninguna)
//       p.background("trabajo" | "volcanes" | "espacio" | "red" | "despacho")
//       p.character("mayordomo" | "persona" | "persona-audifonos")
//       p.rename("Odelan") // cambia el nombre de la placa
(() => {
  const FPS = 12; // pocos cuadros por segundo: se ve como pixel art y casi no gasta
  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)");

  // Tonos del holograma, de oscuro a claro (el 0 es transparente el 7 es latón y el 8 y el 9 son el vino del moño)
  const RAMPS = {
    idle:      ["#0e1f4d", "#1c4284", "#2f78b8", "#58b4dc", "#9be3f2", "#eefcff"],
    listening: ["#0a2c3c", "#12595c", "#1f9079", "#4fcb98", "#a0f0bd", "#f1fff2"],
    thinking:  ["#1f1552", "#40309a", "#6a55cf", "#9c8bf0", "#cbc0ff", "#f7f3ff"],
    waiting:   ["#43182d", "#83383a", "#c4683a", "#f09c48", "#ffd083", "#fff6da"],
    speaking:  ["#0c2358", "#18569c", "#2793d2", "#57cdf0", "#a6f2fa", "#f4ffff"],
  };
  const BRASS = "#f2bd5b";
  const BELLS = ["correo", "agenda", "internet", "mac", "memoria", "recordatorio"];
  const ICONS = {
    correo:       ["#########", "##.....##", "#.#...#.#", "#..#.#..#", "#...#...#", "#.......#", "#########"],
    agenda:       [".#.....#.", "#########", "#########", "#.......#", "#.#.#.#.#", "#.......#", "#.#.#...#", "#########"],
    internet:     ["..#####..", ".#..#..#.", "#..#.#..#", "#########", "#..#.#..#", ".#..#..#.", "..#####.."],
    mac:          ["#########", "#.......#", "#.......#", "#.......#", "#########", "...###...", "..#####.."],
    memoria:      ["####.####", "#...#...#", "#...#...#", "#...#...#", "#...#...#", "####.####", "....#...."],
    recordatorio: ["..#####..", ".#..#..#.", "#...#...#", "#...###.#", "#.......#", ".#.....#.", "..#####.."],
  };
  // Letras de la placa (5 × 5). Para otro nombre, agrega aquí las letras que falten.
  const FONT = {
    A: [".###.", "##.##", "#####", "##.##", "##.##"], D: ["####.", "##.##", "##.##", "##.##", "####."],
    E: ["#####", "##...", "####.", "##...", "#####"], I: ["####", ".##.", ".##.", ".##.", "####"],
    L: ["##...", "##...", "##...", "##...", "#####"], N: ["##..#", "###.#", "#####", "##.##", "##..#"],
    O: [".###.", "##.##", "##.##", "##.##", ".###."], R: ["####.", "##.##", "####.", "##.#.", "##.##"],
    S: [".####", "##...", ".###.", "...##", "####."], T: ["#####", ".###.", ".###.", ".###.", ".###."],
    V: ["##.##", "##.##", "##.##", ".###.", "..#.."], J: ["..###", "...##", "...##", "##.##", ".###."],
  };

  // Relleno sin suavizado, para que los bordes sean de pixeles enteros
  function polygon(points, plot) {
    const ys = points.map((p) => p[1]);
    for (let y = Math.floor(Math.min(...ys)); y <= Math.max(...ys); y++) {
      const hits = [];
      for (let i = 0; i < points.length; i++) {
        const [x1, y1] = points[i], [x2, y2] = points[(i + 1) % points.length];
        if ((y1 <= y && y2 > y) || (y2 <= y && y1 > y)) hits.push(x1 + ((y - y1) / (y2 - y1)) * (x2 - x1));
      }
      hits.sort((a, b) => a - b);
      for (let i = 0; i + 1 < hits.length; i += 2) {
        for (let x = Math.round(hits[i]); x <= Math.round(hits[i + 1]); x++) plot(x, y);
      }
    }
  }
  function ellipse(cx, cy, rx, ry, plot) {
    for (let y = -ry; y <= ry; y++) {
      const half = Math.round(rx * Math.sqrt(Math.max(0, 1 - (y * y) / ((ry + 0.4) * (ry + 0.4)))));
      for (let x = -half; x <= half; x++) plot(cx + x, cy + y);
    }
  }
  function line(x1, y1, x2, y2, plot) {
    const n = Math.max(Math.abs(x2 - x1), Math.abs(y2 - y1), 1);
    for (let i = 0; i <= n; i++) plot(Math.round(x1 + ((x2 - x1) * i) / n), Math.round(y1 + ((y2 - y1) * i) / n));
  }

  // ---------------------------------------------------------------- mayordomo
  const SW = 136, SH = 134, CX = 66;

  function drawButler(b, s) {
    b.fill(0);
    let dy = 0, dx = 0;
    const ink = (tone, dither) => (x, y) => {
      x = Math.round(x + dx); y = Math.round(y + dy);
      if (x < 0 || y < 0 || x >= SW || y >= SH || (dither && (x + y) & 1)) return;
      b[y * SW + x] = tone;
    };
    const at = (pts) => pts.map(([x, y]) => [CX + x, y]);
    const flip = (pts) => pts.map(([x, y]) => [-x, y]);
    const poly = (pts, tone, dither) => polygon(at(pts), ink(tone, dither));
    const both = (pts, tone, tone2 = tone) => { poly(pts, tone); poly(flip(pts), tone2); };
    const oval = (x, y, rx, ry, tone, dither) => ellipse(CX + x, y, rx, ry, ink(tone, dither));
    const rect = (x, y, w, h, tone) => { for (let j = 0; j < h; j++) for (let i = 0; i < w; i++) ink(tone)(CX + x + i, y + j); };
    const stroke = (x1, y1, x2, y2, tone) => line(CX + x1, y1, CX + x2, y2, ink(tone));

    // Saco, con luz desde la izquierda
    dy = s.breath;
    poly([[-48, 134], [-46, 117], [-39, 108], [-14, 98], [14, 98], [39, 108], [46, 117], [48, 134]], 2);
    poly([[-48, 134], [-46, 117], [-39, 108], [-26, 103], [-34, 113], [-36, 134]], 3);
    poly([[-36, 134], [-34, 113], [-26, 103], [-22, 101], [-29, 114], [-31, 134]], 3, true);
    stroke(-45, 116, -38, 108, 5); stroke(-38, 108, -20, 100, 5);
    stroke(30, 118, 32, 133, 1); stroke(-30, 118, -32, 133, 1);
    // Camisa, chaleco y solapas
    poly([[-12, 97], [12, 97], [8, 134], [-8, 134]], 6);
    poly([[-9, 113], [0, 121], [9, 113], [12, 134], [-12, 134]], 3);
    stroke(-9, 113, 0, 121, 5); stroke(0, 121, 9, 113, 4);
    rect(-1, 125, 2, 2, 7); rect(-1, 130, 2, 2, 7);
    both([[-11, 96], [-25, 109], [-18, 112], [-22, 115], [-10, 134], [-6, 134], [-13, 112]], 4, 3);
    stroke(-11, 97, -25, 109, 6); stroke(-22, 115, -10, 133, 5); stroke(11, 97, 25, 109, 5); stroke(22, 115, 10, 133, 4);
    // Pañuelo
    poly([[24, 119], [33, 119], [32, 114], [29, 117], [27, 112], [25, 116]], 6); stroke(23, 120, 34, 120, 1);
    // Cuello
    rect(-8, 84, 16, 14, 4); rect(2, 84, 6, 14, 3); rect(-8, 88, 16, 3, 3);
    both([[-9, 91], [-13, 100], [-3, 102], [-1, 97]], 6, 5);

    // Moño
    both([[0, 103], [-5, 99], [-14, 96], [-16, 99], [-16, 108], [-14, 111], [-5, 107]], 8, 8);
    stroke(-14, 97, -5, 100, 9); stroke(14, 97, 5, 100, 9); stroke(-13, 108, -5, 105, 1); stroke(13, 108, 5, 105, 1);
    rect(-3, 99, 6, 8, 9); rect(0, 100, 3, 7, 8); rect(-3, 107, 6, 1, 1);

    // Cabeza
    dy = s.breath + s.headY; dx = s.headX;
    oval(-22, 64, 3, 6, 4); oval(22, 64, 3, 6, 3); rect(-23, 62, 2, 4, 3); rect(22, 62, 2, 4, 2);
    const jaw = s.mouth > 1 ? 1 : 0;
    const face = [[-20, 46], [-21, 66], [-18, 77], [-11, 87 + jaw], [-5, 91 + jaw], [5, 91 + jaw], [11, 87 + jaw], [18, 77], [21, 66], [20, 46]];
    oval(0, 45, 21, 14, 2);
    poly(face, 5);
    rect(-17, 42, 34, 6, 5); rect(11, 42, 7, 6, 4);
    poly([[12, 46], [14, 62], [10, 76], [3, 91 + jaw], [5, 91 + jaw], [11, 87 + jaw], [18, 77], [21, 66], [20, 46]], 4);
    poly([[9, 60], [13, 60], [10, 76], [4, 89], [1, 89], [7, 76]], 4, true);
    poly([[-15, 68], [-9, 72], [-13, 78], [-17, 75]], 4, true);
    rect(-16, 67, 5, 1, 6);
    // Cabello peinado hacia atrás, con canas
    poly([[-22, 60], [-24, 47], [-21, 36], [-12, 28], [2, 25], [15, 29], [23, 38], [24, 50], [22, 60], [19, 54], [17, 46], [8, 42],
      [-6, 43], [-11, 39], [-17, 48], [-19, 55]], 2);
    poly([[-11, 39], [-12, 33], [0, 27], [12, 29], [20, 36], [12, 34], [2, 33]], 3);
    stroke(-11, 38, -4, 31, 5); stroke(-4, 31, 6, 28, 5); stroke(-8, 40, 0, 34, 4); stroke(0, 34, 12, 34, 4);
    stroke(-3, 41, 5, 37, 4); stroke(5, 37, 17, 41, 4); stroke(-20, 42, -14, 34, 4);
    both([[-22, 60], [-23, 50], [-19, 49], [-19, 56]], 6, 5); stroke(-21, 53, -20, 58, 3); stroke(21, 53, 20, 58, 3);

    // Cejas y ojos
    const brow = 55 - s.brow;
    stroke(-15, brow + 1, -12, brow, 2); stroke(-12, brow, -6, brow + 1, 2); stroke(-13, brow + 1, -6, brow + 2, 2);
    stroke(6, brow, 12, brow - 1, 2); stroke(12, brow - 1, 15, brow + 1, 2); stroke(6, brow + 1, 13, brow, 2);
    for (const side of [-1, 1]) {
      const ex = side * 10;
      if (s.blink) { rect(ex - 4, 63, 8, 1, 1); rect(ex - 3, 64, 6, 1, 3); continue; }
      rect(ex - 4, 60, 8, 5, 6); rect(ex - 4, 59, 8, 1, 1); rect(ex - 3, 65, 6, 1, 3);
      rect(ex - 1 + s.lookX, 60 + s.lookY, 3, 4, 1); rect(ex - 1 + s.lookX, 60 + s.lookY, 1, 1, 6);
    }
    // Nariz
    stroke(1, 63, 2, 72, 4); rect(-2, 71, 6, 2, 4); rect(-2, 73, 5, 1, 3); rect(-1, 64, 1, 8, 6);
    // Boca y bigote
    if (s.mouth) {
      const h = 1 + s.mouth;
      rect(-5, 80, 10, h, 1); rect(-4, 80, 8, 1, 6); if (h > 3) rect(-3, 79 + h, 6, 1, 3);
      rect(-4, 80 + h, 8, 1, 3);
    } else { rect(-5, 81, 10, 1, 2); rect(-3, 83, 6, 1, 4); }
    both([[0, 75], [-5, 75], [-11, 78], [-15, 75], [-15, 78], [-11, 81], [-5, 80], [0, 78]], 2);
    stroke(-4, 76, -10, 79, 4); rect(-16, 74, 1, 3, 2); rect(15, 74, 1, 3, 2);
    // Monóculo: gira un destello cuando piensa
    for (let a = 0; a < 40; a++) {
      const t = (a / 40) * Math.PI * 2;
      ink(7)(CX + 10 + Math.round(Math.cos(t) * 7.4), 62 + Math.round(Math.sin(t) * 7.4));
    }
    if (s.glint >= 0) {
      const t = (s.glint / 8) * Math.PI * 2, gx = 10 + Math.round(Math.cos(t) * 7.4), gy = 62 + Math.round(Math.sin(t) * 7.4);
      rect(gx - 1, gy, 3, 1, 6); rect(gx, gy - 1, 1, 3, 6);
    } else { rect(13, 57, 1, 2, 6); rect(14, 58, 1, 2, 6); }
    for (let i = 0; i < 24; i++) if (i % 3 < 2) ink(7)(CX + 17 + Math.round(Math.sin((i / 23) * Math.PI) * 5), 66 + i * 2);
    dx = 0; dy = s.breath;

    // Manos según lo que hace
    const glove = (x, y) => {
      oval(x, y, 8, 7, 1); oval(x, y, 7, 6, 6); oval(x + 3, y + 2, 4, 4, 5, true);
      stroke(x - 3, y - 2, x - 3, y + 2, 4); stroke(x, y - 3, x, y + 2, 4); stroke(x + 3, y - 2, x + 3, y + 2, 4);
    };
    const sleeve = (pts, cuff) => { poly(pts, 2); pts.slice(1).forEach((q, i) => stroke(...pts[i], ...q, i < 2 ? 5 : 1)); poly(cuff, 6);
      cuff.forEach((q, i) => stroke(...q, ...cuff[(i + 1) % cuff.length], 3)); };
    if (s.pose === "listening") { // mano junto al oído
      sleeve([[-55, 134], [-44, 96], [-32, 84], [-25, 90], [-33, 104], [-34, 134]], [[-40, 91], [-32, 82], [-24, 88], [-32, 97]]);
      oval(-29, 75, 6, 9, 6); oval(-27, 76, 3, 6, 5, true);
      for (const [x, y] of [[-34, 64], [-31, 61], [-27, 61]]) { rect(x, y, 3, 11, 6); stroke(x + 3, y + 2, x + 3, y + 10, 4); }
      if (s.wave) for (let r = 1; r <= s.wave; r++) { // ondas de sonido
        const x = -41 - r * 5, h = 3 + r * 3;
        stroke(x, 68 - h + 2, x - 2, 68, 5); stroke(x - 2, 68, x, 68 + h - 2, 5);
      }
    } else if (s.pose === "thinking") { // mano en la barbilla
      sleeve([[44, 134], [38, 116], [20, 98], [11, 104], [22, 121], [22, 134]], [[22, 105], [17, 96], [8, 101], [14, 110]]);
      glove(8, 94); rect(-4, 88, 11, 5, 1); rect(-3, 89, 11, 3, 6); rect(-3, 91, 8, 1, 5); // puño e índice doblado bajo la barbilla
    } else if (s.pose === "waiting") { // charola con la petición
      sleeve([[62, 134], [57, 117], [52, 108], [41, 108], [36, 120], [30, 134]], [[39, 112], [40, 106], [55, 106], [56, 112]]);
      glove(47, 102);
      oval(47, 94, 19, 3, 5); oval(47, 93, 17, 2, 6); stroke(30, 96, 64, 96, 7);
      const y = 72 - s.card;
      rect(38, y, 19, 20, 7); rect(39, y + 1, 17, 18, 6);
      stroke(40, y + 3, 47, y + 9, 3); stroke(47, y + 9, 54, y + 3, 3);
      oval(47, y + 12, 3, 3, 7); rect(47, y + 11, 1, 3, 1);
    } else if (s.pose === "speaking") { // mano abierta
      const up = s.mouth > 2 ? -2 : 0;
      sleeve([[-62, 134], [-58, 116], [-50, 106 + up], [-40, 108 + up], [-38, 118], [-32, 134]], [[-56, 111 + up], [-53, 104 + up], [-40, 107 + up], [-41, 113 + up]]);
      oval(-49, 99 + up, 7, 6, 6); oval(-46, 101 + up, 3, 3, 5, true);
      for (const [x1, y1, x2, y2] of [[-54, 96, -59, 88], [-51, 94, -53, 85], [-47, 94, -47, 86], [-43, 97, -38, 92]]) {
        stroke(x1, y1 + up, x2, y2 + up, 6); stroke(x1 + 1, y1 + up, x2 + 1, y2 + up, 6); stroke(x1 + 2, y1 + up, x2 + 2, y2 + up, 4);
      }
    }
  }

  // ---------------------------------------------------------------- personaje a color
  // Los tonos 1 a 6 cambian con el estado (luces y contorno); del 10 en adelante son los colores fijos del personaje.
  function pen(b) {
    let dx = 0, dy = 0;
    const plot = (tone) => (x, y) => {
      x = Math.round(x + dx); y = Math.round(y + dy);
      if (x >= 0 && y >= 0 && x < SW && y < SH) b[y * SW + x] = tone;
    };
    const g = {
      move(x, y) { dx = x; dy = y; },
      poly: (pts, tone) => polygon(pts.map(([x, y]) => [CX + x, y]), plot(tone)),
      both(pts, tone, tone2 = tone) { g.poly(pts, tone); g.poly(pts.map(([x, y]) => [-x, y]), tone2); },
      oval: (x, y, rx, ry, tone) => ellipse(CX + x, y, rx, ry, plot(tone)),
      rect(x, y, w, h, tone) { for (let j = 0; j < h; j++) for (let i = 0; i < w; i++) plot(tone)(CX + x + i, y + j); },
      stroke: (x1, y1, x2, y2, tone) => line(CX + x1, y1, CX + x2, y2, plot(tone)),
      ring(x, y, r, tone) {
        for (let a = 0; a < r * 8; a++) plot(tone)(CX + x + Math.round(Math.cos((a / (r * 8)) * 6.2832) * r), y + Math.round(Math.sin((a / (r * 8)) * 6.2832) * r));
      },
      // Volumen con luz desde arriba a la izquierda y trama en el borde de la sombra
      ball(x, y, rx, ry, base, dark, light) {
        ellipse(CX + x, y, rx, ry, (px, py) => {
          const k = ((px - CX - x) / rx) * 0.55 + ((py - y) / ry) * 0.83;
          plot(k > 0.62 || (k > 0.5 && (px + py) & 1) ? dark : k < -0.78 || (k < -0.66 && (px + py) & 1) ? light : base)(px, py);
        });
      },
    };
    return g;
  }

  // Persona: rizos oscuros, barba corta, chamarra azul brillante y playera blanca
  function drawPerson(b, s, headphones) {
    b.fill(0);
    const g = pen(b);
    const [SKIN, SKIN2, SKIN3, LINE, HAIR, HAIR2, HAIR3, BLUE, BLUE2, BLUE3, NAVY, NAVY2, SHIRT, SHIRT2, BROWN, LIP, LIP2, STUB, SILVER, SILVER2,
      GOLD, PHONE, PHONE2, MOUTH, SHINE] = Array.from({ length: 25 }, (_, i) => i + 10);
    const speckle = (pts, tone) => polygon(pts, (x, y) => { if ((x + y) & 1) g.rect(x, y, 1, 1, tone); });

    // ---- Playera y cuello
    g.move(0, s.breath);
    g.poly([[-50, 134], [-49, 121], [-43, 111], [-18, 100], [18, 100], [43, 111], [49, 121], [50, 134]], BLUE);
    g.poly([[-15, 99], [15, 99], [20, 134], [-20, 134]], SHIRT);
    g.poly([[7, 108], [15, 101], [20, 134], [12, 134]], SHIRT2);
    g.stroke(-10, 113, -6, 121, SHIRT2); g.stroke(-13, 124, -8, 130, SHIRT2); g.stroke(3, 118, 6, 127, SHIRT2);
    g.poly([[-11, 84], [11, 84], [12, 100], [0, 111], [-12, 100]], SKIN);
    g.poly([[-11, 91], [-4, 96], [6, 96], [11, 91], [12, 100], [4, 107], [5, 99], [-11, 95]], SKIN2);
    g.stroke(-4, 104, -1, 106, SKIN2); g.stroke(-13, 100, 0, 112, SHIRT2); g.stroke(13, 100, 0, 112, SHIRT2); g.stroke(-14, 101, 0, 114, SHIRT); g.stroke(14, 101, 0, 114, SHIRT);

    // ---- Chamarra: base, sombra y brillos de tela satinada
    g.poly([[-50, 134], [-49, 121], [-43, 111], [-18, 101], [-15, 110], [-20, 134]], BLUE);
    g.poly([[50, 134], [49, 121], [43, 111], [18, 101], [15, 110], [20, 134]], BLUE);
    g.poly([[50, 134], [49, 121], [43, 111], [32, 107], [37, 119], [34, 134]], BLUE2);
    g.poly([[19, 105], [25, 107], [23, 120], [26, 134], [20, 134], [16, 112]], BLUE2);
    g.poly([[-48, 121], [-42, 112], [-31, 107], [-37, 113], [-41, 121], [-41, 130]], BLUE3);
    g.poly([[-28, 108], [-24, 107], [-27, 117], [-25, 127], [-29, 120]], BLUE3);
    g.poly([[29, 108], [34, 111], [31, 119], [33, 127], [28, 118]], BLUE3);
    g.stroke(-44, 114, -35, 109, SHINE); g.stroke(-43, 119, -42, 124, SHINE); g.stroke(-27, 110, -28, 116, SHINE); g.stroke(30, 110, 31, 115, SHINE);
    g.stroke(-36, 113, -34, 122, BLUE2); g.stroke(-34, 122, -36, 133, BLUE2); g.stroke(37, 114, 36, 133, NAVY);
    for (const side of [-1, 1]) { // cierre
      for (const o of [0, 1]) g.stroke(side * (15 + o), 108, side * (20 + o), 134, NAVY);
      for (let y = 110; y < 134; y += 3) g.rect(Math.round(side * (15.5 + ((y - 108) / 26) * 5)), y, 1, 1, SILVER2);
    }
    // Cuello tejido
    g.both([[-12, 88], [-18, 91], [-22, 102], [-16, 113], [-13, 108], [-15, 99]], NAVY, NAVY);
    for (const side of [-1, 1]) for (const [x1, y1, x2, y2] of [[14, 91, 19, 93], [15, 95, 20, 97], [16, 99, 20, 101], [16, 103, 19, 105]]) g.stroke(side * x1, y1, side * x2, y2, NAVY2);
    // Prendedor con las iniciales OD
    g.rect(28, 112, 13, 9, GOLD); g.rect(29, 113, 11, 7, NAVY);
    for (const [x, rows] of [[31, ["111", "101", "101", "101", "111"]], [35, ["110", "101", "101", "101", "110"]]]) {
      rows.forEach((row, j) => [...row].forEach((bit, n) => { if (bit === "1") g.rect(x + n, 114 + j, 1, 1, 5); }));
    }
    if (headphones) {
      for (const side of [-1, 1]) {
        g.stroke(side * 13, 91, side * 23, 99, NAVY2); g.stroke(side * 13, 90, side * 24, 98, SILVER);
        g.oval(side * 23, 104, 7, 9, NAVY); g.oval(side * 23, 104, 5, 7, NAVY2); g.oval(side * 23, 104, 3, 5, 4); g.oval(side * 23, 104, 1, 3, 6);
      }
    }

    // ---- Cabeza
    g.move(s.headX, s.breath + s.headY);
    const jaw = s.mouth > 1 ? 1 : 0;
    for (const side of [-1, 1]) {
      g.oval(side * 25, 67, 4, 7, side < 0 ? SKIN : SKIN2); g.stroke(side * 26, 63, side * 27, 69, LINE); g.rect(side * 25, 68, 1, 3, SKIN2);
    }
    g.oval(0, 42, 24, 18, HAIR);
    const face = [[-23, 38], [-25, 60], [-25, 75], [-22, 84], [-16, 91 + jaw], [-8, 95 + jaw], [8, 95 + jaw], [16, 91 + jaw], [22, 84], [25, 75], [25, 60], [23, 38]];
    g.poly(face, SKIN);
    g.poly([[19, 40], [21, 63], [20, 76], [13, 88], [4, 95 + jaw], [8, 95 + jaw], [16, 91 + jaw], [22, 84], [25, 75], [25, 60], [23, 40]], SKIN2);
    speckle([[15, 50], [19, 50], [20, 64], [18, 75], [10, 87], [7, 87], [15, 74], [17, 64]], SKIN2);
    g.poly([[-19, 70], [-14, 69], [-9, 72], [-12, 75], [-18, 75]], SKIN3);
    speckle([[-21, 72], [-10, 73], [-12, 78], [-19, 78]], SKIN3);
    g.poly([[-15, 45], [-3, 44], [1, 48], [-11, 51]], SKIN3); speckle([[-17, 44], [2, 44], [4, 51], [-14, 53]], SKIN3);
    // Barba corta: puntos sueltos, para que no parezca una barba cerrada
    speckle([[-25, 72], [-22, 74], [-18, 83], [-11, 88], [0, 89], [11, 88], [18, 83], [22, 74], [25, 72], [25, 76], [22, 84], [16, 91 + jaw], [8, 95 + jaw], [-8, 95 + jaw], [-16, 91 + jaw], [-22, 84]], STUB);
    speckle([[-9, 80], [-3, 78], [3, 78], [9, 80], [6, 81], [-6, 81]], STUB);

    // Ojos: párpado marcado, iris café y mirada tranquila
    for (const side of [-1, 1]) {
      const x = side * 12, lx = s.lookX * 2, ly = s.lookY, wide = s.pose === "listening" || s.pose === "waiting" ? 1 : 0;
      g.stroke(x - 5, 61 - wide, x + 5, 61 - wide, SKIN2);
      if (s.blink) { g.rect(x - 6, 66, 12, 2, HAIR); g.rect(x - 4, 68, 8, 1, SKIN2); continue; }
      g.poly([[x - 6, 66], [x - 3, 63 - wide], [x + 3, 63 - wide], [x + 6, 66], [x + 3, 69], [x - 3, 69]], SHIRT);
      g.rect(x - 3 + lx, 63 - wide + ly, 6, 6 + wide, BROWN); g.rect(x - 2 + lx, 64 + ly, 4, 4, HAIR); g.rect(x - 2 + lx, 64 - wide + ly, 2, 2, SHIRT); g.rect(x + 1 + lx, 67 + ly, 1, 1, LIP2);
      g.rect(x - 4, 62 - wide, 8, 1, HAIR); g.rect(x - 6, 63 - wide, 12, 1, HAIR); g.rect(side < 0 ? x - 7 : x + 5, 64, 2, 2, HAIR);
      g.stroke(x - 4, 70, x + 3, 70, SKIN2);
    }
    // Cejas gruesas; al pensar levanta una
    for (const side of [-1, 1]) {
      const y = 56 - s.brow - (s.pose === "thinking" && side > 0 ? 2 : 0);
      g.poly([[side * 6, y], [side * 13, y - 2], [side * 20, y + 2], [side * 13, y + 1], [side * 6, y + 3]], HAIR);
      g.stroke(side * 7, y + 1, side * 13, y - 1, HAIR2);
    }
    // Nariz
    g.stroke(-1, 63, -2, 72, SKIN3); g.stroke(3, 65, 4, 72, SKIN2); g.oval(0, 74, 5, 3, SKIN); g.rect(-2, 72, 3, 2, SKIN3);
    g.rect(4, 73, 2, 3, SKIN2); g.stroke(-5, 76, -3, 77, LINE); g.stroke(3, 77, 5, 76, LINE); g.stroke(-2, 77, 2, 77, SKIN2);
    // Boca
    if (s.mouth) {
      const h = 1 + s.mouth;
      g.rect(-7, 82, 14, 1, LIP); g.rect(-6, 83, 12, h, MOUTH); g.rect(-5, 83, 10, 1, SHIRT); if (h > 3) g.rect(-3, 81 + h, 6, 2, LIP2);
      g.rect(-5, 83 + h, 10, 1, LIP2);
    } else {
      g.rect(-5, 82, 4, 1, LIP); g.rect(1, 82, 4, 1, LIP); g.rect(-7, 83, 14, 1, MOUTH); g.rect(-5, 84, 10, 2, LIP2); g.rect(-3, 86, 6, 1, SKIN2);
      if (s.pose === "thinking") g.rect(6, 82, 2, 1, MOUTH); else { g.rect(-8, 82, 1, 1, MOUTH); g.rect(7, 82, 1, 1, MOUTH); }
    }

    // ---- Cabello: lados cortos y degradados; arriba, rizos sueltos peinados hacia arriba
    for (const side of [-1, 1]) {
      const X = (x, y, w, h, t) => g.rect(side < 0 ? -x - w + 1 : x, y, w, h, t);
      X(21, 40, 4, 9, HAIR); X(22, 49, 3, 6, HAIR); X(23, 55, 2, 3, HAIR);
      for (let y = 48; y < 63; y++) for (let x = 20; x < 25; x++) if ((x + y) & 1 && x > 19 + (y - 48) / 5) X(x, y, 1, 1, HAIR2);
    }
    g.poly([[-23, 47], [-25, 40], [-24, 35], [-26, 32], [-23, 28], [-24, 24], [-19, 23], [-18, 18], [-13, 19], [-10, 14], [-5, 17], [0, 13], [4, 16], [10, 13],
      [13, 17], [19, 17], [20, 22], [25, 25], [23, 29], [26, 34], [24, 38], [24, 49], [20, 49], [18, 46], [14, 48], [11, 45], [7, 47], [3, 43], [-3, 44], [-8, 41],
      [-14, 43], [-18, 41], [-20, 46]], HAIR);
    // Mechón: avanza y cierra la curva hacia la punta
    const lock = (x, y, angle, turn, n, light) => {
      const path = [];
      for (let k = 0; k < n; k++) { path.push([x, y]); x += Math.cos(angle); y += Math.sin(angle); angle += turn * (0.4 + (k / n) * 1.9); }
      path.forEach(([a, c]) => g.rect(a - 1, c - 1, 4, 3, HAIR));
      path.forEach(([a, c], k) => { if (k > 1) g.rect(a, c, 1, 1, light && k > n * 0.35 && k < n * 0.8 ? HAIR3 : HAIR2); });
    };
    for (const [x, y, angle, turn, n, light] of [
      [-18, 38, -2.0, 0.13, 15, 1], [-21, 34, -1.5, 0.1, 9, 0], [-13, 38, -1.8, 0.14, 18, 1], [-8, 37, -1.9, -0.15, 16, 0], [-5, 38, -1.5, 0.14, 19, 1],
      [0, 39, -1.6, -0.14, 17, 0], [4, 39, -1.3, 0.15, 18, 1], [9, 40, -1.4, -0.16, 16, 0], [12, 39, -1.1, 0.15, 18, 0], [16, 41, -1.5, -0.14, 13, 0],
      [20, 37, -1.5, -0.12, 9, 0], [-14, 26, -1.9, 0.24, 10, 1], [-6, 22, -2.1, 0.26, 9, 1], [2, 21, -1.9, 0.27, 9, 1], [10, 22, -1.8, 0.26, 10, 0], [17, 27, -1.9, -0.2, 8, 0],
      [-19, 29, -1.2, 0.2, 7, 0], [-12, 32, -0.5, -0.22, 10, 0], [5, 30, -0.4, -0.24, 11, 0],
    ]) lock(x, y, angle, turn, n, light);
    // Rizos que caen sobre un lado de la frente
    for (const [x, y, angle, turn, n] of [[7, 42, 1.7, -0.2, 8], [12, 43, 1.3, 0.2, 9], [17, 43, 1.7, -0.16, 8], [3, 41, 1.9, 0.2, 6]]) lock(x, y, angle, turn, n, false);
    g.move(0, s.breath);

    // ---- Brazos y manos
    const sleeve = (pts, cuff) => {
      g.poly(pts, BLUE); pts.slice(1).forEach((q, i) => g.stroke(...pts[i], ...q, i < 2 ? BLUE3 : BLUE2));
      g.poly(cuff, NAVY); g.stroke(...cuff[0], ...cuff[3], NAVY2); g.stroke(...cuff[1], ...cuff[2], NAVY2);
    };
    const palm = (x, y, rx, ry) => { g.oval(x, y, rx + 1, ry + 1, LINE); g.oval(x, y, rx, ry, SKIN); g.oval(x + 2, y + 2, rx - 3, ry - 3, SKIN2); g.oval(x, y, rx - 2, ry - 2, SKIN); };
    const finger = (x1, y1, x2, y2) => {
      for (const o of [-1, 3]) g.stroke(x1 + o, y1, x2 + o, y2, LINE);
      g.rect(x2, y2 - 1, 3, 1, LINE);
      for (const o of [0, 1, 2]) g.stroke(x1 + o, y1, x2 + o, y2, o === 0 ? SKIN3 : o === 2 ? SKIN2 : SKIN);
    };
    const watch = (x, y) => { g.rect(x - 6, y, 13, 3, SILVER2); for (let i = -6; i < 7; i += 2) g.rect(x + i, y, 1, 2, SILVER); g.rect(x - 2, y - 1, 5, 5, SILVER); g.rect(x - 1, y, 3, 3, NAVY); };
    const bracelet = (x, y) => { for (let i = -5; i < 6; i++) g.rect(x + i, y + (i & 1), 1, 1, GOLD); };

    if (s.pose === "listening") {
      sleeve([[-60, 134], [-57, 115], [-51, 102], [-39, 102], [-36, 116], [-32, 134]], [[-52, 107], [-50, 98], [-39, 98], [-38, 107]]);
      g.rect(-49, 92, 10, 7, SKIN); g.rect(-41, 92, 2, 7, SKIN2); watch(-45, 94);
      palm(-41, 83, 7, 8); finger(-46, 80, -42, 68); finger(-42, 78, -38, 65); finger(-38, 78, -34, 66); finger(-35, 83, -31, 75);
      for (let n = 1; n <= s.wave; n++) { const x = -49 - n * 4, h = 2 + n * 3; g.stroke(x, 72 - h, x - 2, 72, 5); g.stroke(x - 2, 72, x, 72 + h, 5); }
    } else if (s.pose === "thinking") {
      sleeve([[50, 134], [46, 119], [31, 107], [20, 110], [25, 124], [24, 134]], [[32, 112], [26, 103], [17, 107], [22, 117]]);
      palm(14, 99, 8, 6); bracelet(22, 106);
      g.rect(0, 92, 12, 5, LINE); g.rect(1, 93, 11, 3, SKIN); g.rect(1, 93, 9, 1, SKIN3); // índice bajo la barbilla
      for (const x of [10, 14, 18]) g.stroke(x, 97, x - 1, 102, SKIN2);
    } else if (s.pose === "waiting") {
      sleeve([[64, 134], [61, 121], [56, 112], [42, 112], [36, 122], [29, 134]], [[41, 117], [42, 109], [56, 109], [57, 117]]);
      g.rect(44, 103, 11, 7, SKIN); g.rect(53, 103, 2, 7, SKIN2); bracelet(49, 107);
      palm(49, 98, 8, 8);
      const y = 66 - s.card; // el celular muestra la petición
      g.rect(39, y, 21, 35, NAVY); g.rect(40, y - 1, 19, 37, NAVY); g.rect(40, y, 19, 35, PHONE); g.rect(40, y, 1, 34, PHONE2); g.rect(42, y + 2, 15, 30, 1); g.rect(43, y + 3, 13, 28, 6);
      g.rect(48, y + 3, 3, 1, NAVY);
      g.rect(44, y + 7, 11, 8, 4); g.stroke(44, y + 7, 49, y + 11, 1); g.stroke(49, y + 11, 54, y + 7, 1);
      g.rect(45, y + 18, 9, 1, 3); g.rect(46, y + 20, 7, 1, 3);
      g.rect(44, y + 24, 5, 4, 4); g.rect(51, y + 24, 4, 4, 2); // sí / no
      for (const n of [0, 1, 2]) { const fy = y + 20 + n * 5; g.rect(56, fy - 1, 7, 5, LINE); g.rect(56, fy, 6, 3, SKIN); g.rect(56, fy + 2, 6, 1, SKIN2); }
      g.rect(36, y + 22, 5, 11, LINE); g.rect(37, y + 23, 4, 9, SKIN); g.rect(37, y + 23, 1, 8, SKIN3);
    } else if (s.pose === "speaking") {
      const up = s.mouth > 2 ? -2 : 0;
      sleeve([[-64, 134], [-62, 121], [-57, 112 + up], [-43, 112 + up], [-38, 121], [-31, 134]], [[-58, 117 + up], [-57, 109 + up], [-44, 109 + up], [-43, 117 + up]]);
      g.rect(-56, 102 + up, 11, 8, SKIN); g.rect(-47, 102 + up, 2, 8, SKIN2); watch(-51, 105 + up);
      finger(-57, 93 + up, -62, 83 + up); finger(-54, 91 + up, -57, 79 + up); finger(-50, 91 + up, -51, 78 + up); finger(-46, 92 + up, -45, 81 + up); finger(-44, 98 + up, -38, 91 + up);
      palm(-50, 97 + up, 7, 7); g.stroke(-54, 96 + up, -48, 99 + up, SKIN2);
    }
  }

  const PERSON = ["#e9b28b", "#c98864", "#f8cfaa", "#85483a", "#1d161f", "#4d3a45", "#8a6c73", "#1c70af", "#124a7e", "#489fd6", "#111f3e", "#304a78",
    "#f8f5ee", "#cbd3e4", "#714429", "#ae5b56", "#d88979", "#b98568", "#d9e1ec", "#7c89a1", "#f2bd5b", "#4b8b74", "#2d5c4e", "#572231", "#8fd0f2"];
  const CHARACTERS = {
    mayordomo: { draw: drawButler, colors: [] },
    persona: { draw: (b, s) => drawPerson(b, s, false), colors: PERSON },
    "persona-audifonos": { draw: (b, s) => drawPerson(b, s, true), colors: PERSON },
  };

  // ---------------------------------------------------------------- despacho
  function drawRoom(c, W, H) {
    const R = (x, y, w, h, color) => { c.fillStyle = color; c.fillRect(Math.round(x), Math.round(y), w, h); };
    const mid = Math.floor(W / 2), desk = H - 44, top = 49, half = 54, arch = top + half;
    R(0, 0, W, H, "#3b2b5c");
    for (let y = 4; y < desk; y += 14) for (let x = (Math.floor(y / 14) % 2) * 8 + ((mid % 16) - 16); x < W; x += 16) {
      R(x + 3, y, 1, 7, "#493670"); R(x + 1, y + 2, 5, 1, "#493670"); R(x + 2, y + 1, 3, 3, "#493670"); R(x + 2, y + 6, 3, 1, "#493670");
    }
    // Ventana: marco, cielo, luna y ciudad
    const span = (y, r) => (y >= arch ? r : Math.floor(Math.sqrt(Math.max(0, r * r - (arch - y) * (arch - y)))));
    for (let y = top - 4; y < desk; y++) {
      const o = span(y, half + 4); if (o > 0) R(mid - o, y, o * 2, 1, "#5d3430");
      const f = span(y, half + 2); if (f > 0) R(mid - f, y, f * 2, 1, "#96593a");
      if (f > 0) R(mid - f, y, 1, 1, "#d08b4d");
    }
    const sky = ["#161a45", "#20255f", "#31327d", "#4d4197", "#7350a5", "#a9619f"];
    for (let y = top; y < desk; y++) {
      const g = span(y, half); if (!g) continue;
      const f = ((y - top) / (desk - top)) * (sky.length - 0.6), i = Math.min(sky.length - 1, Math.floor(f)), next = sky[Math.min(sky.length - 1, i + 1)];
      R(mid - g, y, g * 2, 1, sky[i]);
      const k = f - i; // trama entre dos colores
      if (k > 0.5) { c.fillStyle = next; for (let x = mid - g + ((y & 1) ? 1 : 0); x < mid + g; x += k > 0.78 ? 2 : 4) c.fillRect(x, y, 1, 1); }
    }
    const moon = (color) => (x, y) => R(x, y, 1, 1, color);
    ellipse(mid + 29, top + 31, 11, 11, moon("#ffe9b8")); ellipse(mid + 33, top + 28, 9, 9, moon("#272a68"));
    let x = mid - half;
    const tall = [34, 48, 27, 58, 39, 24, 24, 44, 30, 62, 41, 52, 29], lights = [];
    for (let i = 0; x < mid + half; i++) {
      const w = Math.min([9, 8, 11, 7, 10][i % 5], mid + half - x), h = tall[i % tall.length];
      R(x, desk - h, w, h, i % 2 ? "#191b42" : "#222455");
      for (let wy = desk - h + 4; wy < desk - 3; wy += 5) for (let wx = x + 2; wx < x + w - 1; wx += 3) {
        if ((wx * 7 + wy * 13 + i) % 5 < 2) lights.push([wx, wy]);
      }
      x += w;
    }
    // Cortinas
    for (const side of [-1, 1]) {
      for (let y = top - 8; y < desk; y++) {
        const t = (y - top + 8) / (desk - top + 8), open = 10 * Math.sin(Math.min(1, t * 1.5) * Math.PI * 0.8);
        const inner = mid + side * (half - 4 + Math.round(open)), outer = side < 0 ? Math.min(0, mid - 92) : Math.max(W, mid + 92);
        const a = Math.min(inner, outer), z = Math.max(inner, outer);
        for (let px = Math.max(0, a); px < Math.min(W, z); px++) {
          const fold = Math.abs(px - inner) % 12;
          R(px, y, 1, 1, fold < 2 ? "#d05a75" : fold < 6 ? "#ac3e60" : fold < 9 ? "#86304f" : "#642440");
        }
      }
      const tie = Math.round(top + (desk - top) * 0.62);
      const tx = side < 0 ? 0 : mid + half + 5, tw = Math.max(0, side < 0 ? mid - half - 5 : W - tx);
      R(tx, tie, tw, 4, "#b67932"); R(tx, tie, tw, 1, BRASS);
    }
    const stars = [];
    for (let i = 0; i < 24; i++) {
      const sx = mid - 46 + ((i * 37) % 92), sy = 60 + ((i * 23) % 62);
      if (Math.hypot(sx - mid, Math.min(0, sy - 103)) > 50 || Math.hypot(sx - mid - 29, sy - 80) < 15) continue;
      stars.push([sx, sy]);
    }
    return { lights, stars };
  }

  // Degradado con trama: cada color se mezcla con el siguiente por cuadritos
  function dither(c, W, from, to, colors) {
    const step = (to - from) / (colors.length - 1);
    const bayer = [0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5];
    for (let y = from; y < to; y++) {
      const f = (y - from) / step, i = Math.min(colors.length - 2, Math.floor(f)), k = f - i;
      c.fillStyle = colors[i]; c.fillRect(0, y, W, 1);
      c.fillStyle = colors[i + 1];
      for (let x = 0; x < W; x++) if (k * 16 > bayer[(y & 3) * 4 + (x & 3)] + 0.5) c.fillRect(x, y, 1, 1);
    }
  }
  const scatter = (n, W, y1, y2, skip) => {
    const out = [];
    for (let i = 0; i < n; i++) {
      const x = (i * 67 + ((i * i * 13) % 41)) % W, y = y1 + ((i * 43 + ((i * i * 7) % 29)) % (y2 - y1));
      if (!skip(x, y)) out.push([x, y]);
    }
    return out;
  };

  function drawVolcanoes(c, W, H) {
    const mid = Math.floor(W / 2), desk = H - 44, dot = (color) => (x, y) => { c.fillStyle = color; c.fillRect(x, y, 1, 1); };
    dither(c, W, 0, desk, ["#262058", "#4a2f7d", "#8a3f87", "#d25c78", "#f58d62", "#ffc978"]);
    // Sol detrás de la cabeza: lo primero que se ve es Odelan
    ellipse(mid, desk - 92, 59, 59, (x, y) => { if ((x + y) & 1) dot("#ffb070")(x, y); });
    ellipse(mid, desk - 92, 52, 52, dot("#ffd98a"));
    ellipse(mid, desk - 92, 47, 47, dot("#ffe9ad"));
    for (const [x, y, w] of [[mid - 92, desk - 150, 34], [mid + 50, desk - 164, 40], [mid + 62, desk - 128, 26], [mid - 78, desk - 118, 20]]) {
      c.fillStyle = "#ef8a86"; c.fillRect(x, y, w, 2); c.fillRect(x + 6, y - 2, w - 14, 2); c.fillStyle = "#ffbd8d"; c.fillRect(x + 4, y + 2, w - 10, 1);
    }
    // Volcanes nevados, uno a cada lado
    const volcano = (cx, top, spread, dark, light) => {
      for (let y = top; y < desk; y++) {
        const t = (y - top) / (desk - top), half = Math.round(5 + spread * Math.pow(t, 1.35));
        for (let x = -half; x <= half; x++) {
          const snow = y - top < 15 + ((Math.abs(x * 5 + cx) % 7) - 3) * 1.6;
          dot(snow ? (x < 1 ? "#fff1dc" : "#cfa9c9") : x < -half * 0.15 + ((y * 3) % 5) ? light : dark)(cx + x, y);
        }
      }
    };
    volcano(mid - 70, desk - 86, 74, "#4b2c6b", "#70407f");
    volcano(mid + 73, desk - 98, 82, "#432763", "#653a78");
    for (let i = 0; i < 5; i++) { // fumarola
      ellipse(mid + 73 + i * 4, desk - 103 - i * 6, 3 + (i >> 1), 2 + (i >> 1), dot(i % 2 ? "#d7839a" : "#eaa29f"));
    }
    // Cerros y pueblo
    const lights = [];
    for (let x = 0; x < W; x++) {
      const a = Math.round(25 + Math.sin((x - mid) / 23) * 5 + Math.sin((x - mid) / 9) * 2);
      c.fillStyle = "#33204f"; c.fillRect(x, desk - a, 1, a);
      const b = Math.round(13 + Math.sin((x - mid) / 15 + 2) * 4);
      c.fillStyle = "#241a40"; c.fillRect(x, desk - b, 1, b);
      if ((x * 11) % 7 < 2) lights.push([x, desk - 3 - ((x * 17) % 16)]);
    }
    return { lights, stars: scatter(24, W, 44, 84, (x) => Math.abs(x - mid) < 34) };
  }

  function drawSpace(c, W, H) {
    const mid = Math.floor(W / 2), desk = H - 44, dot = (color) => (x, y) => { c.fillStyle = color; c.fillRect(x, y, 1, 1); };
    dither(c, W, 0, desk, ["#0d1238", "#15205a", "#233279", "#2f4791"]);
    // Nebulosa: solo en diagonal y con trama, para no competir con la cara
    for (let y = 40; y < desk; y++) for (let x = 0; x < W; x++) {
      const u = x - mid, band = Math.abs(y - 128 - u * 0.55 + Math.sin(u / 14) * 10 + Math.sin(u / 5 + y / 9) * 4);
      const k = 1 - band / 42;
      if (k > 0 && ((x * 7 + y * 11) % 16) / 16 < k * 0.75) dot(k > 0.72 ? "#e06aa6" : k > 0.4 ? "#994fae" : "#5a3d9c")(x, y);
    }
    // Planeta con anillos
    const px = mid + 60, py = 88, r = 21;
    const ring = (front) => {
      for (let a = 0; a < 420; a++) {
        const t = (a / 420) * Math.PI * 2;
        if ((Math.sin(t) > 0) !== front) continue;
        for (const [rr, color] of [[36, "#ffd98a"], [33, "#f2a65e"], [31, "#c8665f"]]) {
          const x = Math.cos(t) * rr, y = Math.sin(t) * rr * 0.24;
          dot(color)(Math.round(px + x), Math.round(py + y - x * 0.22));
        }
      }
    };
    ring(false);
    ellipse(px, py, r, r, (x, y) => {
      const dx = x - px, dy = y - py, shade = dx * 0.7 + dy * 0.7, stripe = (dy + dx * 0.22 + 40) % 13;
      dot(shade > 12 ? "#22406f" : shade > 5 && (x + y) & 1 ? "#22406f" : stripe < 3 ? "#8ff0d6" : stripe < 8 ? "#43b9bd" : "#2f8fa8")(x, y);
    });
    ring(true);
    // Luna pequeña con cráteres
    ellipse(mid - 66, 77, 10, 10, (x, y) => dot(x - mid + 66 + (y - 77) > 5 ? "#a274a8" : "#f3c9c4")(x, y));
    for (const [x, y] of [[-70, 74], [-65, 80], [-63, 73]]) { c.fillStyle = "#c592b0"; c.fillRect(mid + x, y, 2, 2); }
    // Horizonte de otro mundo
    for (let x = 0; x < W; x++) {
      const rise = Math.round(25 - ((x - mid) * (x - mid)) / 620 + Math.sin(x / 7) * 1.4);
      if (rise <= 0) continue;
      c.fillStyle = "#171a48"; c.fillRect(x, desk - rise, 1, rise); dot("#8ff0d6")(x, desk - rise);
    }
    return { lights: [], stars: scatter(95, W, 44, desk - 28, (x, y) => Math.hypot(x - px, y - py) < 38 || Math.hypot(x - mid + 66, y - 77) < 13) };
  }

  function drawNetwork(c, W, H) {
    const mid = Math.floor(W / 2), desk = H - 44, dot = (color) => (x, y) => { c.fillStyle = color; c.fillRect(x, y, 1, 1); };
    dither(c, W, 0, desk, ["#142a4a", "#19375a", "#1f4667"]);
    // Nodos a los lados; el centro queda libre para la cara
    const nodes = [[-84, 62], [-60, 82], [-82, 108], [-56, 124], [-85, 150], [-62, 172], [-30, 58], [30, 56],
      [84, 64], [61, 84], [83, 106], [57, 128], [86, 148], [62, 176]].map(([x, y]) => [mid + x, Math.round(y + ((desk - 194) * (y - 50)) / 140)]);
    const links = [[0, 1], [1, 2], [2, 3], [3, 4], [4, 5], [1, 3], [0, 6], [6, 1], [6, 7], [7, 8], [7, 9], [8, 9], [9, 10], [10, 11], [11, 12], [12, 13], [9, 11]];
    for (const [a, b] of links) { let n = 0; line(...nodes[a], ...nodes[b], (x, y) => { if (n++ % 4 < 3) dot("#3c7f93")(x, y); }); }
    // Las personas (ANTROPA) y los agentes (Devlisis) se alternan
    nodes.forEach(([x, y], i) => {
      ellipse(x, y, 7, 7, dot("#102440"));
      if (i % 2) { // agente
        c.fillStyle = "#63d3d0"; c.fillRect(x - 4, y - 2, 9, 6); c.fillRect(x, y - 5, 1, 3);
        c.fillStyle = "#102440"; c.fillRect(x - 2, y, 1, 2); c.fillRect(x + 2, y, 1, 2);
      } else { // persona
        c.fillStyle = "#f2bd5b"; c.fillRect(x - 1, y - 5, 3, 4); c.fillRect(x - 2, y - 4, 5, 2); c.fillRect(x - 3, y, 7, 4); c.fillRect(x - 2, y - 1, 5, 1);
      }
    });
    return { lights: [], stars: [], nodes, links };
  }

  // ---------------------------------------------------------------- "Mi trabajo"
  // Izquierda: ANTROPA (personas y clases). Derecha: Devlisis (agentes y canales). Al centro, la esfera de Bloch y los
  // grupos de Quantum K-Means. En la mesa, una automatización por pasos en la que la placa de Odelan es un paso más.
  const WORK_ICONS = {
    cap:    ["....#....", "..#####..", "#########", "..#####..", "..#####.#", "..#####.#", "........#"],
    person: ["...###...", "...###...", "...###...", ".........", "..#####..", ".#######.", ".#######."],
    book:   ["####.####", "#..###..#", "#...#...#", "#...#...#", "#...#...#", "####.####", "....#...."],
    agent:  ["....#....", ".#######.", ".#.###.#.", ".#.###.#.", ".#######.", ".#.....#.", ".#######."],
    chat:   [".#######.", "#########", "#.##.##.#", "#########", ".#######.", "..##.....", "..#......"],
    mail:   ["#########", "##.....##", "#.##.##.#", "#...#...#", "#.......#", "#.......#", "#########"],
    start:  ["....##.", "...##..", "..##...", ".#####.", "...##..", "..##...", ".##...."],
    code:   [".......", "..#.#..", ".#...#.", "#.....#", ".#...#.", "..#.#..", "......."],
    split:  ["....##.", "...###.", "..#.##.", "##.....", "..#.##.", "...###.", "....##."],
    done:   [".......", "......#", ".....##", "#...##.", "##.##..", ".###...", "..#...."],
  };
  const TINY = {
    A: "010101111101101", D: "110101101101110", E: "111100110100111", I: "111010010010111", L: "100100100100111", N: "110101101101101",
    O: "111101101101111", P: "111101111100100", R: "110101110101101", S: "111100111001111", T: "111010010010010", V: "101101101101010",
  };
  const FLOW = [[-79, "start"], [-57, "code"], [57, "split"], [79, "done"]];
  const PEOPLE = "#f2bd5b", AGENTS = "#63d3d0", SAND = "#ff8fa3";

  function bitmap(c, rows, x, y, color) {
    c.fillStyle = color;
    rows.forEach((row, j) => [...row].forEach((ch, i) => { if (ch === "#") c.fillRect(x + i, y + j, 1, 1); }));
  }
  function tiny(c, text, center, y, color) {
    let x = Math.round(center - (text.length * 4 - 1) / 2);
    c.fillStyle = color;
    for (const ch of text) {
      [...TINY[ch]].forEach((bit, i) => { if (bit === "1") c.fillRect(x + (i % 3), y + Math.floor(i / 3), 1, 1); });
      x += 4;
    }
  }
  function workLayout(W, H) {
    const mid = Math.floor(W / 2), desk = H - 44, cy = desk - 86, r = 55;
    const nodes = ["cap", "person", "book", "agent", "chat", "mail"].map((icon, i) => {
      const side = i < 3 ? -1 : 1, x = mid + side * 77, y = desk - 128 + (i % 3) * 34;
      const a = Math.atan2(y - cy, x - mid);
      return { icon, side, x, y, color: side < 0 ? PEOPLE : AGENTS, ex: Math.round(mid + Math.cos(a) * r), ey: Math.round(cy + Math.sin(a) * r) };
    });
    return { mid, desk, cy, r, nodes };
  }

  function drawWork(c, W, H) {
    const work = workLayout(W, H), { mid, desk, cy, r, nodes } = work;
    const dot = (color) => (x, y) => { c.fillStyle = color; c.fillRect(x, y, 1, 1); };
    dither(c, W, 0, desk, ["#131f48", "#182c58", "#1d3d69"]);
    for (let y = 50; y < desk; y += 10) for (let x = mid % 10; x < W; x += 10) dot("#2a4a78")(x, y); // cuadrícula del editor

    // Esfera de Bloch: también separa la cara del resto del fondo
    ellipse(mid, cy, r + 3, r + 3, (x, y) => { if ((x + y) & 1) dot("#2d3b80")(x, y); });
    ellipse(mid, cy, r, r, dot("#20275f"));
    ellipse(mid, cy, r - 9, r - 9, (x, y) => { if ((x + y) & 1) dot("#2b3476")(x, y); });
    const curve = (rx, ry, color, gap) => {
      const n = 4 * (rx + ry);
      for (let a = 0; a < n; a++) if (a % gap < gap - 2) dot(color)(Math.round(mid + Math.cos((a / n) * Math.PI * 2) * rx), Math.round(cy + Math.sin((a / n) * Math.PI * 2) * ry));
    };
    curve(r, r, "#8d8cf0", 100); curve(r, 14, "#6265c4", 7); curve(27, r, "#4a4fa8", 7);
    for (let y = cy - r - 3; y < cy + r; y += 3) dot("#6265c4")(mid, y);
    c.fillStyle = "#c9c4ff"; c.fillRect(mid - 1, cy - r - 2, 3, 3);

    // K-Means: tres grupos con su centro
    for (const [gx, gy, color] of [[-34, -22, PEOPLE], [35, -18, AGENTS], [-36, 19, SAND]]) {
      for (const [dx, dy] of [[-6, -2], [-3, 4], [1, -6], [5, -3], [6, 3], [2, 7], [-7, 6], [-4, -7]]) {
        const x = mid + gx + dx, y = cy + gy + dy;
        if (Math.hypot(x - mid, y - cy) < r - 4) { c.fillStyle = color; c.fillRect(x, y, 2, 2); }
      }
      c.fillStyle = "#fff4dc"; c.fillRect(mid + gx - 2, cy + gy, 5, 1); c.fillRect(mid + gx, cy + gy - 2, 1, 5);
    }

    // Conexiones y nodos
    for (const n of nodes) { let k = 0; line(n.x, n.y, n.ex, n.ey, (x, y) => { if (k++ % 4 < 3) dot(n.side < 0 ? "#96783f" : "#3d8795")(x, y); }); }
    for (const i of [0, 1, 3, 4]) { let k = 0; line(nodes[i].x, nodes[i].y, nodes[i + 1].x, nodes[i + 1].y, (x, y) => { if (k++ % 4 < 2) dot("#41628f")(x, y); }); }
    for (const n of nodes) {
      ellipse(n.x, n.y, 10, 10, dot(n.color)); ellipse(n.x, n.y, 9, 9, dot("#111b3f"));
      bitmap(c, WORK_ICONS[n.icon], n.x - 4, n.y - 3, n.color);
    }
    tiny(c, "ANTROPA", mid - 75, nodes[0].y - 19, PEOPLE);
    tiny(c, "DEVLISIS", mid + 74, nodes[0].y - 19, AGENTS);
    return { lights: [], stars: [], work };
  }

  // Lo que se mueve. Cada estado dice algo: de quién viene la información, a dónde va o si espera tu permiso.
  function animateWork(c, { mid, desk, cy, r, nodes }, f, state, ramp, still) {
    const R = (x, y, w, h, color) => { c.fillStyle = color; c.fillRect(Math.round(x), Math.round(y), w, h); };
    const thinking = state === "thinking", waiting = state === "waiting";
    // Qubit que recorre la esfera
    const turn = still ? 0.6 : f / (thinking ? 9 : 26);
    R(mid + Math.cos(turn) * r - 1, cy + Math.sin(turn) * 14 - 1, 3, 3, ramp[5]);

    if (!still && !waiting) nodes.forEach((n, i) => {
      const person = n.side < 0;
      if ((state === "listening" || state === "speaking") && !person) return; // conversa contigo
      if (thinking && person) return;                                        // consulta a los agentes
      const period = state === "idle" ? 96 : 22, t = ((f + i * (state === "idle" ? 16 : 7)) % period) / (state === "idle" ? 22 : 12);
      if (t > 1) return;
      const out = state === "speaking" || (thinking && Math.floor((f + i * 7) / period) % 2 === 0);
      const k = out ? 1 - t : t; // 0 = en el nodo, 1 = en la esfera
      R(n.x + (n.ex - n.x) * (0.3 + k * 0.7) - 1, n.y + (n.ey - n.y) * (0.3 + k * 0.7) - 1, 3, 3, "#fff4dc");
    });

    // Automatización: inicio, código, Odelan, decisión y listo. Si pide permiso, se detiene en Odelan.
    const y = desk + 27, period = thinking ? 34 : 84;
    const packet = still ? -200 : waiting ? 0 : -79 + ((f % period) / period) * 190;
    const blink = waiting && (still || f % 12 < 7);
    R(mid - 72, y, 144, 1, "#4d72a5");
    if (packet > -79 && packet < 79) R(mid + packet - 2, y - 1, 4, 3, "#fff4dc");
    for (const [x, icon] of FLOW) {
      const here = Math.abs(packet - x) < 9, ask = blink && icon === "split";
      const color = ask ? "#f2a14e" : x < 0 ? PEOPLE : AGENTS;
      R(mid + x - 8, y - 7, 16, 14, color); R(mid + x - 7, y - 8, 14, 16, color);
      R(mid + x - 7, y - 7, 14, 14, here || ask ? color : "#111b3f");
      bitmap(c, WORK_ICONS[icon], mid + x - 3, y - 3, here || ask ? "#111b3f" : color);
    }
    // Código en la laptop
    const colors = [AGENTS, PEOPLE, "#b6a8ff", SAND], lx = mid - 83;
    for (let i = 0; i < 5; i++) {
      const row = i + (still ? 0 : Math.floor(f / (thinking ? 4 : 30)));
      R(lx + (row % 3), desk - 16 + i * 2, 5 + ((row * 5) % 9), 1, colors[row % 4]);
    }
  }

  // Cada fondo tiene su propia mesa y su propio tablero
  const SCENES = {
    trabajo: { draw: drawWork, board: ["#0d1534", "#5360ac", "#1a2757", "#63d3d0"], desk: ["#182450", "#8d8cf0", "#3c4b94", "#0d1534", "#182450"], laptop: true },
    volcanes: { draw: drawVolcanoes, board: ["#23173c", "#d06c62", "#4b2c5e", "#ffbd8d"], desk: ["#37234d", "#f39a68", "#8e466d", "#20163a", "#4a2e5d"], warm: true },
    espacio: { draw: drawSpace, board: ["#0b0f30", "#4b69b8", "#1d2a68", "#8ff0d6"], desk: ["#1a2156", "#8ff0d6", "#3c55a1", "#0c1135", "#2a3674"] },
    red: { draw: drawNetwork, board: ["#0d1c34", "#3c7f93", "#193453", "#63d3d0"], desk: ["#18304e", "#63d3d0", "#2c6179", "#0d1c34", "#21405f"] },
    despacho: { draw: drawRoom, board: ["#2d1b27", "#96593a", "#63382f", "#d08b4d"], desk: ["#5b302d", "#e09a56", "#a7623e", "#3b1f26", "#6d3b34"], warm: true },
  };

  function drawScene(c, W, H, kind) {
    c.clearRect(0, 0, W, H);
    const scene = SCENES[kind], info = scene.draw(c, W, H);
    const R = (x, y, w, h, color) => { c.fillStyle = color; c.fillRect(Math.round(x), Math.round(y), w, h); };
    const mid = Math.floor(W / 2), desk = H - 44, [edge, frame, wood, shine] = scene.board, [base, top, lip, under, grain] = scene.desk;
    const bw = 178, bx = mid - bw / 2;
    R(bx, 6, bw, 36, edge); R(bx + 1, 7, bw - 2, 34, frame); R(bx + 2, 8, bw - 4, 32, wood); R(bx + 2, 8, bw - 4, 1, shine); R(bx + 2, 39, bw - 4, 1, edge);
    R(0, desk, W, H - desk, base); R(0, desk, W, 2, top); R(0, desk + 2, W, 5, lip); R(0, desk + 7, W, 2, under);
    for (let g = desk + 13; g < H; g += 7) for (let gx = (g * 5) % 23; gx < W; gx += 41) R(gx, g, 19, 1, grain);
    if (!scene.warm && !scene.laptop) return info;
    const lx = mid - 86, tx = mid + 64; // libros (o laptop) y taza
    if (scene.laptop) {
      R(lx, desk - 19, 24, 16, "#c9d3f0"); R(lx + 1, desk - 18, 22, 14, "#0e1533"); R(lx - 3, desk - 3, 30, 2, "#eef2ff"); R(lx - 3, desk - 1, 30, 1, "#8793c4");
    } else {
    R(lx, desk - 6, 29, 6, "#2d6a78"); R(lx, desk - 6, 29, 1, "#59a7aa"); R(lx + 3, desk - 11, 25, 5, "#c48a3c"); R(lx + 3, desk - 11, 25, 1, "#ffdc8d");
    R(lx + 1, desk - 16, 24, 5, "#913553"); R(lx + 1, desk - 16, 24, 1, "#d05a75"); R(lx + 5, desk - 15, 2, 3, BRASS); R(lx + 21, desk - 5, 2, 4, "#b8e3d2");
    }
    R(tx - 3, desk - 2, 22, 2, "#fff1cf"); R(tx, desk - 12, 15, 9, "#fff1cf"); R(tx + 2, desk - 3, 11, 1, "#d8b995"); R(tx + 11, desk - 11, 3, 8, "#d8b995");
    R(tx + 15, desk - 10, 3, 1, "#fff1cf"); R(tx + 17, desk - 9, 1, 4, "#fff1cf"); R(tx + 15, desk - 5, 2, 1, "#d8b995"); R(tx + 2, desk - 9, 9, 1, "#ac3e60");
    return { ...info, tea: [tx + 7, desk - 14] };
  }

  function drawPlate(c, mid, desk, name) {
    const R = (x, y, w, h, color) => { c.fillStyle = color; c.fillRect(x, y, w, h); };
    const letters = [...name.toUpperCase()].map((ch) => FONT[ch]).filter(Boolean);
    const text = letters.reduce((sum, g) => sum + g[0].length * 2 + 2, -2), w = text + 18, left = mid - Math.floor(w / 2);
    R(left - 1, desk + 18, w + 2, 19, "#3b1f26"); R(left, desk + 19, w, 16, "#b67932"); R(left + 1, desk + 20, w - 2, 14, BRASS);
    R(left + 1, desk + 20, w - 2, 1, "#ffe9b0");
    R(left + 3, desk + 26, 2, 2, "#8b552b"); R(left + w - 5, desk + 26, 2, 2, "#8b552b");
    let x = left + 9;
    for (const g of letters) {
      g.forEach((row, j) => [...row].forEach((ch, i) => { if (ch === "#") R(x + i * 2, desk + 22 + j * 2, 2, 2, "#4a2630"); }));
      x += g[0].length * 2 + 2;
    }
  }

  function drawBell(c, x, y, name, swing, active) {
    const R = (px, py, w, h, color) => { c.fillStyle = color; c.fillRect(px, py, w, h); };
    const metal = active ? "#ffe9a6" : "#d89b43", shade = active ? BRASS : "#9b632c";
    R(x - 1, y, 2, 2, "#ffe0a0"); R(x + Math.sign(swing), y + 2, 1, 2, shade); // resorte
    const bx = x + swing;
    R(bx - 2, y + 3, 4, 1, metal); R(bx - 3, y + 4, 6, 3, metal); R(bx + 1, y + 4, 2, 3, shade);
    R(bx - 5, y + 7, 10, 2, metal); R(bx + 2, y + 7, 3, 2, shade); R(bx - 1 - swing, y + 9, 2, 1, "#3b1f26");
    if (active) { R(x - 10, y + 4, 2, 1, "#fff1cf"); R(x + 8, y + 4, 2, 1, "#fff1cf"); R(x - 9, y + 1, 1, 1, BRASS); R(x + 8, y + 1, 1, 1, BRASS); }
    R(x - 7, y + 12, 14, 12, active ? "#fff1cf" : "#482b32");
    ICONS[name].forEach((row, j) => [...row].forEach((ch, i) => {
      if (ch === "#") R(x - 4 + i, y + 14 + j, 1, 1, active ? "#86304f" : "#c79b6a");
    }));
  }

  function drawProjector(c, mid, y, ramp) {
    const R = (x, py, w, h, color) => { c.fillStyle = color; c.fillRect(x, py, w, h); };
    R(mid - 20, y - 9, 40, 2, ramp[5]); R(mid - 23, y - 7, 46, 2, ramp[3]);
    R(mid - 26, y - 6, 52, 3, "#ffe0a0"); R(mid - 26, y - 4, 52, 2, "#c78838"); R(mid - 22, y - 2, 44, 4, "#8b552b");
    R(mid - 22, y - 2, 12, 4, "#e3a64a"); R(mid - 27, y + 2, 54, 3, BRASS); R(mid - 27, y + 4, 54, 2, "#8b552b");
    R(mid - 1, y - 1, 2, 2, ramp[4]);
  }

  // ---------------------------------------------------------------- animación
  function create(canvas, { scene = true, name = "Odelan", background = "trabajo", character = "persona-audifonos" } = {}) {
    const out = canvas.getContext("2d");
    const low = document.createElement("canvas"), c = low.getContext("2d");
    const room = document.createElement("canvas"), body = document.createElement("canvas");
    body.width = SW; body.height = SH;
    const bc = body.getContext("2d"), image = bc.createImageData(SW, SH), tones = new Uint8Array(SW * SH);
    let state = "idle", level = 0, mouth = 0, bell = "", changed = -1e9, bellStart = 0;
    let W = 0, H = 0, scale = 1, info = null, raf = 0, last = 0, stopped = false;
    const born = performance.now();
    const colors = {};
    for (const [k, ramp] of Object.entries(RAMPS)) {
      colors[k] = [null, ...ramp, k === "waiting" ? "#5a1f33" : BRASS, "#b93d63", "#f07f96"].map((h) => h && [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16)));
    }

    function resize() {
      const dpr = window.devicePixelRatio || 1;
      const w = Math.round(canvas.clientWidth * dpr), h = Math.round(canvas.clientHeight * dpr);
      if (!w || !h) return false;
      if (canvas.width === w && canvas.height === h && W) return true;
      canvas.width = w; canvas.height = h;
      const need = scene ? [182, 238] : [SW, SH + 10];
      scale = Math.max(1, Math.floor(Math.min(w / need[0], h / need[1])));
      W = Math.max(need[0], Math.ceil(w / scale)); H = Math.max(need[1], Math.ceil(h / scale));
      low.width = room.width = W; low.height = room.height = H;
      info = scene ? drawScene(room.getContext("2d"), W, H, background) : null;
      return true;
    }

    function hologram(now, f, still) {
      const t = still ? 0 : f;
      mouth += ((state === "speaking" ? Math.min(5, Math.round(level * 6)) : 0) - mouth) * 0.7;
      const think = state === "thinking", listen = state === "listening", wait = state === "waiting";
      const who = CHARACTERS[character], fixed = who.rgb ||= who.colors.map((h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16)));
      who.draw(tones, {
        pose: state, mouth: Math.round(mouth), breath: !still && t % 30 < 15 ? 1 : 0,
        headX: think ? 1 : listen ? -2 : 0, headY: listen ? 1 : 0,
        brow: listen || wait ? 2 : think ? 1 : 0,
        lookX: think ? 1 : listen ? -1 : 0, lookY: think ? -1 : 0,
        blink: !still && t % 53 < 2, glint: think && !still ? t % 8 : -1,
        wave: listen ? (still ? 2 : 1 + (Math.floor(t / 3) % 3)) : 0, card: wait && !still && t % 16 < 8 ? 1 : 0,
        sway: still ? 0 : [0, 1, 1, 0, -1, -1][Math.floor(t / 5) % 6], turn: still ? 1 : Math.floor(t / (think ? 2 : 5)) % 24,
      });
      const pal = colors[state], data = image.data;
      const age = still ? 1e9 : now - changed, shown = Math.min(1, age / 420) * SH; // se arma de abajo hacia arriba
      data.fill(0);
      for (let y = 0; y < SH; y++) {
        if (SH - y > shown) continue;
        const edge = age < 420 && SH - y > shown - 4;
        const shift = age < 260 && y % 7 < 2 ? 2 : 0;
        for (let x = 0; x < SW; x++) {
          let tone = tones[y * SW + x], outline = false;
          if (!tone) { // contorno claro: separa al mayordomo del fondo
            outline = (x > 0 && tones[y * SW + x - 1]) || (x < SW - 1 && tones[y * SW + x + 1])
              || (y > 0 && tones[(y - 1) * SW + x]) || (y < SH - 1 && tones[(y + 1) * SW + x]);
            if (!outline) continue;
            tone = scene && background === "volcanes" && state === "waiting" ? 1 : 4; // el naranja se perdía sobre el sol
          }
          if (edge) tone = 6;
          const rgb = tone > 9 ? fixed[tone - 10] : pal[tone], i = (y * SW + Math.min(SW - 1, x + shift)) * 4;
          const dim = !outline && !edge && (y + (t >> 2)) % 4 === 0 ? (fixed.length ? 0.95 : 0.84) : 1; // líneas del holograma
          data[i] = rgb[0] * dim; data[i + 1] = rgb[1] * dim; data[i + 2] = rgb[2] * dim;
          data[i + 3] = y > SH - 12 && (x + y) & 1 ? 90 : 255; // se deshace al llegar al proyector
        }
      }
      bc.putImageData(image, 0, 0);
    }

    function frame(now) {
      if (!resize()) return;
      const still = reduced.matches, f = Math.floor((now - born) / (1000 / FPS));
      const mid = Math.floor(W / 2), desk = scene ? H - 44 : H - 5, ramp = RAMPS[state];
      c.clearRect(0, 0, W, H);
      if (scene) {
        c.drawImage(room, 0, 0);
        if (info.work) animateWork(c, info.work, f, state, ramp, still);
        drawPlate(c, mid, desk, name);
        info.stars.forEach(([x, y], i) => {
          c.fillStyle = !still && (f + i * 11) % 60 < 5 ? "#ffffff" : i % 3 ? "#8f92d5" : "#c9c8f2";
          c.fillRect(x, y, 1, 1);
        });
        if (info.nodes && !still) info.links.forEach(([a, b], i) => { // mensajes que viajan por la red
          const t = ((f + i * 17) % 70) / 24;
          if (t > 1) return;
          const [x1, y1] = info.nodes[a], [x2, y2] = info.nodes[b];
          c.fillStyle = "#fff1cf"; c.fillRect(Math.round(x1 + (x2 - x1) * t), Math.round(y1 + (y2 - y1) * t), 2, 2);
        });
        info.lights.forEach(([x, y], i) => {
          if (!still && (Math.floor(f / 30) + i * 7) % 19 === 0) return;
          c.fillStyle = i % 4 ? "#f2bd5b" : "#ffe9b8"; c.fillRect(x, y, 1, 2);
        });
        const ringing = !still && now - bellStart < 1400;
        BELLS.forEach((tool, i) => {
          // Se queda encendida mientras trabaja; si no, se apaga sola
          const active = tool === bell && (state === "thinking" || state === "waiting" || now - bellStart < 6000);
          drawBell(c, mid - 70 + i * 28, 10, tool, active && ringing ? [0, 1, 2, 1, 0, -1, -2, -1][f % 8] : 0, active);
        });
        for (let i = 0; info.tea && i < 5; i++) { // vapor del té
          const up = still ? i * 3 : (f / 2 + i * 3) % 15;
          c.fillStyle = up > 10 ? "#8f76a0" : "#d9c6da";
          c.fillRect(Math.round(info.tea[0] + Math.sin(up * 0.8 + i) * 2), Math.round(info.tea[1] - up), 1, 2);
        }
      }
      // Luz del proyector
      c.fillStyle = ramp[3];
      for (let y = 0; y < 60; y++) {
        const half = 20 + Math.round(y * 0.62);
        if ((y + (still ? 0 : f >> 1)) % 3) continue;
        for (let x = -half + (y & 2); x < half; x += y < 26 ? 4 : y < 44 ? 8 : 12) c.fillRect(mid + x, desk - 8 - y, 1, 1);
      }
      hologram(now, f, still);
      c.drawImage(body, mid - CX, desk - 6 - SH);
      drawProjector(c, mid, desk, ramp);

      out.imageSmoothingEnabled = false;
      out.clearRect(0, 0, canvas.width, canvas.height);
      out.drawImage(low, Math.floor((canvas.width - W * scale) / 2), canvas.height - H * scale, W * scale, H * scale);
    }

    function tick(now) {
      if (stopped) return;
      if (now - last >= 1000 / FPS - 2) { last = now; frame(now); }
      raf = requestAnimationFrame(tick);
    }
    raf = requestAnimationFrame(tick);

    return {
      set(next) {
        if (!RAMPS[next] || next === state) return;
        state = next; changed = performance.now();
        if (next !== "speaking") level = 0;
        if (next === "listening" || next === "speaking") bell = "";
      },
      level(v) { level = Math.max(0, Math.min(1, v || 0)); },
      ring(name) { bell = BELLS.includes(name) ? name : ""; bellStart = performance.now(); },
      rename(next) { name = next; },
      character(next) { if (CHARACTERS[next] && next !== character) { character = next; changed = performance.now(); } },
      background(next) {
        if (!SCENES[next]) return;
        background = next;
        if (scene && W) info = drawScene(room.getContext("2d"), W, H, background);
      },
      destroy() { stopped = true; cancelAnimationFrame(raf); },
    };
  }

  window.JarvisPixel = { create, states: Object.keys(RAMPS), bells: BELLS };
})();
