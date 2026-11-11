/* Head First chapter kit: turns small text blocks into hand-drawn figures.
   Components: .hf-box[data-kind], .hf-say[data-who], .hf-here, pre.hf-seq, pre.hf-code, pre.hf-lanes.
   The authoring guide is cheatsheets/head-first/AGENTS.md. */
(function () {
  "use strict";
  const C = { ink: "#1d1d1f", soft: "#5a5650", faint: "#a39e94", blue: "#2350b8", red: "#c62828", green: "#2e7d32", panel: "#f3eedf" };
  const esc = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");

  // ── shared drawing parts ───────────────────────────
  const strokeHead = 'fill="none" stroke="#1d1d1f" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"';
  const body = '<circle cx="35" cy="22" r="14" fill="#fff"/><path d="M35 36v36M35 48l-18 12M35 48l18 12M35 72l-13 30M35 72l13 30"/>';
  const eyes = '<path d="M30 20h.1M40 20h.1" stroke-width="3.6"/>';
  const CHARS = {
    you: `<g ${strokeHead}>${body}${eyes}<path d="M29 28q6 4 12 0"/><path d="M22 14l3-7 4 5 4-7 3 6 5-5 2 7 4-2"/></g>`,
    ops: `<g ${strokeHead}>${body}${eyes}<path d="M30 29h10"/><path d="M19 22a16 16 0 0 1 32 0"/><rect x="16" y="19" width="5" height="9" rx="2" fill="#1d1d1f"/><path d="M19 28q2 8 11 7"/></g>`,
    pm: `<g ${strokeHead}>${body}<circle cx="30" cy="20" r="4"/><circle cx="41" cy="20" r="4"/><path d="M34 20h3"/><path d="M29 28q6 4 12 0"/><rect x="47" y="52" width="16" height="20" rx="2" fill="#fff3a3"/><path d="M50 58h10M50 63h10M50 68h6" stroke-width="1.5"/></g>`,
    user: `<g ${strokeHead}>${body}${eyes}<path d="M29 29q6-3 12 0"/><rect x="49" y="50" width="11" height="18" rx="2" fill="#dff0ff"/></g>`,
    interviewer: `<g ${strokeHead}>${body}<circle cx="30" cy="20" r="4"/><circle cx="41" cy="20" r="4"/><path d="M34 20h3M30 29h10"/><path d="M35 36l-3 6 3 14 3-14z" fill="#c62828" stroke-width="1.5"/></g>`,
    kernel: `<g ${strokeHead}><rect x="10" y="8" width="50" height="46" rx="8" fill="#f3eedf"/>${eyes.replace(/20/g, "26")}<path d="M28 38q7 5 14 0"/><path d="M18 8V2M30 8V2M42 8V2M54 8V2M18 54v6M30 54v6M42 54v6M54 54v6"/><path d="M35 60v14M35 66l-14 8M35 66l14 8M35 74l-10 28M35 74l10 28"/></g>`
  };
  const ICON = (p) => `<g fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">${p}</g>`;
  const ICONS = {
    bulb: ICON('<path d="M15 4a8 8 0 0 0-5 14v4h10v-4a8 8 0 0 0-5-14z"/><path d="M11 25h8M12 28h6"/>'),
    pencil: ICON('<path d="M4 26l3-9 14-14 6 6-14 14z"/><path d="M7 17l6 6M18 6l6 6"/>'),
    qm: ICON('<path d="M10 10a5 5 0 1 1 7 4.6c-1.4.7-2 1.6-2 3V20"/><path d="M15 25v.5"/>'),
    warn: ICON('<path d="M15 3l13 24H2z"/><path d="M15 11v8M15 23v.5"/>'),
    cup: ICON('<path d="M5 11h16v7a7 7 0 0 1-7 7h-2a7 7 0 0 1-7-7z"/><path d="M21 13h2a3 3 0 0 1 0 6h-2M10 3c-1 2 1 3 0 5M15 3c-1 2 1 3 0 5"/>'),
    fire: ICON('<path d="M15 3c2 6 9 8 9 15a9 9 0 0 1-18 0c0-4 3-6 3-9 2 2 3 4 3 4 0-4 1-7 3-10z"/>'),
    magnet: ICON('<path d="M6 4v10a9 9 0 0 0 18 0V4h-6v10a3 3 0 0 1-6 0V4z"/><path d="M6 9h6M18 9h6"/>'),
    mask: ICON('<path d="M3 9c4-3 20-3 24 0 0 8-4 14-12 14S3 17 3 9z"/><path d="M8 13q3-2 5 0M17 13q3-2 5 0"/>'),
    bug: ICON('<ellipse cx="15" cy="17" rx="7" ry="9"/><path d="M15 8v18M8 13H3M8 19H3M22 13h5M22 19h5M11 6l-2-3M19 6l2-3"/>'),
    check: ICON('<path d="M4 16l7 7L26 6"/>'),
    key: ICON('<circle cx="9" cy="15" r="5"/><path d="M14 15h13M22 15v5M26 15v4"/>'),
    pin: ICON('<path d="M10 3h10l-2 8 5 5H7l5-5z"/><path d="M15 16v11"/>'),
    eye: ICON('<path d="M2 15s5-9 13-9 13 9 13 9-5 9-13 9S2 15 2 15z"/><circle cx="15" cy="15" r="4"/>')
  };
  const KINDS = {
    brain: ["BRAIN POWER", "bulb"], sharpen: ["Sharpen your pencil", "pencil"], nodumb: ["There are no Dumb Questions", "qm"],
    watch: ["Watch it!", "warn"], relax: ["Relax", "cup"], fireside: ["Fireside Chat", "fire"], magnets: ["Code Magnets", "magnet"],
    whoami: ["Who am I?", "mask"], spotbug: ["Spot the bug", "bug"], bethe: ["Be the …", "eye"], bullets: ["BULLET POINTS", "check"],
    solution: ["Exercise Solution", "key"], remember: ["Remember this", "pin"]
  };

  const defs = `<svg width="0" height="0" style="position:absolute" aria-hidden="true"><defs>
    <filter id="hf-rough" x="-5%" y="-5%" width="110%" height="110%"><feTurbulence type="fractalNoise" baseFrequency="0.035" numOctaves="2" seed="7"/><feDisplacementMap in="SourceGraphic" scale="2.6"/></filter>
    ${[["k", C.ink], ["b", C.blue], ["r", C.red], ["g", C.faint]].map(([id, c]) =>
      `<marker id="hf-a${id}" viewBox="0 0 12 12" refX="10" refY="6" markerWidth="9" markerHeight="9" orient="auto-start-reverse"><path d="M1,1.5 L10.5,6 L1,10.5" fill="none" stroke="${c}" stroke-width="1.8" stroke-linecap="round"/></marker>`).join("")}
    ${Object.entries(CHARS).map(([k, v]) => `<symbol id="hf-${k}" viewBox="0 0 70 110">${v}</symbol>`).join("")}
    ${Object.entries(ICONS).map(([k, v]) => `<symbol id="hf-i-${k}" viewBox="0 0 30 30">${v}</symbol>`).join("")}
  </defs></svg>`;

  // ── boxes ──────────────────────────────────────────
  function boxes() {
    document.querySelectorAll(".hf-box[data-kind]").forEach((el) => {
      const [title, icon] = KINDS[el.dataset.kind] || [el.dataset.kind, "pin"];
      const tag = document.createElement("div");
      tag.className = "tag";
      tag.innerHTML = `<svg style="color:currentColor"><use href="#hf-i-${icon}"/></svg>${esc(el.dataset.title || title)}`;
      el.prepend(tag);
    });
  }

  // ── characters ─────────────────────────────────────
  function characters() {
    document.querySelectorAll(".hf-say[data-who]").forEach((el) => {
      const bubble = document.createElement("div");
      bubble.className = "bubble";
      if (el.dataset.name) bubble.innerHTML = `<span class="who">${esc(el.dataset.name)}</span>`;
      while (el.firstChild) bubble.appendChild(el.firstChild);
      el.innerHTML = `<svg viewBox="0 0 70 110" role="img" aria-label="${esc(el.dataset.name || el.dataset.who)}"><use href="#hf-${el.dataset.who}"/></svg>`;
      el.appendChild(bubble);
    });
  }

  // ── you-are-here map ───────────────────────────────
  function here() {
    document.querySelectorAll(".hf-here[data-steps]").forEach((el) => {
      const steps = el.dataset.steps.split(",").map((s) => s.trim());
      const at = +el.dataset.at || 0;
      const W = 960, n = steps.length, x0 = 50, x1 = W - 50, gap = (x1 - x0) / (n - 1);
      const xs = steps.map((_, i) => x0 + i * gap);
      let d = `M${xs[0]} 46`;
      for (let i = 1; i < n; i++) d += ` Q ${xs[i - 1] + gap / 2} ${i % 2 ? 30 : 62}, ${xs[i]} 46`;
      let s = `<path class="rough" d="${d}" fill="none" stroke="${C.faint}" stroke-width="2.2" stroke-dasharray="7 6"/>`;
      steps.forEach((label, i) => {
        const cur = i + 1 === at, done = i + 1 < at;
        s += `<circle class="rough" cx="${xs[i]}" cy="46" r="${cur ? 15 : 10}" fill="${cur ? "#ffec6e" : done ? C.ink : "#fff"}" stroke="${cur ? C.red : C.ink}" stroke-width="${cur ? 3 : 2}"/>`;
        s += `<text x="${xs[i]}" y="${cur ? 92 : 88}" text-anchor="middle" font-size="${cur ? 22 : 18}" fill="${cur ? C.red : C.soft}">${esc(label)}</text>`;
      });
      if (at) {
        const x = xs[at - 1];
        s += `<text x="${x}" y="8" text-anchor="middle" font-size="20" fill="${C.red}">you are here</text><path d="M${x} 13 V 24" stroke="${C.red}" stroke-width="2" marker-end="url(#hf-ar)"/>`;
      }
      el.innerHTML = `<svg viewBox="0 -8 ${W} 108" role="img" aria-label="Chapter map, step ${at} of ${n}: ${esc(steps[at - 1] || "")}">${s}</svg>`;
    });
  }

  // ── sequence diagrams ──────────────────────────────
  // actors: Client | Server      >  label   (left to right, ink)     <  label  (right to left)
  // add r, b or g after the arrow for red, blue or grey: >r GET   <b 200 OK   >g SYN
  // -- text   band across both lifelines     [L] text / [R] text   state note beside the last arrow end
  // ]3 text   bracket on the right over the last 3 arrows     #L text   thick blue bar on the left lifeline from here down
  function seq() {
    document.querySelectorAll("pre.hf-seq").forEach((el) => {
      const lines = el.textContent.split("\n").map((l) => l.trim()).filter(Boolean);
      const W = +el.dataset.width || 960, L = +el.dataset.l || 250, R = +el.dataset.r || 640, dy = 22;
      let names = ["Client", "Server"], y = 64, lastL = y, lastR = y, out = [], spans = [], bar = null;
      const colors = { "": C.ink, r: C.red, b: C.blue, g: C.faint }, mk = { "": "k", r: "r", b: "b", g: "g" };
      for (const line of lines) {
        let m;
        if ((m = line.match(/^actors:\s*(.+?)\s*\|\s*(.+)$/))) { names = [m[1], m[2]]; continue; }
        if ((m = line.match(/^([<>])([rbg]?)\s+(.*)$/))) {
          y += 52;
          const right = m[1] === ">", col = colors[m[2]], [x1, x2] = right ? [L + 2, R - 4] : [R - 2, L + 4];
          out.push(`<path class="rough" d="M${x1} ${y} L ${x2} ${y + dy}" stroke="${col}" stroke-width="2.2" marker-end="url(#hf-a${mk[m[2]]})"/>`);
          out.push(`<text x="${(L + R) / 2}" y="${y - 3}" text-anchor="middle" font-size="22" fill="${col}">${esc(m[3])}</text>`);
          spans.push([y, y + dy]);
          if (right) { lastL = y; lastR = y + dy; } else { lastR = y; lastL = y + dy; }
          continue;
        }
        if ((m = line.match(/^--\s*(.*)$/))) {
          y += 50;
          out.push(`<rect class="rough" x="${L + 10}" y="${y - 14}" width="${R - L - 20}" height="36" rx="10" fill="${C.panel}" stroke="${C.faint}" stroke-width="1.5"/>`);
          out.push(`<text x="${(L + R) / 2}" y="${y + 10}" text-anchor="middle" font-size="20" fill="${C.soft}">${esc(m[1])}</text>`);
          lastL = lastR = y; continue;
        }
        if ((m = line.match(/^\[([LR])\]\s*(.*)$/))) {
          const left = m[1] === "L", yy = (left ? lastL : lastR) + 6;
          out.push(`<text x="${left ? L - 16 : R + 16}" y="${yy}" text-anchor="${left ? "end" : "start"}" font-size="19" fill="${C.soft}">${esc(m[2])}</text>`);
          continue;
        }
        if ((m = line.match(/^\](\d+)\s*(.*)$/))) {
          const k = Math.min(+m[1], spans.length), a = spans[spans.length - k][0], b = spans[spans.length - 1][1], bx = R + 150;
          out.push(`<path class="rough" d="M${bx} ${a} q 12 0 12 12 V ${(a + b) / 2 - 8} q 0 8 9 8 q -9 0 -9 8 V ${b - 12} q 0 12 -12 12" fill="none" stroke="${C.red}" stroke-width="2"/>`);
          m[2].split("/").forEach((t, i) => out.push(`<text x="${bx + 30}" y="${(a + b) / 2 - 8 + i * 24}" font-size="22" fill="${C.red}">${esc(t.trim())}</text>`));
          continue;
        }
        if ((m = line.match(/^#L\s*(.*)$/))) { bar = { y: lastL, text: m[1] }; continue; }
      }
      const H = y + (bar ? 120 : 64);
      if (bar) {
        out.push(`<path d="M${L} ${bar.y} V ${H - 14}" stroke="${C.blue}" stroke-width="8" stroke-linecap="round"/>`);
        bar.text.split("/").forEach((t, i) => out.push(`<text x="${L - 16}" y="${bar.y + 30 + i * 22}" text-anchor="end" font-size="${i ? 19 : 23}" fill="${C.blue}">${esc(t.trim())}</text>`));
      }
      const head = `<path class="rough" d="M${L} 46 V ${H - 10} M${R} 46 V ${H - 10}" stroke="${C.faint}" stroke-width="2.4"/>
        <text x="${L}" y="34" text-anchor="middle" font-size="27">${esc(names[0])}</text><text x="${R}" y="34" text-anchor="middle" font-size="27">${esc(names[1])}</text>`;
      const svg = document.createElement("div");
      svg.innerHTML = `<svg class="fig" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(el.dataset.label || "sequence diagram")}">${head}${out.join("")}</svg>`;
      el.replaceWith(svg.firstChild);
    });
  }

  // ── annotated code: write //✎ note (blue) or //✗ note (red) at the end of a line ──
  function code() {
    document.querySelectorAll("pre.hf-code").forEach((el) => {
      const lines = el.innerHTML.replace(/^\n+|\s+$/g, "").split("\n");
      const box = document.createElement("div");
      box.className = "hf-code";
      for (const raw of lines) {
        const m = raw.match(/^(.*?)\s*\/\/([✎✗])\s?(.*)$/);
        if (m) box.insertAdjacentHTML("beforeend", `<code>${m[1] || " "}</code><span class="${m[2] === "✗" ? "red" : ""}">${m[3]}</span>`);
        else box.insertAdjacentHTML("beforeend", `<code class="full">${raw || " "}</code>`);
      }
      el.replaceWith(box);
    });
  }

  // ── packet lanes ───────────────────────────────────
  // ## heading     name: A1 A2 !B2 ~B3 | note      (!x lost, ~x held, | note; |! red note)
  function lanes() {
    document.querySelectorAll("pre.hf-lanes").forEach((el) => {
      const div = document.createElement("div");
      div.className = "hf-lanes";
      el.textContent.split("\n").map((l) => l.trim()).filter(Boolean).forEach((line) => {
        if (line.startsWith("## ")) { div.insertAdjacentHTML("beforeend", `<div class="lt">${esc(line.slice(3))}</div>`); return; }
        const [lhs, note] = line.split(/\s\|/);
        const [name, toks] = lhs.split(":");
        const pks = (toks || "").trim().split(/\s+/).filter(Boolean).map((t) =>
          t[0] === "!" ? `<span class="pk lost">${esc(t.slice(1))}</span>` : t[0] === "~" ? `<span class="pk held">${esc(t.slice(1))}</span>` : `<span class="pk">${esc(t)}</span>`).join("");
        const n = note ? (note[0] === "!" ? `<span class="note red">${esc(note.slice(1).trim())}</span>` : `<span class="note">${esc(note.trim())}</span>`) : "";
        div.insertAdjacentHTML("beforeend", `<div class="lane"><span class="ln">${name.trim() === "note" ? "" : esc(name.trim())}</span>${pks}${n}</div>`);
      });
      el.replaceWith(div);
    });
  }

  // ── paper switcher: lets the reader try each paper style; the choice is kept per browser ──
  const PAPERS = ["lined", "grid", "dots", "legal", "kraft", "plain"];
  function paper() {
    const body = document.body;
    if (body.dataset.switcher === "off") return;
    let saved = null;
    try { saved = localStorage.getItem("hf-paper"); } catch (e) { /* storage blocked */ }
    if (PAPERS.includes(saved)) body.dataset.paper = saved;
    const bar = document.createElement("div");
    bar.className = "hf-paper";
    bar.setAttribute("role", "group");
    bar.setAttribute("aria-label", "Paper style");
    bar.innerHTML = "paper:" + PAPERS.map((p) => `<button type="button" data-p="${p}">${p}</button>`).join("");
    const mark = () => bar.querySelectorAll("button").forEach((b) =>
      b.setAttribute("aria-pressed", String(b.dataset.p === (body.dataset.paper || "lined"))));
    bar.addEventListener("click", (e) => {
      const p = e.target.dataset && e.target.dataset.p;
      if (!p) return;
      body.dataset.paper = p;
      try { localStorage.setItem("hf-paper", p); } catch (err) { /* storage blocked */ }
      mark();
    });
    mark();
    body.appendChild(bar);
  }

  function pages() { document.querySelectorAll(".page").forEach((p, i) => { p.dataset.page = i + 1; }); }

  function init() {
    document.body.insertAdjacentHTML("afterbegin", defs);
    seq(); code(); lanes(); here(); boxes(); characters(); pages(); paper();
    window.addEventListener("beforeprint", () => document.querySelectorAll("details").forEach((d) => { d.open = true; }));
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
