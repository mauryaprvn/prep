/* Prep Reader — reads markdown/ at runtime and renders it. No note is ever
   rewritten: the build script only indexes, and this file only displays. */

(function () {
  'use strict';

  var LS = {
    theme: 'prep.theme',
    fs: 'prep.fontsize',
    width: 'prep.width',
    focus: 'prep.focus',
    last: 'prep.lastdoc',
    open: 'prep.opentopics',
    scroll: 'prep.scroll.'
  };

  var FONT_SIZES = [16, 17, 18, 19, 21];
  var WIDTHS = [{ id: 'narrow', measure: '58ch' },
                { id: 'normal', measure: '68ch' },
                { id: 'wide',   measure: '80ch' }];

  var state = {
    index: null,
    notes: [],
    byId: {},
    order: [],
    current: null,
    token: 0,
    bodies: null,
    bodiesLoading: false,
    headings: [],
    mermaidReady: false,
    paletteHits: [],
    paletteCursor: 0
  };

  var $ = function (id) { return document.getElementById(id); };
  var el = {
    shell: $('shell'), crumb: $('crumb'), rail: $('rail'), topics: $('topics'),
    pane: $('pane'), doc: $('doc'), outline: $('outline'), progress: $('progress-bar'),
    veil: $('palette-veil'), input: $('palette-input'), results: $('palette-results'),
    scope: $('palette-scope'), toast: $('toast'), searchLabel: $('search-label')
  };

  /* ───────────────────────── small helpers ───────────────────────── */

  function store(key, value) { try { localStorage.setItem(key, value); } catch (e) {} }
  function recall(key, fallback) {
    try { var v = localStorage.getItem(key); return v === null ? fallback : v; }
    catch (e) { return fallback; }
  }

  function slugify(text) {
    return text.toLowerCase().trim()
      .replace(/[`*_~]/g, '')
      .replace(/[^a-z0-9]+/g, '-')
      .replace(/^-+|-+$/g, '') || 'section';
  }

  function escapeHtml(s) {
    return s.replace(/[&<>"]/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c];
    });
  }

  function toast(message) {
    el.toast.textContent = message;
    el.toast.classList.add('show');
    clearTimeout(toast._t);
    toast._t = setTimeout(function () { el.toast.classList.remove('show'); }, 1600);
  }

  function joinPath(dir, rel) {
    var parts = dir.split('/');
    rel.split('/').forEach(function (piece) {
      if (piece === '.' || piece === '') return;
      if (piece === '..') parts.pop();
      else parts.push(piece);
    });
    return parts.join('/');
  }

  /* ───────────────────────── reading preferences ───────────────────────── */

  function applyFontSize(px) {
    document.documentElement.style.setProperty('--fs', px + 'px');
    store(LS.fs, px);
  }

  function applyWidth(id) {
    var w = WIDTHS.filter(function (x) { return x.id === id; })[0] || WIDTHS[1];
    document.documentElement.style.setProperty('--measure', w.measure);
    store(LS.width, w.id);
    $('t-width').textContent = w.id.charAt(0).toUpperCase() + w.id.slice(1);
  }

  function applyTheme(mode) {
    var dark = mode === 'dark' ||
      (mode === 'auto' && window.matchMedia('(prefers-color-scheme: dark)').matches);
    document.documentElement.dataset.theme = dark ? 'dark' : 'light';
    document.documentElement.dataset.themeMode = mode;
    store(LS.theme, mode);
    $('t-theme').textContent = mode.charAt(0).toUpperCase() + mode.slice(1);
  }

  function setFocus(on) {
    document.body.classList.toggle('focus', on);
    $('t-focus').setAttribute('aria-pressed', on ? 'true' : 'false');
    store(LS.focus, on ? '1' : '0');
  }

  /* ───────────────────────── library rail ───────────────────────── */

  function buildRail() {
    var openSet = {};
    recall(LS.open, '').split(',').forEach(function (t) { if (t) openSet[t] = true; });

    el.topics.textContent = '';

    state.index.topics.forEach(function (topic) {
      var wrap = document.createElement('div');
      wrap.className = 'topic';
      wrap.dataset.topic = topic.id;
      if (openSet[topic.id]) wrap.classList.add('open');

      var btn = document.createElement('button');
      btn.className = 'topic-btn';
      btn.innerHTML = '<span class="caret">▶</span>' +
        '<span class="name">' + escapeHtml(topic.label) + '</span>' +
        '<span class="n">' + topic.count + '</span>';
      btn.addEventListener('click', function () {
        wrap.classList.toggle('open');
        var open = [];
        el.topics.querySelectorAll('.topic.open').forEach(function (n) { open.push(n.dataset.topic); });
        store(LS.open, open.join(','));
      });

      var body = document.createElement('div');
      body.className = 'topic-body';

      var notes = state.notes.filter(function (n) { return n.topic === topic.id; });
      var currentGroup = null;
      var list = null;

      notes.forEach(function (note) {
        if (note.groupLabel !== currentGroup) {
          currentGroup = note.groupLabel;
          if (currentGroup) {
            var label = document.createElement('p');
            label.className = 'group-label';
            label.textContent = currentGroup;
            body.appendChild(label);
          }
          list = document.createElement('div');
          list.className = 'note-list';
          body.appendChild(list);
        }
        var item = document.createElement('button');
        item.className = 'note-item';
        item.dataset.id = note.id;
        item.textContent = note.title;
        item.addEventListener('click', function () { go(note.id); });
        list.appendChild(item);
      });

      wrap.appendChild(btn);
      wrap.appendChild(body);
      el.topics.appendChild(wrap);
    });
  }

  function markRailActive(id) {
    el.topics.querySelectorAll('.note-item.on').forEach(function (n) { n.classList.remove('on'); });
    var item = el.topics.querySelector('.note-item[data-id="' + CSS.escape(id) + '"]');
    if (!item) return;
    item.classList.add('on');
    var topic = item.closest('.topic');
    if (topic && !topic.classList.contains('open')) topic.classList.add('open');
    var top = item.offsetTop;
    if (top < el.rail.scrollTop || top > el.rail.scrollTop + el.rail.clientHeight - 60) {
      el.rail.scrollTop = top - el.rail.clientHeight / 2;
    }
  }

  /* ───────────────────────── rendering ───────────────────────── */

  function renderMarkdown(text, note) {
    marked.setOptions({ gfm: true, breaks: false, headerIds: false, mangle: false });
    var host = document.createElement('div');
    host.innerHTML = marked.parse(text);

    // Drop the leading h1 — the article head already shows the title.
    var firstH1 = host.querySelector('h1');
    if (firstH1 && !firstH1.previousElementSibling) firstH1.remove();

    var seen = {};
    host.querySelectorAll('h2, h3, h4').forEach(function (h) {
      var base = slugify(h.textContent);
      seen[base] = (seen[base] || 0) + 1;
      h.id = seen[base] > 1 ? base + '-' + seen[base] : base;
    });

    host.querySelectorAll('pre > code').forEach(function (code) {
      var pre = code.parentNode;
      var lang = (code.className.match(/language-([\w+-]+)/) || [])[1] || '';

      if (lang === 'mermaid') {
        var fig = document.createElement('figure');
        fig.className = 'mermaid-figure bleed';
        fig.dataset.mermaid = code.textContent;
        fig.innerHTML = '<div class="slab"><pre><code>' +
          escapeHtml(code.textContent) + '</code></pre></div>';
        pre.replaceWith(fig);
        return;
      }

      var slab = document.createElement('div');
      slab.className = 'slab';
      pre.replaceWith(slab);
      slab.appendChild(pre);

      if (lang && lang !== 'text') {
        var chip = document.createElement('span');
        chip.className = 'lang';
        chip.textContent = lang;
        slab.appendChild(chip);
        if (hljs.getLanguage(lang)) code.dataset.pending = '1';
      }

      var copy = document.createElement('button');
      copy.className = 'copy';
      copy.textContent = 'copy';
      copy.addEventListener('click', function () {
        navigator.clipboard.writeText(code.textContent).then(function () {
          toast('Copied ' + (lang || 'code') + ' block');
        });
      });
      slab.appendChild(copy);
    });

    host.querySelectorAll('table').forEach(function (table) {
      var wrap = document.createElement('div');
      wrap.className = 'table-scroll bleed';
      table.replaceWith(wrap);
      wrap.appendChild(table);
    });

    host.querySelectorAll('img').forEach(function (img) {
      var src = img.getAttribute('src') || '';
      if (!/^([a-z]+:|\/|data:)/i.test(src)) img.src = '../' + joinPath(note.dir, src);
      img.loading = 'lazy';
      var p = img.parentNode;
      if (p && p.tagName === 'P' && p.childNodes.length === 1) {
        var fig = document.createElement('figure');
        fig.className = 'figure bleed';
        p.replaceWith(fig);
        fig.appendChild(img);
        if (img.alt) {
          var cap = document.createElement('figcaption');
          cap.textContent = img.alt;
          fig.appendChild(cap);
        }
      }
    });

    /* Every link has to be re-pointed, because the reader lives at /reader/ and
       routes on the URL hash. Left alone, an in-page "#section" link would be
       read as a route to a note called "section", and a repo-relative path
       would resolve against /reader/ instead of the repo root. */
    host.querySelectorAll('a[href]').forEach(function (a) {
      var href = a.getAttribute('href');
      if (!href) return;

      // External: open in a new tab so a LeetCode link doesn't close the reader.
      if (/^(https?:|mailto:)/i.test(href)) {
        a.target = '_blank';
        a.rel = 'noopener noreferrer';
        return;
      }

      // In-page anchor: rewrite onto this note's own route.
      if (href.charAt(0) === '#') {
        a.setAttribute('href', '#/' + note.id + '::' + href.slice(1));
        return;
      }

      var bits = href.split('#');
      var clean = bits[0];
      var frag = bits[1] || '';

      // Another note: route to it, and mark it if that note does not exist yet.
      if (/\.md$/i.test(clean)) {
        var target = joinPath(note.dir, clean)
          .replace(/^markdown\//, '').replace(/\.md$/i, '');
        a.setAttribute('href', '#/' + target + (frag ? '::' + frag : ''));
        if (!state.byId[target]) {
          a.classList.add('missing');
          a.title = 'No note at ' + clean + ' yet';
        }
        return;
      }

      // Anything else in the repo — a folder, a PDF, an asset.
      a.setAttribute('href', '../' + joinPath(note.dir, clean) + (frag ? '#' + frag : ''));
      a.target = '_blank';
      a.rel = 'noopener noreferrer';
    });

    return host;
  }

  function articleHead(note) {
    var head = document.createElement('header');
    head.className = 'doc-head';
    var trail = note.topicLabel + (note.groupLabel ? ' · ' + note.groupLabel : '');
    head.innerHTML =
      '<p class="kicker">' + escapeHtml(trail) + '</p>' +
      '<h1>' + escapeHtml(note.title) + '</h1>' +
      '<div class="meta">' +
        '<span>' + note.minutes + ' min read</span><i>·</i>' +
        '<span>' + note.words.toLocaleString() + ' words</span><i>·</i>' +
        '<span>' + note.sections + ' sections</span><i>·</i>' +
        '<span>updated ' + note.modified + '</span>' +
      '</div>';
    return head;
  }

  function pager(note) {
    var i = state.order.indexOf(note.id);
    var prev = i > 0 ? state.byId[state.order[i - 1]] : null;
    var next = i > -1 && i < state.order.length - 1 ? state.byId[state.order[i + 1]] : null;

    var wrap = document.createElement('nav');
    wrap.className = 'pager';

    [['Previous', prev, ''], ['Next', next, 'next']].forEach(function (spec) {
      var b = document.createElement('button');
      b.className = spec[2];
      if (spec[1]) {
        b.innerHTML = '<span>' + spec[0] + '</span><b>' + escapeHtml(spec[1].title) + '</b>';
        b.addEventListener('click', function () { go(spec[1].id); });
      } else {
        b.innerHTML = '<span>' + spec[0] + '</span><b>—</b>';
        b.disabled = true;
      }
      wrap.appendChild(b);
    });
    return wrap;
  }

  /* Insert a large tree without freezing the pane. Chunks are abandoned the
     moment a newer navigation starts, so a slow note cannot land on top of a
     faster one the reader has already moved to. */
  function mount(container, nodes, token, done) {
    // Small notes go in at once. Only the long ones are chunked, and the
    // chunks run on setTimeout rather than rAF: rAF stops in a background tab
    // and would leave the note permanently half-rendered.
    function flush(count) {
      var frag = document.createDocumentFragment();
      var stop = Math.min(nodes.length, i + count);
      while (i < stop) frag.appendChild(nodes[i++]);
      container.appendChild(frag);
    }

    var i = 0;
    if (nodes.length <= 240 || document.hidden) {
      flush(nodes.length);
      return done();
    }

    function chunk() {
      if (token !== state.token) return;
      flush(80);
      if (i < nodes.length) setTimeout(chunk, 0);
      else done();
    }
    chunk();
  }

  /* ───────────────────────── code + diagrams, lazily ───────────────────────── */

  /* Highlighting is done on demand as slabs come near the viewport. This runs
     off the scroll sweep rather than an IntersectionObserver: observers stop
     delivering in a tab that is not painting, which would leave code plain
     even after the reader comes back to it. */
  function highlightVisible() {
    var pending = el.doc.querySelectorAll('code[data-pending]');
    if (!pending.length) return;
    var ahead = window.innerHeight + 900;
    pending.forEach(function (code) {
      var box = code.getBoundingClientRect();
      if (box.top > ahead || box.bottom < -900) return;
      delete code.dataset.pending;
      try { hljs.highlightElement(code); } catch (e) {}
    });
  }

  function loadMermaid() {
    if (state.mermaidReady) return Promise.resolve();
    if (loadMermaid._p) return loadMermaid._p;
    loadMermaid._p = new Promise(function (resolve, reject) {
      var s = document.createElement('script');
      s.src = 'vendor/mermaid.min.js';
      s.onload = function () { state.mermaidReady = true; resolve(); };
      s.onerror = reject;
      document.head.appendChild(s);
    });
    return loadMermaid._p;
  }

  function drawDiagrams() {
    var figures = el.doc.querySelectorAll('.mermaid-figure[data-mermaid]');
    if (!figures.length) return;

    loadMermaid().then(function () {
      var dark = document.documentElement.dataset.theme === 'dark';
      mermaid.initialize({
        startOnLoad: false,
        theme: dark ? 'dark' : 'neutral',
        securityLevel: 'loose',
        fontFamily: 'ui-monospace, SFMono-Regular, Menlo, monospace'
      });
      figures.forEach(function (fig, n) {
        var source = fig.dataset.mermaid;
        var id = 'mmd-' + Date.now() + '-' + n;
        mermaid.render(id, source).then(function (out) {
          fig.innerHTML = out.svg;
          delete fig.dataset.mermaid;
        }).catch(function () {
          // leave the source block visible — a broken diagram is still readable text
        });
      });
    }).catch(function () { toast('Could not load the diagram renderer'); });
  }

  /* ───────────────────────── outline + scroll spy ───────────────────────── */

  function buildOutline(note) {
    var heads = Array.prototype.slice.call(el.doc.querySelectorAll('h2, h3'));
    state.headings = heads;

    var html = '<p class="rail-label">Contents</p>';
    if (heads.length) {
      html += '<ol>';
      heads.forEach(function (h) {
        html += '<li class="' + h.tagName.toLowerCase() + '" data-target="' + h.id + '">' +
          '<a href="#/' + note.id + '::' + h.id + '">' + escapeHtml(h.textContent) + '</a></li>';
      });
      html += '</ol>';
    } else {
      html += '<p class="stat" style="border:0;margin:0;padding-left:4px">No sections in this note.</p>';
    }

    html += '<div class="stat">' +
      '<div><b>' + note.minutes + '</b> min read</div>' +
      '<div><b>' + note.words.toLocaleString() + '</b> words</div>' +
      (note.images ? '<div><b>' + note.images + '</b> diagram' + (note.images > 1 ? 's' : '') + '</div>' : '') +
      '</div>';

    el.outline.innerHTML = html;

    el.outline.querySelectorAll('li a').forEach(function (a) {
      a.addEventListener('click', function (event) {
        event.preventDefault();
        var target = document.getElementById(a.parentNode.dataset.target);
        if (target) target.scrollIntoView({ block: 'start' });
        history.replaceState(null, '', a.getAttribute('href'));
      });
    });

    markSpy();
  }

  /* The active section is whichever heading last crossed the reading line. */
  function markSpy() {
    var heads = state.headings;
    if (!heads.length) return;

    var line = 150;  // the heading you are reading, not the one you just passed
    var active = null;
    for (var i = 0; i < heads.length; i++) {
      if (heads[i].getBoundingClientRect().top <= line) active = heads[i];
      else break;
    }
    if (!active) active = heads[0];
    if (markSpy.last === active) return;
    markSpy.last = active;

    var li = el.outline.querySelector('li[data-target="' + CSS.escape(active.id) + '"]');
    if (!li) return;
    el.outline.querySelectorAll('li.on').forEach(function (n) { n.classList.remove('on'); });
    li.classList.add('on');

    var top = li.offsetTop;
    if (top < el.outline.scrollTop || top > el.outline.scrollTop + el.outline.clientHeight - 50) {
      el.outline.scrollTop = top - el.outline.clientHeight / 2;
    }
  }

  /* ───────────────────────── routing ───────────────────────── */

  function go(id, anchor) {
    location.hash = '#/' + id + (anchor ? '::' + anchor : '');
  }

  function parseHash() {
    var raw = location.hash.replace(/^#\/?/, '');
    if (!raw) return null;
    var bits = raw.split('::');
    return { id: decodeURIComponent(bits[0]), anchor: bits[1] ? decodeURIComponent(bits[1]) : null };
  }

  function saveScroll() {
    if (!state.current) return;
    store(LS.scroll + state.current.id, String(Math.round(el.pane.scrollTop)));
  }

  function openNote(id, anchor) {
    var note = state.byId[id];
    if (!note) return showMissing(id);

    saveScroll();
    var token = ++state.token;
    state.current = note;
    store(LS.last, id);
    document.title = note.title + ' · Prep Reader';
    el.crumb.innerHTML = '<b>' + escapeHtml(note.path) + '</b>';
    markRailActive(id);

    fetch('../' + note.path, { cache: 'no-cache' })
      .then(function (r) {
        if (!r.ok) throw new Error(r.status + ' ' + r.statusText);
        return r.text();
      })
      .then(function (text) {
        if (token !== state.token) return; // a newer navigation won
        var host = renderMarkdown(text, note);
        var nodes = Array.prototype.slice.call(host.childNodes);

        el.doc.textContent = '';
        el.doc.appendChild(articleHead(note));
        el.pane.scrollTop = 0;

        mount(el.doc, nodes, token, function () {
          if (token !== state.token) return;
          el.doc.appendChild(pager(note));
          buildOutline(note);
          drawDiagrams();

          if (anchor) {
            var target = document.getElementById(anchor);
            if (target) target.scrollIntoView({ block: 'start' });
          } else {
            var saved = parseInt(recall(LS.scroll + id, '0'), 10);
            if (saved > 0) el.pane.scrollTo({ top: saved, behavior: 'instant' });
          }
          markSpy.last = null;
          sweep();
        });
      })
      .catch(function (err) {
        if (token !== state.token) return;
        el.doc.innerHTML = '<div class="notice"><h2>Could not read that note</h2>' +
          '<p><code>' + escapeHtml(note.path) + '</code> — ' + escapeHtml(String(err.message)) + '</p>' +
          '<p>The reader fetches notes straight from <code>markdown/</code>, so it has to be ' +
          'served from the repo root. Start it with <code>scripts/serve-reader.sh</code>.</p></div>';
      });
  }

  function showMissing(id) {
    el.doc.innerHTML = '<div class="notice"><h2>No note at that path</h2>' +
      '<p><code>' + escapeHtml(id) + '</code> is not in the index. It may have been renamed — ' +
      'rerun <code>python3 scripts/build-reader.py</code>, or press <code>⌘K</code> to search.</p></div>';
    el.outline.textContent = '';
    document.title = 'Prep Reader';
  }

  function route() {
    closePalette();
    var target = parseHash();
    if (!target) {
      var last = recall(LS.last, null);
      var id = last && state.byId[last] ? last : state.order[0];
      return go(id);
    }
    if (state.current && state.current.id === target.id && target.anchor) {
      var node = document.getElementById(target.anchor);
      if (node) { node.scrollIntoView({ block: 'start' }); return; }
    }
    openNote(target.id, target.anchor);
  }

  /* ───────────────────────── progress ───────────────────────── */

  function updateProgress() {
    var span = el.pane.scrollHeight - el.pane.clientHeight;
    var pct = span > 40 ? Math.min(1, el.pane.scrollTop / span) : 0;
    el.progress.style.width = (pct * 100).toFixed(1) + '%';
  }

  function sweep() {
    updateProgress();
    markSpy();
    highlightVisible();
  }

  var lastSweep = 0, sweepTimer = null;
  function onScroll() {
    var now = Date.now();
    var wait = 60 - (now - lastSweep);
    if (wait > 0) {
      if (!sweepTimer) sweepTimer = setTimeout(function () { sweepTimer = null; onScroll(); }, wait);
      return;
    }
    lastSweep = now;
    sweep();
  }

  el.pane.addEventListener('scroll', onScroll, { passive: true });
  window.addEventListener('resize', onScroll);

  window.addEventListener('beforeunload', saveScroll);

  /* ───────────────────────── search palette ───────────────────────── */

  function ensureBodies() {
    if (state.bodies || state.bodiesLoading) return;
    state.bodiesLoading = true;
    fetch('data/search.json', { cache: 'no-cache' })
      .then(function (r) { return r.json(); })
      .then(function (data) {
        var lower = {};
        Object.keys(data).forEach(function (k) { lower[k] = data[k].toLowerCase(); });
        state.bodies = { raw: data, lower: lower };
        state.bodiesLoading = false;
        el.scope.textContent = 'titles, sections & full text';
        if (!el.veil.hidden) runSearch(el.input.value);
      })
      .catch(function () {
        state.bodiesLoading = false;
        el.scope.textContent = 'titles & sections only';
      });
  }

  function highlight(text, query) {
    var at = text.toLowerCase().indexOf(query);
    if (at < 0) return escapeHtml(text);
    return escapeHtml(text.slice(0, at)) + '<mark>' +
      escapeHtml(text.slice(at, at + query.length)) + '</mark>' +
      escapeHtml(text.slice(at + query.length));
  }

  function runSearch(raw) {
    var query = raw.trim().toLowerCase();
    state.paletteHits = [];
    state.paletteCursor = 0;

    if (!query) {
      var recent = state.order.slice(0, 8).map(function (id) { return state.byId[id]; });
      var lastId = recall(LS.last, null);
      if (lastId && state.byId[lastId]) recent.unshift(state.byId[lastId]);
      paintResults([{ label: 'Jump to', hits: recent.slice(0, 8).map(noteHit) }], query);
      return;
    }

    var noteHits = [], headingHits = [], textHits = [];

    state.notes.forEach(function (note) {
      if (note.title.toLowerCase().indexOf(query) > -1 || note.id.toLowerCase().indexOf(query) > -1) {
        noteHits.push(noteHit(note));
      }
      note.headings.forEach(function (h) {
        if (headingHits.length > 24) return;
        if (h.text.toLowerCase().indexOf(query) > -1) {
          headingHits.push({
            id: note.id, anchor: slugify(h.text), ic: '§',
            title: h.text, path: note.topicLabel, snippet: null
          });
        }
      });
    });

    if (state.bodies && query.length > 2) {
      state.order.forEach(function (id) {
        if (textHits.length > 18) return;
        var body = state.bodies.lower[id];
        if (!body) return;
        var at = body.indexOf(query);
        if (at < 0) return;
        if (noteHits.some(function (h) { return h.id === id; })) return;
        var raw = state.bodies.raw[id];
        var from = Math.max(0, at - 52);
        var snippet = (from > 0 ? '…' : '') +
          raw.slice(from, at + query.length + 78).replace(/\s+/g, ' ') + '…';
        textHits.push({
          id: id, anchor: null, ic: 'txt',
          title: state.byId[id].title, path: state.byId[id].topicLabel, snippet: snippet
        });
      });
    }

    var groups = [];
    if (noteHits.length) groups.push({ label: 'Notes', hits: noteHits.slice(0, 12) });
    if (headingHits.length) groups.push({ label: 'Sections', hits: headingHits.slice(0, 12) });
    if (textHits.length) groups.push({ label: 'In the text', hits: textHits });
    paintResults(groups, query);
  }

  function noteHit(note) {
    return { id: note.id, anchor: null, ic: 'doc', title: note.title,
             path: note.topicLabel, snippet: null };
  }

  function paintResults(groups, query) {
    var html = '';
    var flat = [];

    groups.forEach(function (group) {
      if (!group.hits.length) return;
      html += '<p class="sec">' + group.label + '</p>';
      group.hits.forEach(function (hit) {
        var i = flat.length;
        flat.push(hit);
        html += '<div class="hit" data-i="' + i + '">' +
          '<span class="ic">' + hit.ic + '</span>' +
          '<span class="t">' + (query ? highlight(hit.title, query) : escapeHtml(hit.title)) +
          (hit.snippet ? '<span class="snip">' + (query ? highlight(hit.snippet, query) : escapeHtml(hit.snippet)) + '</span>' : '') +
          '</span>' +
          '<span class="p">' + escapeHtml(hit.path) + '</span></div>';
      });
    });

    if (!flat.length) {
      html = '<p class="empty">Nothing matches “' + escapeHtml(query) + '”.' +
        (state.bodies ? '' : ' Full-text search is still loading.') + '</p>';
    }

    state.paletteHits = flat;
    el.results.innerHTML = html;
    el.results.querySelectorAll('.hit').forEach(function (node) {
      node.addEventListener('click', function () { chooseHit(parseInt(node.dataset.i, 10)); });
      node.addEventListener('mousemove', function () { moveCursor(parseInt(node.dataset.i, 10)); });
    });
    moveCursor(0);
  }

  function moveCursor(i) {
    if (!state.paletteHits.length) return;
    state.paletteCursor = Math.max(0, Math.min(state.paletteHits.length - 1, i));
    el.results.querySelectorAll('.hit.on').forEach(function (n) { n.classList.remove('on'); });
    var node = el.results.querySelector('.hit[data-i="' + state.paletteCursor + '"]');
    if (!node) return;
    node.classList.add('on');
    var top = node.offsetTop, bottom = top + node.offsetHeight;
    if (top < el.results.scrollTop) el.results.scrollTop = top - 8;
    else if (bottom > el.results.scrollTop + el.results.clientHeight) {
      el.results.scrollTop = bottom - el.results.clientHeight + 8;
    }
  }

  function chooseHit(i) {
    var hit = state.paletteHits[i];
    if (!hit) return;
    closePalette();
    go(hit.id, hit.anchor);
  }

  function openPalette() {
    ensureBodies();
    el.veil.hidden = false;
    el.input.value = '';
    runSearch('');
    el.input.focus();
  }

  function closePalette() { el.veil.hidden = true; el.input.blur(); }

  el.input.addEventListener('input', function () { runSearch(el.input.value); });
  el.veil.addEventListener('mousedown', function (event) {
    if (event.target === el.veil) closePalette();
  });
  el.input.addEventListener('keydown', function (event) {
    if (event.key === 'ArrowDown') { event.preventDefault(); moveCursor(state.paletteCursor + 1); }
    else if (event.key === 'ArrowUp') { event.preventDefault(); moveCursor(state.paletteCursor - 1); }
    else if (event.key === 'Enter') { event.preventDefault(); chooseHit(state.paletteCursor); }
    else if (event.key === 'Escape') { event.preventDefault(); closePalette(); }
  });

  /* ───────────────────────── controls ───────────────────────── */

  $('open-palette').addEventListener('click', openPalette);

  $('t-focus').addEventListener('click', function () {
    setFocus(!document.body.classList.contains('focus'));
  });

  $('t-theme').addEventListener('click', function () {
    var modes = ['auto', 'light', 'dark'];
    var next = modes[(modes.indexOf(document.documentElement.dataset.themeMode) + 1) % 3];
    applyTheme(next);
    if (el.doc.querySelector('.mermaid-figure')) {
      var at = el.pane.scrollTop;
      openNote(state.current.id);
      setTimeout(function () { el.pane.scrollTo({ top: at, behavior: 'instant' }); }, 60);
    }
  });

  $('t-width').addEventListener('click', function () {
    var current = recall(LS.width, 'normal');
    var i = WIDTHS.map(function (w) { return w.id; }).indexOf(current);
    applyWidth(WIDTHS[(i + 1) % WIDTHS.length].id);
  });

  function stepFont(delta) {
    var current = parseInt(recall(LS.fs, '18'), 10);
    var i = FONT_SIZES.indexOf(current);
    if (i < 0) i = 2;
    applyFontSize(FONT_SIZES[Math.max(0, Math.min(FONT_SIZES.length - 1, i + delta))]);
  }
  $('t-bigger').addEventListener('click', function () { stepFont(1); });
  $('t-smaller').addEventListener('click', function () { stepFont(-1); });
  $('t-rail').addEventListener('click', function () {
    document.body.classList.toggle('rail-open');
  });

  document.addEventListener('keydown', function (event) {
    var typing = /^(INPUT|TEXTAREA)$/.test(event.target.tagName);

    if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
      event.preventDefault();
      return el.veil.hidden ? openPalette() : closePalette();
    }
    if (typing) return;

    if (event.key === '/') { event.preventDefault(); return openPalette(); }
    if (event.key === 'Escape') return closePalette();
    if (event.metaKey || event.ctrlKey || event.altKey) return;

    var key = event.key.toLowerCase();
    if (key === 'f') { event.preventDefault(); setFocus(!document.body.classList.contains('focus')); }
    else if (key === 't') { $('t-theme').click(); }
    else if (key === 'w') { $('t-width').click(); }
    else if (key === '\\') { document.body.classList.toggle('rail-open'); }
    else if (key === '[' || key === ']') {
      if (!state.current) return;
      var i = state.order.indexOf(state.current.id) + (key === ']' ? 1 : -1);
      if (i >= 0 && i < state.order.length) go(state.order[i]);
    }
  });

  window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', function () {
    if (document.documentElement.dataset.themeMode === 'auto') applyTheme('auto');
  });

  window.addEventListener('hashchange', route);

  /* ───────────────────────── boot ───────────────────────── */

  applyTheme(recall(LS.theme, 'auto'));
  applyFontSize(parseInt(recall(LS.fs, '18'), 10));
  applyWidth(recall(LS.width, 'normal'));
  setFocus(recall(LS.focus, '0') === '1');
  if (window.innerWidth <= 860) $('t-rail').hidden = false;

  fetch('data/index.json', { cache: 'no-cache' })
    .then(function (r) {
      if (!r.ok) throw new Error('index.json ' + r.status);
      return r.json();
    })
    .then(function (index) {
      state.index = index;
      state.notes = index.notes;
      index.notes.forEach(function (n) { state.byId[n.id] = n; });
      state.order = index.notes.map(function (n) { return n.id; });

      el.searchLabel.textContent = 'Search ' + index.counts.notes + ' notes';
      buildRail();
      route();
    })
    .catch(function (err) {
      el.doc.innerHTML = '<div class="notice"><h2>The index has not been built</h2>' +
        '<p>' + escapeHtml(String(err.message)) + '</p>' +
        '<p>Run <code>python3 scripts/build-reader.py</code> from the repo root, then serve ' +
        'the repo with <code>scripts/serve-reader.sh</code> and reload.</p></div>';
    });
})();
