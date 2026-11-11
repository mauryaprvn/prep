/* Prototype study reader: theme, outline tracking, search palette, reading status. */
(function () {
  'use strict';

  var root = window.RN_ROOT || '';
  var doc = document;
  var htmlEl = doc.documentElement;
  var store = {
    get: function (k, d) { try { return localStorage.getItem(k) || d; } catch (e) { return d; } },
    set: function (k, v) { try { localStorage.setItem(k, v); } catch (e) {} },
    json: function (k, d) { try { return JSON.parse(localStorage.getItem(k)) || d; } catch (e) { return d; } }
  };

  /* ---------- theme and type scale ---------- */
  var THEMES = ['', 'light', 'paper', 'dark'];
  var themeBtn = doc.querySelector('[data-theme-cycle]');
  if (themeBtn) {
    themeBtn.addEventListener('click', function () {
      var now = htmlEl.getAttribute('data-theme') || '';
      var next = THEMES[(THEMES.indexOf(now) + 1) % THEMES.length];
      if (next) { htmlEl.setAttribute('data-theme', next); store.set('rn-theme', next); }
      else { htmlEl.removeAttribute('data-theme'); store.set('rn-theme', ''); }
      themeBtn.title = 'Theme: ' + (next || 'system');
    });
  }
  var SIZES = [17, 18, 19, 20, 21, 22];
  function setSize(step) {
    var cur = parseInt(store.get('rn-size', '19px'), 10) || 19;
    var i = SIZES.indexOf(cur);
    if (i < 0) i = 2;
    i = Math.min(SIZES.length - 1, Math.max(0, i + step));
    var px = SIZES[i] + 'px';
    htmlEl.style.setProperty('--base', px);
    store.set('rn-size', px);
  }
  var up = doc.querySelector('[data-size="up"]');
  var down = doc.querySelector('[data-size="down"]');
  if (up) up.addEventListener('click', function () { setSize(1); });
  if (down) down.addEventListener('click', function () { setSize(-1); });

  /* ---------- rail toggle ---------- */
  var railBtn = doc.querySelector('[data-toggle="rail"]');
  if (railBtn) railBtn.addEventListener('click', function () { doc.body.classList.toggle('rail-open'); });

  /* ---------- scroll the rail to the current note ---------- */
  var here = doc.querySelector('.rail-group li.here');
  if (here) {
    var rail = doc.querySelector('.rail-left');
    if (rail) rail.scrollTop = Math.max(0, here.offsetTop - rail.clientHeight / 2);
  }

  /* ---------- copy buttons ---------- */
  Array.prototype.forEach.call(doc.querySelectorAll('.prose pre'), function (pre) {
    var btn = doc.createElement('button');
    btn.className = 'copy-btn';
    btn.type = 'button';
    btn.textContent = 'Copy';
    btn.addEventListener('click', function () {
      var code = pre.querySelector('code');
      navigator.clipboard.writeText(code ? code.innerText : pre.innerText).then(function () {
        btn.textContent = 'Copied';
        setTimeout(function () { btn.textContent = 'Copy'; }, 1200);
      });
    });
    pre.appendChild(btn);
  });

  /* ---------- tabs ---------- */
  Array.prototype.forEach.call(doc.querySelectorAll('.tabs'), function (group) {
    var tabs = group.querySelectorAll('[role="tab"]');
    group.addEventListener('click', function (e) {
      var tab = e.target.closest('[role="tab"]');
      if (!tab) return;
      Array.prototype.forEach.call(tabs, function (t) {
        var pane = doc.getElementById(t.getAttribute('aria-controls'));
        var on = t === tab;
        t.setAttribute('aria-selected', on ? 'true' : 'false');
        if (pane) pane.hidden = !on;
      });
    });
  });

  /* ---------- outline tracking and progress ---------- */
  var links = Array.prototype.slice.call(doc.querySelectorAll('.outline a'));
  var heads = links.map(function (a) { return doc.getElementById(a.getAttribute('href').slice(1)); });
  var bar = doc.querySelector('.progress-bar');
  var active = -1;

  function onScroll() {
    if (bar) {
      var max = doc.documentElement.scrollHeight - window.innerHeight;
      bar.style.width = (max > 0 ? (window.scrollY / max) * 100 : 0) + '%';
    }
    if (!heads.length) return;
    var i = 0;
    for (var k = 0; k < heads.length; k++) {
      if (heads[k] && heads[k].getBoundingClientRect().top < 120) i = k;
    }
    if (i !== active) {
      if (links[active]) links[active].classList.remove('active');
      links[i].classList.add('active');
      active = i;
      var railR = doc.querySelector('.rail-right');
      if (railR) {
        var t = links[i].offsetTop - railR.clientHeight / 2;
        if (Math.abs(railR.scrollTop - t) > 60) railR.scrollTop = Math.max(0, t);
      }
    }
  }
  var ticking = false;
  window.addEventListener('scroll', function () {
    if (ticking) return;
    ticking = true;
    requestAnimationFrame(function () { onScroll(); ticking = false; });
  }, { passive: true });
  onScroll();

  /* ---------- reading status ---------- */
  var url = doc.body.getAttribute('data-url');
  var title = doc.body.getAttribute('data-title');
  var marks = store.json('rn-status', {});

  function paintStatus() {
    Array.prototype.forEach.call(doc.querySelectorAll('.status button'), function (b) {
      b.setAttribute('aria-pressed', marks[url] && marks[url].s === b.dataset.status ? 'true' : 'false');
    });
    Array.prototype.forEach.call(doc.querySelectorAll('.rail-group a[data-url]'), function (a) {
      var m = marks[a.dataset.url];
      if (m && m.s) a.setAttribute('data-status', m.s); else a.removeAttribute('data-status');
    });
  }
  Array.prototype.forEach.call(doc.querySelectorAll('.status button'), function (b) {
    b.addEventListener('click', function () {
      var s = b.dataset.status;
      if (marks[url] && marks[url].s === s) delete marks[url];
      else marks[url] = { s: s, t: title, at: Date.now() };
      store.set('rn-status', JSON.stringify(marks));
      paintStatus();
    });
  });
  if (url && url !== 'index.html') {
    if (!marks[url]) marks[url] = { s: 'reading', t: title, at: Date.now() };
    else marks[url].at = Date.now();
    store.set('rn-status', JSON.stringify(marks));
  }
  paintStatus();

  /* ---------- resume where you stopped ---------- */
  var posKey = 'rn-pos:' + url;
  if (!location.hash) {
    var saved = store.get(posKey, '');
    if (saved) {
      var el = doc.getElementById(saved);
      if (el) el.scrollIntoView();
    }
  }
  window.addEventListener('beforeunload', function () {
    if (heads.length && links[active]) store.set(posKey, links[active].getAttribute('href').slice(1));
  });

  /* ---------- home page queues ---------- */
  if (doc.body.classList.contains('home')) {
    var all = Object.keys(marks).map(function (u) { return { u: u, m: marks[u] }; });
    var recent = all.filter(function (x) { return x.m.s === 'reading'; })
      .sort(function (a, b) { return b.m.at - a.m.at; }).slice(0, 5);
    var review = all.filter(function (x) { return x.m.s === 'review'; })
      .sort(function (a, b) { return a.m.at - b.m.at; }).slice(0, 8);
    var queues = doc.querySelectorAll('.queue');
    fill(queues[0], recent);
    fill(queues[1], review);
    function fill(section, rows) {
      if (!section || !rows.length) return;
      section.hidden = false;
      section.querySelector('.queue-list').innerHTML = rows.map(function (r) {
        return '<li><a href="' + r.u + '">' + esc(r.m.t || r.u) +
          '<span class="q-group">' + r.u.split('/')[0].replace(/-/g, ' ') + '</span></a></li>';
      }).join('');
    }
  }

  function esc(s) {
    return String(s).replace(/[&<>"]/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c];
    });
  }

  /* ---------- search palette ---------- */
  var palette = doc.querySelector('.palette');
  var input = palette && palette.querySelector('input');
  var results = palette && palette.querySelector('.palette-results');
  var index = null;
  var sel = 0;

  function openPalette() {
    if (!palette) return;
    palette.hidden = false;
    input.value = '';
    results.innerHTML = '<li class="palette-empty">Type to search 200+ notes</li>';
    input.focus();
    if (!index) {
      fetch(root + 'search.json').then(function (r) { return r.json(); }).then(function (data) {
        index = data;
        if (input.value) run(input.value);
      });
    }
  }
  function closePalette() { if (palette) palette.hidden = true; }

  function run(q) {
    if (!index) return;
    var phrase = q.toLowerCase().trim();
    var terms = phrase.split(/\s+/).filter(Boolean);
    if (!terms.length) { results.innerHTML = '<li class="palette-empty">Type to search 200+ notes</li>'; return; }
    var hits = [];
    for (var i = 0; i < index.length; i++) {
      var row = index[i];
      var score = 0;
      var tl = row.t.toLowerCase(), hl = (row.h || '').toLowerCase(), xl = row.x.toLowerCase();
      /* An exact phrase beats the same words scattered across a section. */
      if (terms.length > 1) {
        if (tl.indexOf(phrase) >= 0) score += 120;
        if (hl.indexOf(phrase) >= 0) score += 90;
        if (xl.indexOf(phrase) >= 0) score += 40;
      }
      var all = true;
      for (var j = 0; j < terms.length; j++) {
        var t = terms[j];
        var gain = 0;
        if (tl.indexOf(t) >= 0) gain += 12;
        if (hl.indexOf(t) >= 0) gain += 8;
        var n = xl.split(t).length - 1;
        if (n) gain += Math.min(5, n);
        if (!gain) { all = false; break; }
        score += gain;
      }
      if (all && score > 0) hits.push({ row: row, score: score });
    }
    hits.sort(function (a, b) { return b.score - a.score; });
    hits = hits.slice(0, 24);
    if (!hits.length) { results.innerHTML = '<li class="palette-empty">Nothing matched “' + esc(q) + '”</li>'; return; }
    sel = 0;
    results.innerHTML = hits.map(function (h, i) {
      var r = h.row;
      var href = root + r.u + (r.i ? '#' + r.i : '');
      var path = r.g + (r.h ? ' › ' + esc(r.h) : '');
      return '<li' + (i === 0 ? ' class="sel"' : '') + '><a href="' + href + '">' +
        '<div class="pr-head">' + esc(r.t) + '</div>' +
        '<div class="pr-path">' + path + '</div>' +
        '<div class="pr-snip">' + snippet(r.x, terms) + '</div></a></li>';
    }).join('');
  }

  function snippet(text, terms) {
    var low = text.toLowerCase();
    var at = -1;
    for (var i = 0; i < terms.length && at < 0; i++) at = low.indexOf(terms[i]);
    if (at < 0) at = 0;
    var start = Math.max(0, at - 60);
    var cut = text.slice(start, start + 180);
    cut = esc(cut);
    terms.forEach(function (t) {
      cut = cut.replace(new RegExp('(' + t.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + ')', 'ig'), '<mark>$1</mark>');
    });
    return (start > 0 ? '…' : '') + cut + '…';
  }

  Array.prototype.forEach.call(doc.querySelectorAll('[data-open="palette"]'), function (b) {
    b.addEventListener('click', openPalette);
  });
  if (palette) {
    palette.addEventListener('click', function (e) { if (e.target === palette) closePalette(); });
    var timer;
    input.addEventListener('input', function () {
      clearTimeout(timer);
      timer = setTimeout(function () { run(input.value.trim()); }, 60);
    });
    input.addEventListener('keydown', function (e) {
      var rows = results.querySelectorAll('li');
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault();
        if (!rows.length) return;
        rows[sel] && rows[sel].classList.remove('sel');
        sel = (sel + (e.key === 'ArrowDown' ? 1 : rows.length - 1)) % rows.length;
        rows[sel].classList.add('sel');
        rows[sel].scrollIntoView({ block: 'nearest' });
      } else if (e.key === 'Enter') {
        var a = rows[sel] && rows[sel].querySelector('a');
        if (a) location.href = a.getAttribute('href');
      } else if (e.key === 'Escape') {
        closePalette();
      }
    });
  }

  /* ---------- keyboard ---------- */
  doc.addEventListener('keydown', function (e) {
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); openPalette(); return; }
    var tag = (e.target.tagName || '').toLowerCase();
    if (tag === 'input' || tag === 'textarea' || e.metaKey || e.ctrlKey || e.altKey) return;
    if (e.key === '/') { e.preventDefault(); openPalette(); return; }
    if (e.key === 'Escape') { closePalette(); doc.body.classList.remove('rail-open'); return; }
    if (e.key === '[' || e.key === ']') {
      var sel2 = e.key === '[' ? '.pager-prev' : '.pager-next';
      var link = doc.querySelector(sel2);
      if (link) location.href = link.getAttribute('href');
      return;
    }
    if (e.key === 'j' || e.key === 'k') {
      if (!heads.length) return;
      var next = Math.min(heads.length - 1, Math.max(0, active + (e.key === 'j' ? 1 : -1)));
      if (heads[next]) heads[next].scrollIntoView();
    }
  });

  /* ---------- prefetch on hover ---------- */
  var seen = {};
  doc.addEventListener('mouseover', function (e) {
    var a = e.target.closest && e.target.closest('a[href$=".html"]');
    if (!a) return;
    var href = a.getAttribute('href');
    if (seen[href]) return;
    seen[href] = 1;
    var l = doc.createElement('link');
    l.rel = 'prefetch';
    l.href = href;
    doc.head.appendChild(l);
  });
})();
