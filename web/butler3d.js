// Mayordomo de Jarvis en 3D real. Es un personaje original, modelado por código (sin modelos ni imágenes externas).
// createButler3D(canvas, { natural }) devuelve { set, level, destroy }, igual que los personajes 2D.
//   natural: false = holograma; true = a color.
import * as T from "./vendor/three-jarvis.min.js";

const PALETTE = {
  skin: 0xe3ae8c, lip: 0xb9675c, hair: 0xb7bfcb, brow: 0x8f98a6, suit: 0x1d2c4c, lapel: 0x111c35, shirt: 0xf3f6fa,
  bow: 0x8c2038, gold: 0xe0b858, glove: 0xfafcff, white: 0xfafcff, iris: 0x3f7fb8, black: 0x070b14, mouth: 0x2b0d14,
};
const BOTTOM = -3.02; // aquí se desvanece el busto
const { abs, sin, cos, PI, exp, max, min, sign, pow } = Math;
const lerp = (a, b, k) => a + (b - a) * k;
const smooth = (a, b, v) => { const t = min(1, max(0, (v - a) / (b - a))); return t * t * (3 - 2 * t); };
const bump = (x, y, cx, cy, sx, sy) => exp(-(((x - cx) / sx) ** 2) - ((y - cy) / sy) ** 2);
const V = (x, y, z) => new T.Vector3(x, y, z);
const rgb = (hex) => V(((hex >> 16) & 255) / 255, ((hex >> 8) & 255) / 255, (hex & 255) / 255);

// ------------------------------------------------------------------ material (un solo shader, barato)
const VERT = `
  attribute vec3 aJaw;
  uniform float uJaw;
  varying vec3 vN, vV; varying float vY;
  void main() {
    vec3 pos = position + aJaw * uJaw;
    vec4 world = modelMatrix * vec4(pos, 1.0);
    vec4 view = viewMatrix * world;
    vN = normalMatrix * normal; vV = -view.xyz; vY = world.y;
    gl_Position = projectionMatrix * view;
  }`;
const FRAG = `
  uniform vec3 uBase, uTint; uniform float uTone, uHolo, uGloss, uGlow, uAlpha, uTime, uBottom;
  varying vec3 vN, vV; varying float vY;
  float hash(vec2 p) { return fract(sin(dot(floor(p), vec2(12.9898, 78.233))) * 43758.5453); }
  void main() {
    // El borde inferior se deshace en puntos, sin transparencias costosas
    if (smoothstep(uBottom, uBottom + 0.5, vY) < hash(gl_FragCoord.xy * 0.5)) discard;
    vec3 N = normalize(vN), E = normalize(vV);
    if (!gl_FrontFacing) N = -N;
    vec3 key = normalize(vec3(-0.55, 0.75, 0.85)), fill = normalize(vec3(0.9, -0.1, 0.45));
    float d = max(dot(N, key) * 0.72 + 0.28, 0.0), f = max(dot(N, fill), 0.0);
    float spec = pow(max(dot(N, normalize(key + E)), 0.0), mix(14.0, 90.0, uGloss)) * mix(0.10, 0.95, uGloss);
    float rim = pow(1.0 - max(dot(N, E), 0.0), 2.7);
    float luma = uTone;
    vec3 holoBase = mix(vec3(0.025, 0.075, 0.15), mix(uTint, vec3(0.94, 0.985, 1.0), smoothstep(0.75, 1.0, luma)), luma * 0.92 + 0.06);
    vec3 base = mix(uBase, holoBase, uHolo);
    vec3 c = base * (0.24 + d * 0.88) + base * uTint * f * 0.30;
    c += mix(vec3(1.0, 0.97, 0.92), uTint, uHolo * 0.6) * spec;
    c += uTint * rim * mix(0.42, 1.05, uHolo);
    c = mix(c, uTint, uGlow);
    float line = 0.5 + 0.5 * sin(gl_FragCoord.y * 1.35 + uTime * 2.4);
    c *= 1.0 - uHolo * 0.17 * line * line;
    gl_FragColor = vec4(c, uAlpha + (uAlpha < 1.0 ? rim * 0.5 + spec * 0.5 : 0.0));
  }`;

// ------------------------------------------------------------------ geometría
function weld(geo) { // normales continuas, sin costura visible
  geo.computeVertexNormals();
  const pos = geo.attributes.position, nor = geo.attributes.normal, sums = new Map();
  const keys = Array.from({ length: pos.count }, (_, i) =>
    `${Math.round(pos.getX(i) * 1e4)},${Math.round(pos.getY(i) * 1e4)},${Math.round(pos.getZ(i) * 1e4)}`);
  keys.forEach((k, i) => {
    const s = sums.get(k) || V(0, 0, 0);
    s.x += nor.getX(i); s.y += nor.getY(i); s.z += nor.getZ(i);
    sums.set(k, s);
  });
  keys.forEach((k, i) => { const s = sums.get(k).clone().normalize(); nor.setXYZ(i, s.x, s.y, s.z); });
  return geo;
}

function sculpt(shape, w = 64, h = 48, jaw = null) {
  const geo = new T.SphereGeometry(1, w, h), pos = geo.attributes.position, move = [];
  for (let i = 0; i < pos.count; i++) {
    const n = V(pos.getX(i), pos.getY(i), pos.getZ(i)), p = shape(n);
    if (jaw) move.push(...jaw(p, n));
    pos.setXYZ(i, p.x, p.y, p.z);
  }
  if (jaw) geo.setAttribute("aJaw", new T.Float32BufferAttribute(move, 3));
  return weld(geo);
}

function headShape({ x, y, z }) {
  const jaw = smooth(0.05, -1, y);
  const X = sign(x) * pow(abs(x), 1 - 0.1 * jaw) * 0.76 * (1 - 0.2 * jaw), Y = y * 1.08;
  let Z = z * 0.87 * (1 - 0.04 * jaw) - (z > 0 ? 0.06 * z * z : 0);
  const a = abs(X), front = smooth(0.05, 0.45, z);
  Z += front * (
    0.24 * bump(X, Y, 0, -0.2, 0.115, 0.105) + 0.16 * bump(X, Y, 0, 0.02, 0.078, 0.21) // nariz
    + 0.075 * bump(a, Y, 0.105, -0.235, 0.055, 0.055)
    - 0.12 * bump(a, Y, 0.3, 0.1, 0.165, 0.105) + 0.065 * bump(a, Y, 0.29, 0.3, 0.23, 0.075) // ojos y cejas
    + 0.055 * bump(a, Y, 0.43, -0.16, 0.17, 0.17) - 0.03 * bump(a, Y, 0.42, -0.52, 0.14, 0.16) // pómulos
    + 0.04 * bump(X, Y, 0, -0.56, 0.24, 0.14) + 0.12 * bump(X, Y, 0, -0.9, 0.2, 0.14)); // boca y mentón
  return V(X, Y, Z);
}

function headJaw(p, n) {
  const w = smooth(-0.5, -0.68, p.y) * smooth(-0.25, 0.35, n.z);
  return [0, -0.13 * w, -0.03 * w];
}

function hairShape(n) {
  const p = headShape(n);
  const line = n.z > 0 ? lerp(0.06, 0.6, smooth(0.15, 0.75, n.z)) : lerp(0.06, -0.62, smooth(0, -0.75, n.z));
  const m = smooth(line - 0.07, line + 0.13, p.y);
  const parting = 0.026 * exp(-(((p.x + 0.27) / 0.035) ** 2)) * smooth(0.55, 0.85, p.y);
  const comb = 0.009 * sin(p.x * 30 + sin(p.z * 3) * 0.8) * (1 - 0.75 * smooth(0.8, 1.02, p.y));
  const k = 0.93 + m * (0.145 + comb - parting + 0.055 * smooth(0.1, 0.8, n.z) * smooth(0.55, 1, p.y));
  const top = m * 0.035 * smooth(0.45, 1, p.y);
  return V(p.x * k, p.y * k + top, p.z * k);
}

function torsoShape({ x, y, z }) {
  const X = sign(x) * pow(abs(x), 0.66) * 1.62, slope = 0.115 * X * X;
  const chest = z > 0 ? 0.07 * bump(abs(X), y, 0.55, 0.15, 0.5, 0.5) : 0;
  return V(X, y * 1.36 - 2.93 - slope * smooth(-0.6, 0.6, y), sign(z) * pow(abs(z), 0.9) * 0.74 + chest);
}

function taperTube(points, radius, segments = 28, sides = 10, flat = 1) {
  const curve = new T.CatmullRomCurve3(points), geo = new T.TubeGeometry(curve, segments, 1, sides, false);
  const pos = geo.attributes.position;
  for (let i = 0; i <= segments; i++) {
    const c = curve.getPointAt(i / segments), r = radius(i / segments);
    for (let j = 0; j <= sides; j++) {
      const k = i * (sides + 1) + j;
      pos.setXYZ(k, c.x + (pos.getX(k) - c.x) * r, c.y + (pos.getY(k) - c.y) * r, c.z + (pos.getZ(k) - c.z) * r * flat);
    }
  }
  return weld(geo);
}

// ------------------------------------------------------------------ personaje
export function createButler3D(canvas, { natural = false } = {}) {
  const renderer = new T.WebGLRenderer({ canvas, alpha: true, antialias: true, powerPreference: "low-power" });
  renderer.setClearColor(0x000000, 0);
  const scene = new T.Scene(), camera = new T.PerspectiveCamera(25, 1, 1, 40);
  const shared = { uTint: { value: V(0.4, 0.75, 1) }, uTime: { value: 0 }, uHolo: { value: natural ? 0 : 1 }, uBottom: { value: BOTTOM } };
  const jaw = { value: 0 }, noJaw = { value: 0 };

  // "tone" = qué tan claro se ve cada material en el holograma, para distinguir piel, cabello y tela
  const TONE = { skin: 0.4, lip: 0.26, hair: 0.83, brow: 0.83, suit: 0.1, lapel: 0.035, bow: 0.6, gold: 0.95, iris: 0.55, mouth: 0, black: 0 };
  const paint = (name, { gloss = 0.2, glow = 0, alpha = 1, side = T.FrontSide, talk = false } = {}) => new T.ShaderMaterial({
    vertexShader: VERT, fragmentShader: FRAG, side, transparent: alpha < 1, depthWrite: alpha >= 1,
    uniforms: {
      ...shared, uJaw: talk ? jaw : noJaw, uBase: { value: rgb(PALETTE[name]) }, uTone: { value: TONE[name] ?? 1 }, uGloss: { value: gloss },
      uGlow: { value: glow }, uAlpha: { value: alpha },
    },
  });
  const mat = {
    skin: paint("skin", { gloss: 0.22 }), face: paint("skin", { gloss: 0.22, talk: true }), lip: paint("lip", { gloss: 0.4 }),
    hair: paint("hair", { gloss: 0.45 }), brow: paint("brow"), suit: paint("suit", { gloss: 0.12 }),
    lapel: paint("lapel", { gloss: 0.6, side: T.DoubleSide }), shirt: paint("shirt", { side: T.DoubleSide }),
    bow: paint("bow", { gloss: 0.55 }), gold: paint("gold", { gloss: 0.9 }), glove: paint("glove", { gloss: 0.15 }),
    white: paint("white", { gloss: 0.95 }), iris: paint("iris", { gloss: 0.8 }), black: paint("black", { gloss: 0.9 }),
    mouth: paint("mouth", { gloss: 0.05 }), glass: paint("white", { gloss: 1, alpha: 0.07 }), glow: paint("white", { glow: 0.85 }),
  };
  const add = (parent, geo, material, x = 0, y = 0, z = 0) => {
    const m = new T.Mesh(geo, material);
    m.position.set(x, y, z);
    parent.add(m);
    return m;
  };
  const group = (parent, x = 0, y = 0, z = 0) => { const g = new T.Group(); g.position.set(x, y, z); parent.add(g); return g; };
  const ball = (r, w = 24, h = 18) => new T.SphereGeometry(r, w, h);

  // Para apoyar piezas sobre una superficie: en qué profundidad está en (x, y)
  const ray = new T.Raycaster();
  const depth = (mesh) => {
    mesh.updateMatrixWorld(true);
    return (x, y) => {
      ray.set(V(x, y, 8), V(0, 0, -1));
      const hit = ray.intersectObject(mesh, false)[0];
      return hit ? hit.point.z : 0;
    };
  };

  const body = group(scene);

  // ---------- busto
  const torso = add(body, sculpt(torsoShape, 72, 56), mat.suit), chestZ = depth(torso);
  add(body, new T.CylinderGeometry(0.31, 0.37, 1.0, 28), mat.skin, 0, -1.4, -0.1);

  const panel = (left, right, y0, y1, off, material, rows = 26, cols = 6) => { // tela apoyada sobre el pecho
    const pos = [], index = [];
    for (let i = 0; i <= rows; i++) {
      const t = i / rows, y = lerp(y0, y1, t), a = left(t), b = right(t);
      for (let j = 0; j <= cols; j++) {
        const u = j / cols, x = lerp(a, b, u);
        pos.push(x, y, chestZ(x, y) + off * (1 + 0.35 * sin(u * PI)));
        if (i < rows && j < cols) {
          const k = i * (cols + 1) + j;
          index.push(k, k + cols + 1, k + 1, k + 1, k + cols + 1, k + cols + 2);
        }
      }
    }
    const geo = new T.BufferGeometry();
    geo.setAttribute("position", new T.Float32BufferAttribute(pos, 3));
    geo.setIndex(index);
    geo.computeVertexNormals();
    return add(body, geo, material);
  };
  const vee = (t) => 0.34 * (1 - t) + 0.01;
  panel((t) => -vee(t) - 0.05, (t) => vee(t) + 0.05, -1.62, -3.05, 0.018, mat.shirt);
  const lapel = (t) => (t < 0.42 ? 0.13 + 0.33 * smooth(0, 0.42, t) : t < 0.5 ? lerp(0.46, 0.34, (t - 0.42) / 0.08) : 0.34 * (1 - (t - 0.5) / 0.5));
  for (const s of [-1, 1]) {
    panel((t) => s * vee(t), (t) => s * (vee(t) + lapel(t)), -1.66, -3.0, 0.055, mat.lapel);
    const tip = add(body, new T.CylinderGeometry(0.005, 0.15, 0.26, 4, 1), mat.shirt, s * 0.2, -1.55, chestZ(0, -1.75) - 0.02);
    tip.scale.z = 0.3; tip.rotation.set(-0.2, 0, PI + s * 0.5); // puntas del cuello
  }
  const collar = add(body, new T.CylinderGeometry(0.385, 0.46, 0.29, 32, 1, true), mat.shirt, 0, -1.52, -0.07);
  collar.rotation.x = 0.1;
  for (const y of [-2.12, -2.42]) add(body, ball(0.03, 12, 10), mat.black, 0, y, chestZ(0, y) + 0.04);
  // Pañuelo en el bolsillo
  panel((t) => 0.83 - 0.13 * (1 - t), (t) => 0.83 + 0.13, -2.22, -2.4, 0.05, mat.shirt, 5, 3);

  // Moño
  const bow = group(body, 0, -1.66, chestZ(0, -1.72) + 0.13);
  for (const s of [-1, 1]) {
    const lobe = add(bow, sculpt(({ x, y, z }) => {
      const t = (x + 1) / 2, fold = 1 - 0.1 * cos(y * 9) * t;
      return V(x * 0.185, y * (0.055 + 0.15 * smooth(0, 0.85, t)), z * (0.05 + 0.045 * t) * fold);
    }, 28, 20), mat.bow, s * 0.2);
    lobe.rotation.z = s < 0 ? PI : 0;
    lobe.rotation.y = s * 0.12;
  }
  add(bow, sculpt(({ x, y, z }) => V(x * 0.062, y * 0.085, z * 0.08), 16, 12), mat.bow, 0, 0, 0.03);

  // ---------- cabeza (gira desde el cuello)
  const pivot = group(body, 0, -1.13, -0.05), head = group(pivot, 0, 0.95, 0.05); // la cabeza baja 0.18
  const skull = new T.Mesh(sculpt(headShape, 112, 84, headJaw), mat.face);
  const faceZ = depth(skull);
  head.add(skull);
  add(head, sculpt(hairShape, 104, 72), mat.hair);
  for (const s of [-1, 1]) {
    const ear = group(head, s * 0.765, -0.02, -0.08);
    ear.rotation.set(0, s * 0.42, -s * 0.1);
    add(ear, sculpt(({ x, y, z }) => V(x * 0.06, y * 0.22 * (1 + 0.12 * y), z * 0.14), 20, 16), mat.skin);
    const rim = add(ear, new T.TorusGeometry(0.125, 0.026, 8, 22, PI * 1.4), mat.skin, s * 0.045, 0.03, 0.0);
    rim.rotation.set(0, PI / 2, 0); rim.scale.set(0.75, 1.3, 1);
    // Patillas
    add(head, taperTube([V(s * 0.755, 0.2, 0.12), V(s * 0.76, 0.02, 0.17), V(s * 0.735, -0.14, 0.2)], (t) => 0.06 * (1 - t) + 0.012, 12, 8, 1.5), mat.hair);
  }

  // Ojos con párpados
  const eyes = [], lids = [], brows = [];
  for (const s of [-1, 1]) {
    const x = s * 0.295, y = 0.1, z = faceZ(x, y) - 0.052, socket = group(head, x, y, z), eye = group(socket);
    add(eye, ball(0.128, 28, 20), mat.white);
    const cap = (angle, r, m) => { add(eye, new T.SphereGeometry(r, 28, 8, 0, PI * 2, 0, angle), m).rotation.x = PI / 2; };
    cap(0.5, 0.1305, mat.black); cap(0.45, 0.132, mat.iris); cap(0.22, 0.1335, mat.black);
    add(eye, ball(0.015, 10, 8), mat.glow, -0.03, 0.038, 0.126);
    const upper = add(socket, new T.SphereGeometry(0.146, 28, 12, 0, PI * 2, 0, PI / 2), mat.skin);
    const lower = add(socket, new T.SphereGeometry(0.143, 28, 12, 0, PI * 2, PI / 2, PI / 2), mat.skin);
    eyes.push(eye); lids.push([upper, lower]);

    const brow = group(head), at = (bx, by) => V(s * bx, by, faceZ(s * bx, by) + 0.03);
    add(brow, taperTube([at(0.12, 0.325), at(0.22, 0.375), at(0.34, 0.385), at(0.47, 0.32)],
      (t) => 0.018 + 0.034 * sin(PI * (0.18 + t * 0.78)), 20, 9, 0.7), mat.brow);
    brows.push(brow);
  }

  // Boca y bigote
  const mouthZ = faceZ(0, -0.6);
  const cavity = add(head, sculpt(({ x, y, z }) => V(x * 0.165, y, z * 0.055), 28, 18), mat.mouth, 0, -0.6, mouthZ - 0.015);
  const lipAt = (x, y) => V(x, y, faceZ(x, y) + 0.004);
  const lower = add(head, taperTube([lipAt(-0.2, -0.59), lipAt(-0.1, -0.625), lipAt(0, -0.635), lipAt(0.1, -0.625), lipAt(0.2, -0.59)],
    (t) => 0.006 + 0.03 * sin(PI * t), 24, 9, 0.8), mat.lip);
  const whiskers = [];
  for (const s of [-1, 1]) {
    const on = (x, y, off) => V(s * x, y, faceZ(s * x, y) + off), w = group(head);
    add(w, taperTube([on(0.0, -0.415, 0.035), on(0.11, -0.43, 0.06), on(0.24, -0.5, 0.06), on(0.37, -0.515, 0.05), on(0.46, -0.44, 0.06)],
      (t) => 0.07 * pow(1 - t, 0.75) * (0.75 + 0.45 * sin(PI * min(1, t * 1.7))) + 0.007, 34, 12, 0.85), mat.hair);
    whiskers.push(w);
  }

  // Monóculo: su rasgo propio. Gira al pensar.
  // Delante del puente de la nariz, para que no lo tape
  const monocle = group(head, 0.305, 0.1, max(faceZ(0.295, 0.1) + 0.16, faceZ(0.09, 0.1) + 0.035));
  add(monocle, new T.TorusGeometry(0.212, 0.019, 12, 48), mat.gold);
  add(monocle, sculpt(({ x, y, z }) => V(x * 0.205, y * 0.205, z * 0.03), 28, 14), mat.glass);
  const dial = group(monocle);
  for (let i = 0; i < 12; i++) {
    const a = (i / 12) * PI * 2, long = i % 3 === 0, tick = add(dial, new T.CylinderGeometry(0.008, 0.008, long ? 0.075 : 0.042, 6), mat.glow);
    tick.position.set(cos(a) * (long ? 0.29 : 0.274), sin(a) * (long ? 0.29 : 0.274), 0);
    tick.rotation.z = a - PI / 2;
  }
  add(head, taperTube([V(0.5, 0.03, monocle.position.z - 0.02), V(0.7, -0.3, 0.62), V(0.74, -0.8, 0.5), V(0.62, -1.2, 0.66), V(0.5, -1.56, 0.86)],
    () => 0.0085, 40, 6), mat.gold);

  // ---------- mano con guante (sube al pedir permiso)
  const arm = group(scene, 1.3, -5, 1.05), hand = group(arm);
  hand.rotation.set(-0.08, -0.22, -0.1);
  add(hand, sculpt(({ x, y, z }) => V(sign(x) * pow(abs(x), 0.8) * 0.235, sign(y) * pow(abs(y), 0.85) * 0.26, z * 0.095), 28, 20), mat.glove);
  [[-0.17, 0.3, 0.34, 0.15], [-0.058, 0.36, 0.42, 0.045], [0.058, 0.345, 0.39, -0.05], [0.168, 0.28, 0.28, -0.16]].forEach(([x, y, len, turn]) => {
    add(hand, new T.CapsuleGeometry(0.059, len, 5, 14), mat.glove, x * 1.08, y + 0.03, 0).rotation.z = turn;
  });
  add(hand, new T.CapsuleGeometry(0.062, 0.25, 5, 14), mat.glove, -0.3, 0.02, 0.03).rotation.z = 0.72;
  for (const x of [-0.075, 0, 0.075]) { // costuras del guante
    const seam = add(hand, new T.CapsuleGeometry(0.009, 0.13, 3, 6), mat.white, x, 0.0, 0.096);
    seam.rotation.z = -x * 1.2;
  }
  add(arm, new T.CylinderGeometry(0.2, 0.215, 0.17, 24), mat.shirt, 0, -0.35, 0);
  add(arm, new T.CylinderGeometry(0.25, 0.34, 1.5, 24), mat.suit, 0.02, -1.15, -0.02);
  add(arm, ball(0.026, 10, 8), mat.gold, 0.08, -0.36, 0.2);

  // ---------- holograma al pensar
  const idea = group(scene, 1.36, 0.78, 0.1);
  const wire = new T.LineSegments(new T.EdgesGeometry(new T.IcosahedronGeometry(0.27, 0)), mat.glow);
  idea.add(wire);
  const core = add(idea, new T.IcosahedronGeometry(0.1, 0), mat.glow);

  // ------------------------------------------------------------------ animación
  let cw = 0, ch = 0;
  function fit() {
    const w = canvas.clientWidth, h = canvas.clientHeight;
    if (!w || !h) return false;
    if (w !== cw || h !== ch) {
      cw = w; ch = h;
      renderer.setPixelRatio(min(1.5, window.devicePixelRatio || 1));
      renderer.setSize(w, h, false);
      camera.aspect = w / h;
      const half = Math.tan((camera.fov * PI) / 360), middle = (1.2 + BOTTOM) / 2;
      const distance = max((1.2 - BOTTOM) / 2 / half, 1.86 / (half * camera.aspect));
      camera.position.set(0, middle + 0.15, distance + 0.7);
      camera.lookAt(0, middle, 0);
      camera.updateProjectionMatrix();
    }
    return true;
  }

  const rig = window.JarvisCharacters.createRig((p) => {
    if (!fit()) return;
    const still = p.calm ? 0 : 1, m = p.mouth;
    shared.uTint.value.set(p.color[0] / 255, p.color[1] / 255, p.color[2] / 255);
    shared.uTime.value = p.t * still;

    body.position.y = p.breath * 0.014;
    torso.scale.z = 1 + p.breath * 0.008;
    body.rotation.y = still * sin(p.t * 0.43) * 0.035 + p.lx * 0.05;
    pivot.rotation.set(p.ly * 0.2 + p.lean * 0.075 + m * 0.018, still * sin(p.t * 0.61) * 0.1 + p.lx * 0.36, -p.tilt * 1.15);
    pivot.position.z = -0.05 + p.lean * 0.12;

    const open = min(1.15, p.eye) * (1 - p.blink);
    eyes.forEach((e) => e.rotation.set(p.ly * 0.22, p.lx * 0.34, 0));
    lids.forEach(([up, low]) => {
      up.rotation.x = lerp(0.2, -0.3 - 0.16 * max(0, p.eye - 1) * 4, open) - p.ly * 0.1 * open;
      low.rotation.x = lerp(0.24, 0.43, min(1, open));
    });
    brows.forEach((b, i) => { b.position.y = p.brow * 0.065 + (i ? p.holo * 0.045 : 0); b.position.z = p.brow * 0.012; });

    jaw.value = m;
    cavity.scale.y = 0.012 + m * 0.095;
    cavity.position.y = -0.597 - m * 0.055;
    cavity.visible = m > 0.02;
    lower.position.set(0, -m * 0.125, -m * 0.015);
    whiskers.forEach((w, i) => { w.position.y = m * 0.012; w.rotation.z = (i ? 1 : -1) * m * 0.025; });

    dial.rotation.z = p.spin;
    arm.visible = p.hand > 0.01;
    arm.position.y = lerp(-4.6, -1.75, p.hand);
    hand.rotation.z = -0.1 + still * p.hand * sin(p.t * 2.1) * 0.035;
    idea.visible = p.holo > 0.01;
    idea.scale.setScalar(max(0.001, p.holo));
    idea.position.y = 0.78 + p.breath * 0.04;
    wire.rotation.set(p.spin * 0.35, p.spin * 0.6, 0);
    core.rotation.set(0, -p.spin, p.spin * 0.5);

    renderer.render(scene, camera);
  });

  return {
    ...rig,
    info: () => ({ triangles: renderer.info.render.triangles, calls: renderer.info.render.calls }),
    destroy() {
      rig.destroy();
      scene.traverse((o) => o.geometry?.dispose());
      Object.values(mat).forEach((x) => x.dispose());
      renderer.dispose();
    },
  };
}
