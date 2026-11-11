/* Head First "sage" kit: code, characters, card labels and the light/dark switch.
   Components: pre (diff colours, // notes into the margin), .say[data-who], .card[data-icon] > .lab, h2 swash.
   The authoring guide is cheatsheets/head-first/AGENTS.md. */
(function () {
  "use strict";
  const esc = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");

  // ── light / dark: Ink & sage or Chalkboard; follows the system until the reader picks ──
  function theme() {
    const body = document.body;
    let saved = null;
    try { saved = localStorage.getItem("hf-sage-theme"); } catch (e) { /* storage blocked */ }
    const sys = window.matchMedia && matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
    body.dataset.theme = saved === "dark" || saved === "light" ? saved : sys;
    const bar = document.createElement("div");
    bar.className = "theme";
    bar.setAttribute("role", "group");
    bar.setAttribute("aria-label", "Page colours");
    bar.innerHTML = '<button type="button" data-t="light">ink &amp; sage</button><button type="button" data-t="dark">chalkboard</button>';
    const mark = () => bar.querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.t === body.dataset.theme)));
    bar.addEventListener("click", (e) => {
      const t = e.target.dataset && e.target.dataset.t;
      if (!t) return;
      body.dataset.theme = t;
      try { localStorage.setItem("hf-sage-theme", t); } catch (err) { /* storage blocked */ }
      mark();
    });
    mark();
    body.appendChild(bar);
    window.addEventListener("beforeprint", () => { bar.dataset.was = body.dataset.theme; body.dataset.theme = "light"; });
    window.addEventListener("afterprint", () => { if (bar.dataset.was) body.dataset.theme = bar.dataset.was; });
  }

  // ── code: one span per line; diff lines coloured; <pre class="notes"> moves trailing // comments to a margin ──
  function code() {
    document.querySelectorAll(".spread pre").forEach((pre) => {
      const lines = pre.innerHTML.replace(/^\n+|\s+$/g, "").split("\n");
      const notes = pre.classList.contains("notes"), diff = pre.classList.contains("diff");
      let add = 0, del = 0, out = "";
      for (const raw of lines) {
        let text = raw, note = "", cls = "l";
        if (notes) {
          const m = raw.match(/^(.*?\S)\s+(\/\/\s?.*)$/);
          if (m && !/^\s*\/\//.test(raw)) { text = m[1]; note = m[2].replace(/^\/\/\s?/, ""); }
        }
        if (diff && /^\+/.test(raw)) { cls += " add"; add++; }
        else if (diff && /^-/.test(raw)) { cls += " del"; del++; }
        out += `<span class="${cls}">${text || " "}</span>`;
        if (notes) out += `<span class="n">${note}</span>`;
      }
      pre.innerHTML = out;
      if (diff && pre.dataset.tally !== "off") {
        const t = document.createElement("div");
        t.className = "tally";
        t.innerHTML = `<span>${esc(pre.dataset.title || "diff")}</span><span class="a">+${add}</span><span class="d">−${del}</span>`;
        pre.before(t);
      }
    });
  }

  // ── stick figures ──
  const P = 'fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"';
  const BODY = '<circle cx="20" cy="12" r="9"/><path d="M20 21v24M20 29l-11 8M20 29l11 8M20 45l-8 20M20 45l8 20"/>';
  const WHO = {
    you: `<g ${P}>${BODY}<path d="M16 10h.1M24 10h.1M16 16q4 2.5 8 0"/><path d="M11 6l3-4 3 3 3-4 3 3 3-3 2 4"/></g>`,
    interviewer: `<g ${P}>${BODY}<circle cx="16" cy="11" r="2.6"/><circle cx="24" cy="11" r="2.6"/><path d="M18.6 11h2.8M17 17h6"/><path d="M20 22l-2 4 2 8 2-8z" stroke-width="1.4"/></g>`,
    ops: `<g ${P}>${BODY}<path d="M16 10h.1M24 10h.1M17 17h6"/><path d="M10 12a10 10 0 0 1 20 0"/><path d="M10 12v4"/></g>`
  };
  function characters() {
    document.querySelectorAll(".say[data-who]").forEach((el) => {
      const bubble = document.createElement("div");
      bubble.className = "b";
      if (el.dataset.name) bubble.innerHTML = `<span class="who">${esc(el.dataset.name)}</span>`;
      while (el.firstChild) bubble.appendChild(el.firstChild);
      el.innerHTML = `<svg viewBox="0 0 40 70" role="img" aria-label="${esc(el.dataset.name || el.dataset.who)}">${WHO[el.dataset.who] || WHO.you}</svg>`;
      el.appendChild(bubble);
    });
  }

  // ── card labels with a small icon ──
  const I = (p) => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${p}</svg>`;
  const ICONS = {
    q: I('<circle cx="12" cy="12" r="10"/><path d="M9.2 9a3 3 0 1 1 4 2.8c-.8.4-1.2 1-1.2 1.8V14M12 17.5v.2"/>'),
    warn: I('<path d="M12 3l10 18H2z"/><path d="M12 10v5M12 18v.2"/>'),
    pin: I('<path d="M8 3h8l-1.5 6 4 4H5.5l4-4z"/><path d="M12 13v8"/>'),
    bulb: I('<path d="M12 3a6 6 0 0 0-4 10.5V17h8v-3.5A6 6 0 0 0 12 3z"/><path d="M9.5 20h5"/>'),
    list: I('<path d="M8 6h12M8 12h12M8 18h12M4 6h.1M4 12h.1M4 18h.1"/>')
  };
  function cards() {
    // the label is real text in the source (<div class="lab">), so it prints and searches; this adds the icon
    document.querySelectorAll(".card[data-icon]>.lab").forEach((lab) => {
      lab.insertAdjacentHTML("afterbegin", ICONS[lab.parentElement.dataset.icon] || "");
    });
  }

  function swash() {
    document.querySelectorAll(".spread h2, .spread h1").forEach((h) => {
      h.insertAdjacentHTML("afterend", '<svg class="swash" viewBox="0 0 300 12" aria-hidden="true"><path d="M3 8 C 70 2, 150 11, 297 4" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round"/></svg>');
    });
  }

  // ── click a pasted figure to see it full size ──
  function zoom() {
    const box = document.createElement("div");
    box.className = "zoom";
    box.setAttribute("role", "dialog");
    box.setAttribute("aria-label", "Figure, full size");
    box.hidden = true;
    box.addEventListener("click", () => { box.hidden = true; });
    document.addEventListener("keydown", (e) => { if (e.key === "Escape") box.hidden = true; });
    document.body.appendChild(box);
    document.querySelectorAll("figure.paper img").forEach((img) => {
      img.title = "click to enlarge";
      img.addEventListener("click", () => { box.innerHTML = `<img src="${img.src}" alt="${esc(img.alt)}">`; box.hidden = false; });
    });
  }

  function pages() { document.querySelectorAll(".spread").forEach((p, i) => { p.dataset.page = i + 1; }); }

  function init() {
    code(); characters(); cards(); swash(); zoom(); pages(); theme();
    window.addEventListener("beforeprint", () => document.querySelectorAll("details").forEach((d) => { d.open = true; }));
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
