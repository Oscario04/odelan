// Carga el personaje elegido en .env (JARVIS_AVATAR) y lo deja disponible como window.Orb:
//   Orb.set(estado)               → idle | listening | thinking | waiting | speaking
//   Orb.talk(niveles, paso, pos)  → mueve la boca: un volumen (0..1) cada "paso" ms; el audio va en "pos" ms
//   Orb.quiet()                   → cierra la boca
//   Orb.ring(campanilla)          → suena la de esa herramienta (solo en pixel art)
// Si el 3D no carga, usa al mayordomo 2D; si tampoco carga, la esfera.
(() => {
  let canvas = document.getElementById("orb");
  let figure = null, state = "idle", raf = 0;

  const api = {
    set(next) {
      state = next;
      if (next === "idle" || next === "listening" || next === "thinking") api.quiet();
      figure?.set(next);
    },
    talk(levels, step, pos) {
      cancelAnimationFrame(raf);
      if (!figure?.level || !levels?.length || !(step > 0)) return api.quiet();
      const start = performance.now() - (pos || 0);
      const follow = () => {
        const i = Math.floor((performance.now() - start) / step);
        if (i >= levels.length) return api.quiet();
        figure.level(i < 0 ? 0 : levels[i]);
        raf = requestAnimationFrame(follow);
      };
      follow();
    },
    quiet() { cancelAnimationFrame(raf); figure?.level?.(0); },
    ring(tool) { figure?.ring?.(tool); },
  };
  window.Orb = api;

  const load = (src) => new Promise((ok, fail) => {
    const s = document.createElement("script");
    s.src = src; s.onload = ok; s.onerror = fail;
    document.head.appendChild(s);
  });

  // Un lienzo que ya se usó para 3D no sirve para 2D: se cambia por uno nuevo
  function freshCanvas() {
    const clean = canvas.cloneNode(false);
    clean.removeAttribute("width"); clean.removeAttribute("height"); clean.removeAttribute("style");
    canvas.replaceWith(clean);
    canvas = clean;
  }

  async function sphere() {
    await load("/static/orb.js"); // orb.js reemplaza window.Orb: se toma su versión y se restaura esta
    figure = window.Orb;
    window.Orb = api;
  }

  async function start() {
    let kind = "mayordomo";
    try { kind = (await (await fetch("/api/avatar")).json()).avatar; } catch { /* se queda el personaje por defecto */ }
    if (kind === "pixel") {
      try {
        await load("/static/pixel.js?v=16");
        // En el panel va la escena completa; en la ventana flotante, solo el mayordomo
        figure = JarvisPixel.create(canvas, { scene: !!document.querySelector(".core") });
        document.documentElement.classList.add("has-character", "pixel");
      } catch (e) {
        console.warn("No se pudo mostrar el pixel art; uso al mayordomo 2D.", e);
        freshCanvas();
        kind = "mayordomo";
      }
    }
    if (figure) {
      // ya está listo
    } else if (kind === "esfera") {
      await sphere();
    } else {
      try {
        await load("/static/characters.js?v=3");
        document.documentElement.classList.add("has-character");
        if (kind.startsWith("mayordomo3d")) {
          try {
            const { createButler3D } = await import("/static/butler3d.js?v=3");
            figure = createButler3D(canvas, { natural: kind === "mayordomo3d-color" });
          } catch (e) {
            console.warn("No se pudo mostrar el personaje en 3D; uso el 2D.", e);
            freshCanvas();
            figure = JarvisCharacters.create(canvas, "mayordomo");
          }
        } else {
          figure = JarvisCharacters.create(canvas, kind);
        }
      } catch {
        freshCanvas();
        document.documentElement.classList.remove("has-character");
        await sphere();
      }
    }
    figure.set(state);
  }
  start();
})();
