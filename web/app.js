(() => {
  const log = document.getElementById("log");
  const form = document.getElementById("form");
  const input = document.getElementById("input");
  const stateEl = document.getElementById("state");
  const kbEl = document.getElementById("kb");
  const modelsEl = document.getElementById("models");

  let convId = localStorage.getItem("jarvis.conv") || newId();
  localStorage.setItem("jarvis.conv", convId);
  let ws, busy = false;
  const approvals = new Map();
  let live = null, liveText = "";  // burbuja que se va escribiendo (streaming)

  function newId() { return "web-" + Math.random().toString(36).slice(2, 10); }

  // ---------- render seguro (todo se escapa antes de dar formato) ----------
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  function md(text) {
    const blocks = [];
    let s = esc(text).replace(/```(?:\w+)?\n?([\s\S]*?)```/g, (_, code) => {
      blocks.push(`<pre><code>${code}</code></pre>`); return `\u0000${blocks.length - 1}\u0000`;
    });
    s = s.replace(/`([^`]+)`/g, "<code>$1</code>")
         .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
         .replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>')
         .replace(/(^|[\s(])(https?:\/\/[^\s<)]+)/g, '$1<a href="$2" target="_blank" rel="noopener noreferrer">$2</a>')
         .replace(/\n/g, "<br>");
    return s.replace(/\u0000(\d+)\u0000/g, (_, i) => blocks[+i]);
  }

  function add(el) { log.appendChild(el); log.scrollTop = log.scrollHeight; return el; }
  function bubble(cls, html, meta) {
    const d = document.createElement("div");
    d.className = `msg ${cls}`;
    d.innerHTML = html + (meta ? `<span class="meta">${esc(meta)}</span>` : "");
    return add(d);
  }
  function event(cls, text) {
    const d = document.createElement("div");
    d.className = `event ${cls}`; d.textContent = text; return add(d);
  }
  function setState(text, orb) { stateEl.textContent = text; window.Orb?.set(orb); }

  function approvalCard(ev) {
    if (approvals.has(ev.id)) return;
    const d = document.createElement("div");
    d.className = "approval";
    d.innerHTML = `<h3>ODELAN PIDE AUTORIZACIÓN</h3><pre>${esc(ev.summary)}</pre>
      <div class="actions"><button type="button" data-ok="1">Sí, autorizo</button>
      <button type="button" class="deny" data-ok="0">No</button></div>`;
    d.querySelectorAll("button").forEach((b) => b.addEventListener("click", () => {
      if (!send({ type: "approve", id: ev.id, approved: b.dataset.ok === "1" })) {
        event("fail", "Sin conexión: tu respuesta no se envió. Espera a que diga «En línea» e inténtalo otra vez.");
        return;
      }
      d.querySelectorAll("button").forEach((x) => (x.disabled = true));
    }));
    approvals.set(ev.id, d);
    add(d);
    setState("Esperando su autorización", "waiting");
  }
  function approvalDone(ev) {
    const d = approvals.get(ev.id);
    if (!d) return;
    d.classList.add("done");
    d.querySelector(".actions").innerHTML =
      `<span class="verdict">${ev.approved ? "✓ Autorizado" : "✕ No autorizado"}</span>`;
    setState("Trabajando…", "thinking");
  }

  // Campanilla de cada herramienta (pixel art)
  const BELLS = [
    [/^correo_/, "correo"], [/^(calendario_|resumen_del_dia)/, "agenda"], [/^(buscar_web|leer_pagina|navegador_)/, "internet"],
    [/^(mac_|ejecutar_comando|\w+_archivos?$)/, "mac"], [/^recordatorio/, "recordatorio"],
    [/(conocimiento|^recordar_dato|^proyecto_)/, "memoria"],
  ];

  // ---------- conexión ----------
  function send(obj) {  // false = no hay conexión y no se envió
    if (ws?.readyState !== 1) return false;
    ws.send(JSON.stringify(obj));
    return true;
  }
  function connect() {
    ws = new WebSocket(`ws://${location.host}/ws`);
    ws.onopen = () => { if (!busy) setState("En línea", "idle"); refreshStatus(); };
    ws.onclose = () => { busy = false; setState("Reconectando…", "waiting"); setTimeout(connect, 1500); };
    ws.onmessage = (m) => {
      const ev = JSON.parse(m.data);
      // Suena también si se lo pediste por voz o Telegram
      if (ev.type === "tool_call") window.Orb?.ring?.(BELLS.find(([re]) => re.test(ev.tool))?.[1] || "");
      if (ev.conv_id && ev.conv_id !== convId && !ev.type.startsWith("approval")) return;
      switch (ev.type) {
        case "user": bubble("user", md(ev.text)); break;
        case "status": setState(ev.text, "thinking"); break;
        case "tool_result": if (!ev.ok) event("fail", `${ev.tool}: ${ev.text}`); else event("ok", `${ev.tool} listo`); break;
        case "approval_request": approvalCard(ev); break;
        case "approval_resolved": approvalDone(ev); break;
        case "notify": bubble("assistant", `<strong>🔔 ${esc(ev.title)}</strong><br>${md(ev.text)}`); break;
        case "voice_levels": window.Orb?.talk(ev.levels, ev.step, ev.pos); break;
        case "voice_stop": window.Orb?.quiet(); break;
        case "voice_state":
          if (!busy) setState(ev.state === "idle" ? "En línea" : `Voz: ${ev.text || ev.state}`.slice(0, 80), ev.state);
          break;
        case "assistant_delta":
          if (!live) { live = bubble("assistant", ""); liveText = ""; }
          liveText += ev.text || "";
          live.innerHTML = md(liveText);
          log.scrollTop = log.scrollHeight;
          break;
        case "tool_call":
          if (live) { live = null; liveText = ""; }
          event("call", ev.summary); break;
        case "assistant":
          if (live) { live.remove(); live = null; liveText = ""; }
          bubble("assistant", md(ev.text || "(sin respuesta)"), ev.provider ? `vía ${ev.provider}` : "");
          busy = false; setState("En línea", "idle"); refreshStatus(); break;
        case "error":
          bubble("error", esc(ev.text)); busy = false; setState("Error", "idle"); break;
      }
    };
  }

  async function refreshStatus() {
    try {
      const s = await (await fetch("/api/status")).json();
      const total = Object.values(s.knowledge).reduce((a, b) => a + b, 0);
      kbEl.textContent = `Base de conocimiento: ${total} fragmento(s)`;
      modelsEl.textContent = s.models.map((m) => `${m.provider}: ${m.model}`).join("  ·  ");
      const tg = s.telegram || {};
      if (tg.estado === "esperando vinculación") {
        kbEl.textContent += `  ·  Telegram: envía /vincular ${tg.codigo} a ${tg.bot}`;
      } else if (tg.estado === "vinculado") {
        kbEl.textContent += `  ·  Telegram ${tg.bot} ✓`;
      }
    } catch { /* sin estado */ }
  }

  form.addEventListener("submit", (e) => {
    e.preventDefault();
    const text = input.value.trim();
    if (!text) return;
    if (!send({ type: "chat", text, conv_id: convId })) {  // el texto se queda escrito
      event("fail", "Sin conexión: tu mensaje no se envió. Espera a que diga «En línea» e inténtalo otra vez.");
      return;
    }
    busy = true;
    input.value = ""; input.style.height = "auto";
    setState("Pensando…", "thinking");
  });
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); form.requestSubmit(); }
  });
  input.addEventListener("input", () => { input.style.height = "auto"; input.style.height = input.scrollHeight + "px"; });
  document.getElementById("hush").addEventListener("click", () => send({ type: "voice_stop" }));
  document.getElementById("newConv").addEventListener("click", () => {
    convId = newId(); localStorage.setItem("jarvis.conv", convId); log.innerHTML = ""; approvals.clear();
  });

  connect();
})();
