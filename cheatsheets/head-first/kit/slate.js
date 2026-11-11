/* Head First "slate" theme script. Runs after hf.js has drawn the figures.
   SVG lettering in the kit and in chapter sources is sized for Caveat, which is about a fifth
   narrower than the sans font this theme uses, so every SVG text size is scaled down to fit. */
(() => {
  const SCALE = 0.8;
  function scale() {
    document.querySelectorAll("svg text").forEach((t) => {
      if (t.dataset.slate) return;
      const size = parseFloat(t.getAttribute("font-size"));
      if (size) t.setAttribute("font-size", (size * SCALE).toFixed(1));
      t.dataset.slate = "1";
    });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", scale);
  else scale();
})();
