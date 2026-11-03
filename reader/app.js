/* Prep Reader — reads markdown/ at runtime and renders it. No note is ever
   rewritten: the build script only indexes, and this file only displays. */

(function () {
  'use strict';

  // One token per page load: a reload fetches edited diagrams instead of cached copies.
  var ASSET_VERSION = String(Date.now());

  var LS = {
    theme: 'prep.theme',
    fs: 'prep.fontsize',
    width: 'prep.width',
    focus: 'prep.focus',
    recall: 'prep.recall',
    read: 'prep.read',
    progress: 'prep.progress.',
    last: 'prep.lastdoc',
    open: 'prep.opentopics',
    closed: 'prep.closedgroups',
    scroll: 'prep.scroll.',
    spot: 'prep.spot.',
    railClosed: 'prep.railclosed',
    outlineClosed: 'prep.outlineclosed',
    members: 'prep.classmembers',
    folds: 'prep.folds.',
    skin: 'prep.skin',
    skinFor: 'prep.skin.'
  };

  // Keep links saved before the AI engineering lessons gained reading-order prefixes.
  var LEGACY_NOTE_IDS = {
    'ai/ai-engineering/ai-engineering-roadmap-for-go-developers': 'ai/ai-engineering/00-ai-engineering-roadmap',
    'ai/ai-engineering/first-go-bug-fix': 'ai/ai-engineering/01-fix-a-go-bug-with-a-coding-agent',
    'ai/ai-engineering/first-model-call': 'ai/ai-engineering/02-call-a-model-from-go',
    'ai/ai-engineering/typed-incident-triage': 'ai/ai-engineering/03-return-typed-incident-triage',
    'ai/ai-engineering/first-tool-call': 'ai/ai-engineering/04-call-one-tool',
    'ai/ai-engineering/bounded-agent-loop': 'ai/ai-engineering/05-build-a-bounded-agent-loop',
    'ai/ai-engineering/first-mcp-server': 'ai/ai-engineering/06-build-an-mcp-server',
    'ai/ai-engineering/first-skill': 'ai/ai-engineering/07-package-pod-triage-as-a-skill',
    'ai/ai-engineering/ground-answers-in-evidence': 'ai/ai-engineering/08-ground-answers-in-evidence'
  };

  var FONT_SIZES = [16, 17, 18, 19, 21];
  // Motion turns off when the system asks for reduced motion.
  var reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
  function motionOK() { return !reduceMotion.matches; }

  // Switching an example uses a short fade without moving the text.
  function rcEnter(node) {
    if (!node || !motionOK() || !node.animate) return;
    node.animate([{ opacity: .65 }, { opacity: 1 }],
      { duration: 140, easing: 'ease-out' });
  }

  var WIDTHS = [{ id: 'narrow', measure: '72ch' },
                { id: 'normal', measure: '88ch' },
                { id: 'wide',   measure: '104ch' }];

  var state = {
    index: null,
    notes: [],
    byId: {},
    labs: [],
    labById: {},
    responsibilities: {},
    roles: {},
    diagramClasses: {},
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
    shell: $('shell'), topbar: document.querySelector('.topbar'), crumb: $('crumb'), rail: $('rail'), topics: $('topics'),
    pane: $('pane'), doc: $('doc'), outline: $('outline'), progress: $('progress-bar'),
    veil: $('palette-veil'), input: $('palette-input'), results: $('palette-results'),
    scope: $('palette-scope'), toast: $('toast'), searchLabel: $('search-label'),
    lightbox: $('lightbox'), lbStage: $('lightbox-stage'), lbScale: $('lb-scale'),
    keys: $('keys-veil')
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

  // A heading's text without the "#" section link placed in front of it.
  function headingText(h) {
    var mark = h.querySelector('.h-anchor');
    return mark ? h.textContent.slice(mark.textContent.length) : h.textContent;
  }

  function escapeHtml(s) {
    return s.replace(/[&<>"]/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c];
    });
  }

  /* Tabs over real code fences.

     A `:: tab Title` paragraph names the fence that follows it; a run of such
     pairs becomes one tab widget. Same syntax and same approach as the Typora
     "Tabs" plugin, so one note source renders as real tabs in both places.

     The point of naming ordinary fences rather than inventing a ```tab
     container: each panel is a code block this page already rendered and
     styled, so it inherits the reader's own code theme for free. Nothing here
     draws or highlights code. This must therefore run *after* the pre > code
     pass that wraps each block in a .slab. */
  var TAB_MARKER = /^::\s*tab\s+(.+?)\s*$/;

  function tabMarkerTitle(node) {
    if (!node || node.tagName !== 'P') return null;
    var m = (node.textContent || '').trim().match(TAB_MARKER);
    return m ? m[1] : null;
  }

  function isTabPanelBlock(node) {
    return !!node && (node.classList.contains('slab') || node.tagName === 'PRE');
  }

  function buildTabWidgets(host) {
    var blocks = Array.prototype.slice.call(host.children);

    for (var i = 0; i < blocks.length; i++) {
      var group = [];
      var j = i;

      while (j + 1 < blocks.length) {
        var title = tabMarkerTitle(blocks[j]);
        if (title === null || !isTabPanelBlock(blocks[j + 1])) break;
        group.push({ title: title, marker: blocks[j], block: blocks[j + 1] });
        j += 2;
      }

      if (!group.length) continue;
      buildTabWidget(group);
      i = j - 1;
    }
  }

  function buildTabWidget(group) {
    var wrap = document.createElement('div');
    wrap.className = 'tab-widget';
    var nav = document.createElement('div');
    nav.className = 'tab-widget-nav';
    var panels = document.createElement('div');
    panels.className = 'tab-widget-panels';

    group[0].marker.parentNode.insertBefore(wrap, group[0].marker);

    group.forEach(function (pair, i) {
      var btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'tab-widget-btn' + (i === 0 ? ' active' : '');
      btn.textContent = pair.title;

      var panel = document.createElement('div');
      panel.className = 'tab-widget-panel' + (i === 0 ? ' active' : '');
      panel.appendChild(pair.block);

      pair.marker.remove();
      nav.appendChild(btn);
      panels.appendChild(panel);
    });

    wrap.appendChild(nav);
    wrap.appendChild(panels);
    wireTabWidget(wrap);
  }

  /* Bind a tab widget's buttons to its own panels, by position. A copy made with
     cloneNode has no listeners, so a renderer that copies a section's nodes (Core
     Types) calls this again on each copied widget. */
  function wireTabWidget(wrap) {
    var nav = wrap.querySelector(':scope > .tab-widget-nav');
    var panels = wrap.querySelector(':scope > .tab-widget-panels');
    if (!nav || !panels) return;
    var btns = Array.prototype.slice.call(nav.children);
    var pans = Array.prototype.slice.call(panels.children);
    btns.forEach(function (btn, i) {
      btn.addEventListener('click', function () {
        btns.forEach(function (b) { b.classList.remove('active'); });
        pans.forEach(function (p) { p.classList.remove('active'); });
        btn.classList.add('active');
        if (pans[i]) pans[i].classList.add('active');
      });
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
    document.documentElement.style.setProperty('--study-measure', 'calc(var(--fs) * ' + (parseFloat(w.measure) * 0.6) + ')');
    store(LS.width, w.id);
    $('t-width').setAttribute('aria-label', 'Reading width: ' + w.id);
    $('t-width').title = 'Reading width: ' + w.id + ' (w)';
  }

  /* Light and dark are two separate sets: a theme appears in the appearance
     it was drawn for, and the sets need not hold the same themes or the same
     number of them. The reader's choice is remembered per appearance, so
     flipping light to dark returns to the theme they last picked there. */
  function skinsFor(shade) {
    return SKINS.filter(function (k) { return k.shades.indexOf(shade) >= 0; });
  }

  function skinWorksIn(id, shade) {
    return skinsFor(shade).some(function (k) { return k.id === id; });
  }

  function skinFor(shade) {
    var want = recall(LS.skinFor + shade, '');
    if (RETIRED_SKINS[want]) want = RETIRED_SKINS[want];
    if (want && skinWorksIn(want, shade)) return want;
    return skinsFor(shade)[0].id;
  }

  function resolveShade(mode) {
    if (mode === 'light' || mode === 'dark') return mode;
    return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  }

  /* Switch appearance, and bring that appearance's own theme with it. */
  function applyTheme(mode) {
    var shade = resolveShade(mode);
    document.documentElement.dataset.theme = shade;
    document.documentElement.dataset.themeMode = mode;
    store(LS.theme, mode);
    var b = $('t-theme');
    b.textContent = { auto: '\u25D0', light: '\u2600', dark: '\u263E' }[mode] || '\u25D0';
    b.setAttribute('aria-label', 'Appearance: ' + mode);
    b.title = 'Appearance: ' + mode + ' (t)';
    setSkin(skinFor(shade));
    if (!$('skins-veil').hidden) paintSkins();
  }

  /* Put a theme on the page without touching the appearance or the memory. */
  function setSkin(id) {
    document.documentElement.dataset.skin = id;
    store(LS.skin, id);
  }

  /* The library (left) and the contents (right) each collapse on their own.
     On a phone the library is a drawer instead, opened with the same button. */
  function setPanel(which, closed) {
    document.body.classList.toggle(which + '-closed', closed);
    $('t-' + which).setAttribute('aria-pressed', closed ? 'false' : 'true');
    store(which === 'rail' ? LS.railClosed : LS.outlineClosed, closed ? '1' : '0');
  }

  function toggleRail() {
    if (window.innerWidth <= 860) return document.body.classList.toggle('rail-open');
    setPanel('rail', !document.body.classList.contains('rail-closed'));
  }

  function toggleOutline() {
    setPanel('outline', !document.body.classList.contains('outline-closed'));
  }

  function setFocus(on) {
    document.body.classList.toggle('focus', on);
    $('t-focus').setAttribute('aria-pressed', on ? 'true' : 'false');
    store(LS.focus, on ? '1' : '0');
  }

  /* Themes change colours, type and small details; the content stays the same.
     Each theme is one file in reader/themes/ with a light and a dark palette,
     linked from index.html. To add one, add a file, a <link>, and a row here. */
  var SKINS = [
    { id: 'paper', name: 'Paper', shades: ['light', 'dark'], blurb: 'IBM Plex Sans, rounded cards and tinted fills' },
    { id: 'marginalia', name: 'Marginalia', shades: ['light', 'dark'], blurb: 'Ruled notebook stock, handwritten labels, drawn boxes and pen-ink accents' },
    { id: 'letterpress', name: 'Letterpress', shades: ['light', 'dark'], blurb: 'Charter on warm paper, centred section marks, drop caps, no colour at all' },
    { id: 'blueprint', name: 'Blueprint', shades: ['light'], blurb: 'A drafting sheet: title blocks, a construction grid, ticked code plates, numbered drawings' },
    { id: 'cut-paste', name: 'Cut & Paste', shades: ['light'], blurb: 'Bricolage headings, cut-paper labels, ink borders and Gochi Hand annotations' },
    { id: 'night-journal', name: 'Night Journal', shades: ['dark'], blurb: 'Newsreader prose, amber handwriting and charcoal stock' },
    { id: 'chalk', name: 'Chalk', shades: ['dark'], blurb: 'A slate board: written headings, coloured chalks, ticked lists and nothing boxed' }
  ];

  /* Themes retired along the way; a stored id maps to the nearest survivor so
     an existing reader does not snap back to the default. The pre-paint script
     in index.html keeps its own copy of this map and must agree with it. */
  var RETIRED_SKINS = {
    classic: 'paper', notebook: 'paper', nordic: 'paper', pastel: 'paper', minimal: 'paper',
    workbook: 'marginalia', sepia: 'marginalia',
    ink: 'letterpress', swiss: 'letterpress',
    console: 'blueprint', tokyo: 'blueprint', terminal: 'chalk'
  };


  function applySkin(id, shade) {
    if (RETIRED_SKINS[id]) id = RETIRED_SKINS[id];
    shade = shade || document.documentElement.dataset.theme || 'light';
    if (!skinWorksIn(id, shade)) {
      var k = SKINS.filter(function (x) { return x.id === id; })[0];
      if (!k) { id = skinsFor(shade)[0].id; } else { shade = k.shades[0]; }
    }
    // Picking a card pins the appearance; auto would fight the choice.
    document.documentElement.dataset.theme = shade;
    document.documentElement.dataset.themeMode = shade;
    store(LS.theme, shade);
    store(LS.skinFor + shade, id);
    setSkin(id);
    var b = $('t-theme');
    b.textContent = shade === 'dark' ? '\u263E' : '\u2600';
    b.setAttribute('aria-label', 'Appearance: ' + shade);
    b.title = 'Appearance: ' + shade + ' (t)';
    if (!$('skins-veil').hidden) paintSkins();
  }

  function paintSkins() {
    var shade = document.documentElement.dataset.theme;
    var current = document.documentElement.dataset.skin;
    var mode = document.documentElement.dataset.themeMode;
    var auto = $('skins-auto');
    auto.setAttribute('aria-pressed', mode === 'auto' ? 'true' : 'false');
    $('skins-grid').innerHTML = ['light', 'dark'].map(function (s2) {
      var head = '<p class="skins-sec"' + (s2 === shade ? ' data-on="1"' : '') + '>' +
        (s2 === 'light' ? 'Light' : 'Dark') + '<span>' + skinsFor(s2).length + '</span></p>';
      return head + skinsFor(s2).map(function (k) {
        var on = k.id === current && s2 === shade;
        return '<button type="button" class="skin-card" data-id="' + k.id + '" data-shade="' + s2 + '" aria-pressed="' + on + '">' +
          '<span class="skin-prev" data-skin="' + k.id + '" data-theme="' + s2 + '" aria-hidden="true">' +
            '<span class="sp-top"><i></i><i></i><i class="on"></i></span>' +
            '<span class="sp-rail"><i></i><i></i><i class="on"></i><i></i><i></i></span>' +
            '<span class="sp-page"><span class="sp-kick">LLD · Design</span><span class="sp-h">LRU Cache</span>' +
              '<span class="sp-p">A map finds the node, and a doubly linked list keeps the recency order.</span>' +
              '<span class="sp-code"><span class="k">func</span> (c *Cache) <span class="f">Get</span>(k <span class="s">string</span>) <span class="c">// O(1)</span></span>' +
              '<span class="sp-chips"><span class="on">◉</span><span>⌗</span></span></span>' +
          '</span>' +
          '<span class="skin-name">' + k.name + '</span><span class="skin-blurb">' + k.blurb + '</span></button>';
      }).join('');
    }).join('');
  }

  function openSkins() {
    closePalette();
    closeKeys();
    paintSkins();
    $('skins-veil').hidden = false;
    var on = $('skins-grid').querySelector('[aria-pressed="true"]');
    if (on) on.focus();
  }
  function closeSkins() { $('skins-veil').hidden = true; }

  /* Recall mode blurs code and the answer columns of tables, so the reader can
     try to produce them before looking. A click reveals one block or row. */
  function setRecall(on) {
    document.body.classList.toggle('recall', on);
    $('t-recall').setAttribute('aria-pressed', on ? 'true' : 'false');
    store(LS.recall, on ? '1' : '0');
    if (!on) el.doc.querySelectorAll('.revealed').forEach(function (n) { n.classList.remove('revealed'); });
  }

  /* ───────────────────────── library rail ───────────────────────── */

  function buildRail() {
    var openSet = {};
    recall(LS.open, '').split(',').forEach(function (t) { if (t) openSet[t] = true; });
    var closedSet = {};
    recall(LS.closed, '').split(',').forEach(function (g) { if (g) closedSet[g] = true; });

    el.topics.textContent = '';

    state.index.topics.forEach(function (topic) {
      var wrap = document.createElement('div');
      wrap.className = 'topic';
      wrap.dataset.topic = topic.id;
      if (openSet[topic.id]) wrap.classList.add('open');

      var btn = document.createElement('button');
      btn.className = 'topic-btn';
      btn.innerHTML = '<span class="caret">▶</span><span class="dot"></span>' +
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
          list = document.createElement('div');
          list.className = 'note-list';
          if (currentGroup) {
            var group = document.createElement('div');
            group.className = 'group';
            group.dataset.group = topic.id + '/' + currentGroup;
            if (!closedSet[group.dataset.group]) group.classList.add('open');
            var label = document.createElement('button');
            label.className = 'group-label';
            label.innerHTML = '<span class="caret">▶</span>' + escapeHtml(currentGroup);
            label.addEventListener('click', toggleGroup);
            group.appendChild(label);
            group.appendChild(list);
            body.appendChild(group);
          } else {
            body.appendChild(list);
          }
        }
        var item = document.createElement('button');
        item.className = 'note-item';
        item.dataset.id = note.id;
        item.textContent = note.railTitle || note.title;
        item.addEventListener('click', function () {
          if (state.current && state.current.id === note.id && toggleRailSections()) return;
          go(note.id);
        });
        list.appendChild(item);

        var lab = note.lab && state.labById[note.lab];
        if (lab) {
          var code = document.createElement('button');
          code.className = 'note-item code-item';
          code.dataset.id = lab.id;
          code.textContent = lab.title;
          code.addEventListener('click', function () { go(lab.id); });
          list.appendChild(code);
        }
      });

      wrap.appendChild(btn);
      wrap.appendChild(body);
      el.topics.appendChild(wrap);
    });

    paintReadMarks();
  }

  function toggleGroup(e) {
    e.currentTarget.parentNode.classList.toggle('open');
    saveClosedGroups();
  }

  function saveClosedGroups() {
    var closed = [];
    el.topics.querySelectorAll('.group:not(.open)').forEach(function (n) { closed.push(n.dataset.group); });
    store(LS.closed, closed.join(','));
  }

  /* ───────────────────────── read marks ───────────────────────── */

  function readMap() {
    try { return JSON.parse(recall(LS.read, '{}')) || {}; } catch (e) { return {}; }
  }

  function readTally(topicId, read) {
    var notes = state.notes.filter(function (n) { return n.topic === topicId; });
    var done = notes.filter(function (n) { return read[n.id]; }).length;
    return done + '/' + notes.length;
  }

  function paintReadMarks() {
    var read = readMap();
    el.topics.querySelectorAll('.note-item').forEach(function (item) {
      item.classList.toggle('read', !!read[item.dataset.id]);
    });
    el.topics.querySelectorAll('.topic').forEach(function (wrap) {
      var tally = readTally(wrap.dataset.topic, read);
      wrap.querySelector('.topic-btn .n').textContent =
        tally.charAt(0) === '0' ? tally.split('/')[1] : tally;
    });
  }

  function setRead(id, on) {
    var read = readMap();
    if (!!read[id] === on) return false;
    if (on) read[id] = Date.now(); else delete read[id];
    store(LS.read, JSON.stringify(read));
    paintReadMarks();
    return true;
  }

  function readToast(note, on) {
    toast((on ? 'Marked complete · ' : 'Marked not complete · ') +
      readTally(note.topic, readMap()) + ' in ' + note.topicLabel);
  }

  /* A note is complete only when the reader says so, with the button at the
     top or the bottom of the note (or the m key). Both buttons stay in step. */
  function paintMarkButtons() {
    var note = state.current;
    if (!note) return;
    var done = !!readMap()[note.id];
    el.doc.querySelectorAll('[data-mark]').forEach(function (b) {
      b.classList.toggle('done', done);
      b.setAttribute('aria-pressed', done ? 'true' : 'false');
      b.textContent = done ? '✓ Completed' : (b.dataset.mark === 'top' ? '○ Mark complete' : '✓ Mark complete');
      b.title = done ? 'Click to mark this note not complete (m)' : 'Mark this note complete (m)';
    });
    var ring = el.doc.querySelector('.doc-head .chip.ring');
    if (ring) ring.hidden = done;
  }

  function finishBar() {
    var wrap = document.createElement('div');
    wrap.className = 'finish';
    wrap.innerHTML = '<button class="mark-btn" data-mark="bottom"></button>';
    return wrap;
  }

  function markRailActive(id) {
    el.topics.querySelectorAll('.rail-sections').forEach(function (n) { n.remove(); });
    el.topics.querySelectorAll('.note-item.on').forEach(function (n) { n.classList.remove('on'); });
    var item = el.topics.querySelector('.note-item[data-id="' + CSS.escape(id) + '"]');
    if (!item) return;
    item.classList.add('on');
    var topic = item.closest('.topic');
    if (topic && !topic.classList.contains('open')) topic.classList.add('open');
    var group = item.closest('.group');
    if (group && !group.classList.contains('open')) {
      group.classList.add('open');
      saveClosedGroups();
    }
    var top = item.offsetTop;
    if (top < el.rail.scrollTop || top > el.rail.scrollTop + el.rail.clientHeight - 60) {
      el.rail.scrollTop = top - el.rail.clientHeight / 2;
    }
  }

  /* ───────────────────────── rendering ───────────────────────── */

  var COPY_ICON = '<svg viewBox="0 0 16 16" aria-hidden="true"><rect x="5" y="5" width="8" height="8" rx="1"/><path d="M3 10H2V3a1 1 0 0 1 1-1h7v1"/></svg>';
  var CHECK_ICON = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="m3 8 3 3 7-7"/></svg>';
  var TEXT_VIEW_ICON = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M3 4h10M3 8h10M3 12h7"/></svg>';
  var VISUAL_VIEW_ICON = '<svg viewBox="0 0 16 16" aria-hidden="true"><rect x="2.5" y="2.5" width="4" height="4" rx=".5"/><rect x="9.5" y="2.5" width="4" height="4" rx=".5"/><rect x="2.5" y="9.5" width="4" height="4" rx=".5"/><rect x="9.5" y="9.5" width="4" height="4" rx=".5"/></svg>';
  var EXPAND_ALL_ICON = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="m4 4 4 4 4-4M4 9l4 4 4-4"/></svg>';
  var COLLAPSE_ALL_ICON = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="m4 7 4-4 4 4m-8 5 4-4 4 4"/></svg>';
  var FLIP_ICON = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M3 5h8m0 0-2.5-2.5M11 5 8.5 7.5M13 11H5m0 0 2.5-2.5M5 11l2.5 2.5"/></svg>';
  var SORT_ICON = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M3 4h10M3 8h7M3 12h4"/></svg>';

  function renderMarkdown(text, note) {
    marked.setOptions({ gfm: true, breaks: false, headerIds: false, mangle: false });
    var host = document.createElement('div');
    host.innerHTML = marked.parse(text);

    // Drop the leading h1 — the article head already shows the title.
    var firstH1 = host.querySelector('h1');
    if (firstH1 && !firstH1.previousElementSibling) firstH1.remove();

    var seen = {};
    host.querySelectorAll('h1, h2, h3, h4').forEach(function (h) {
      var base = slugify(h.textContent);
      seen[base] = (seen[base] || 0) + 1;
      h.id = seen[base] > 1 ? base + '-' + seen[base] : base;
    });

    host.querySelectorAll('pre > code').forEach(function (code) {
      var pre = code.parentNode;
      var lang = (code.className.match(/language-([\w+-]+)/) || [])[1] || '';

      if (lang === 'mermaid') {
        var fig = document.createElement('figure');
        fig.className = 'mermaid-figure';
        fig.dataset.mermaid = code.textContent;
        fig.innerHTML = '<div class="slab"><pre><code>' +
          escapeHtml(code.textContent) + '</code></pre></div>';
        pre.replaceWith(fig);
        return;
      }

      var slab = document.createElement('div');
      slab.className = lang === 'text' ? 'slab slab-text' : 'slab';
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
      copy.innerHTML = COPY_ICON;
      copy.setAttribute('aria-label', 'Copy code');
      copy.title = 'Copy code';
      copy.addEventListener('click', function () {
        navigator.clipboard.writeText(code.textContent).then(function () {
          copy.innerHTML = CHECK_ICON;
          copy.setAttribute('aria-label', 'Code copied');
          copy.title = 'Code copied';
          copy.classList.add('done');
          clearTimeout(copy._t);
          copy._t = setTimeout(function () { copy.innerHTML = COPY_ICON; copy.setAttribute('aria-label', 'Copy code'); copy.title = 'Copy code'; copy.classList.remove('done'); }, 1500);
        }, function () {
          copy.textContent = '!';
          copy.setAttribute('aria-label', 'Copy failed');
          copy.title = 'Copy failed';
          clearTimeout(copy._t);
          copy._t = setTimeout(function () { copy.innerHTML = COPY_ICON; copy.setAttribute('aria-label', 'Copy code'); copy.title = 'Copy code'; }, 1500);
        });
      });
      slab.appendChild(copy);

      var lines = code.textContent.replace(/\n$/, '').split('\n').length;
      pre.tabIndex = 0;
      pre.setAttribute('aria-label', (lang || 'Plain text') + ' code example');
      var tools = document.createElement('div');
      tools.className = 'slab-tools';
      var label = document.createElement('span');
      label.className = 'slab-label';
      label.textContent = lang || 'Plain text';
      var oldLang = slab.querySelector('.lang');
      if (oldLang) oldLang.remove();
      var wrapCode = document.createElement('button');
      wrapCode.type = 'button';
      wrapCode.className = 'slab-wrap';
      wrapCode.textContent = 'Wrap lines';
      wrapCode.setAttribute('aria-pressed', 'false');
      wrapCode.addEventListener('click', function () {
        var on = slab.classList.toggle('is-wrapped');
        wrapCode.textContent = on ? 'Unwrap lines' : 'Wrap lines';
        wrapCode.setAttribute('aria-pressed', String(on));
      });
      tools.append(label, wrapCode, copy);
      slab.prepend(tools);
      if (lang && lang !== 'text') {
        var gutter = document.createElement('span');
        gutter.className = 'code-gutter';
        gutter.setAttribute('aria-hidden', 'true');
        gutter.textContent = Array.from({ length: lines }, function (_, i) { return i + 1; }).join('\n');
        pre.prepend(gutter);
      }
      if (lines > 30) {
        slab.classList.add('long');
        var more = document.createElement('button');
        more.className = 'slab-more';
        more.textContent = '⌄  ' + lines + ' lines';
        more.setAttribute('aria-label', 'Show all ' + lines + ' lines of code');
        more.title = 'Show all ' + lines + ' lines';
        slab.appendChild(more);
      }
    });

    // After the pass above, so each tab panel holds a fully rendered .slab.
    buildTabWidgets(host);

    // Read before tables get wrapped; class diagrams use it once Mermaid has drawn them.
    state.patterns = readPatterns(host);

    host.querySelectorAll('table').forEach(function (table) {
      var wrap = document.createElement('div');
      wrap.className = 'table-scroll';
      table.replaceWith(wrap);
      wrap.appendChild(table);
    });

    host.querySelectorAll('img').forEach(function (img) {
      var src = img.getAttribute('src') || '';
      if (!/^([a-z]+:|\/|data:)/i.test(src)) img.src = '../' + joinPath(note.dir, src) + '?v=' + ASSET_VERSION;
      img.loading = 'lazy';
      var p = img.parentNode;
      if (p && p.tagName === 'P' && p.childNodes.length === 1) {
        var fig = document.createElement('figure');
        fig.className = 'figure';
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

      // A lab folder or a file in it: open the code view.
      var repoPath = joinPath(note.dir, clean);
      var lab = labForPath(repoPath);
      if (lab) {
        var inLab = repoPath.slice(lab.dir.length).replace(/^\/+/, '');
        a.setAttribute('href', '#/' + lab.id + (inLab ? '::' + inLab : ''));
        return;
      }

      // Anything else in the repo — a folder, a PDF, an asset.
      a.setAttribute('href', '../' + repoPath + (frag ? '#' + frag : ''));
      a.target = '_blank';
      a.rel = 'noopener noreferrer';
    });

    // Number the sections, unless the note already numbers its own headings.
    var h2s = host.querySelectorAll('h2');
    var numbered = Array.prototype.some.call(h2s, function (h) {
      return /^\s*(\d+|[ivx]+)[.):]\s/i.test(h.textContent) ||
        /^\s*(beat|phase|step|part|chapter|layer)\s+\d/i.test(h.textContent);
    });
    if (!numbered) h2s.forEach(function (h, i) { h.dataset.n = (i < 9 ? '0' : '') + (i + 1); });

    /* A note that numbers its own headings keeps that number in the text. Wrap
       it so a skin can mark it the way it marks the generated ones. The span
       holds exactly the characters it replaced, so textContent, and with it
       every slug, outline label and fold key, is unchanged. */
    if (numbered) h2s.forEach(function (h) {
      var first = null;
      for (var k = 0; k < h.childNodes.length; k++) {
        var node = h.childNodes[k];
        if (node.nodeType === 3 && node.nodeValue.trim()) { first = node; break; }
        if (node.nodeType === 1 && !node.classList.contains('h-anchor') &&
            !node.classList.contains('fold-btn')) break;
      }
      if (!first) return;
      var hit = first.nodeValue.match(/^\s*\d+[.):]/);
      if (!hit) return;
      var tag = document.createElement('span');
      tag.className = 'h2-n';
      tag.textContent = hit[0];
      first.nodeValue = first.nodeValue.slice(hit[0].length);
      h.insertBefore(tag, first);
    });

    // Section links go in after the rewrite above, which would mangle their hrefs.
    host.querySelectorAll('h1[id], h2[id], h3[id]').forEach(function (h) {
      var mark = document.createElement('a');
      mark.className = 'h-anchor';
      mark.href = '#/' + note.id + '::' + h.id;
      mark.setAttribute('aria-label', 'Copy link to this section');
      mark.textContent = '#';
      h.insertBefore(mark, h.firstChild);
    });

    makeCallouts(host);
    if (note && note.topic === 'system-design') studyLayout(host, note);
    renderContract(host, note);
    notebookTables(host);
    return host;
  }

  // Native table semantics and keyboard scrolling apply to every note.
  function notebookTables(host) {
    host.querySelectorAll('.table-scroll').forEach(function (wrap) {
      var table = wrap.querySelector('table');
      if (!table) return;
      var headers = table.querySelectorAll('thead th');
      var columns = headers.length || (table.rows[0] ? table.rows[0].cells.length : 0);
      headers.forEach(function (th) { th.setAttribute('scope', 'col'); });
      wrap.tabIndex = 0;
      wrap.setAttribute('role', 'region');
      wrap.setAttribute('aria-label', 'Scrollable study table');
      if (columns >= 5) {
        wrap.classList.add('table-wide');
        wrap.style.setProperty('--table-min', Math.min(1400, columns * 145) + 'px');
      }
      for (var col = 0; col < columns; col++) {
        var cells = Array.from(table.querySelectorAll('tbody tr')).map(function (row) { return row.cells[col]; }).filter(Boolean);
        if (cells.length && cells.every(function (cell) {
          return /^[-+~≈]?[\d,.]+(?:\s?(?:%|ms|s|KB|MB|GB|TB|B))?$/.test(cell.textContent.trim());
        })) {
          cells.forEach(function (cell) { cell.classList.add('number-cell'); });
          if (headers[col]) headers[col].classList.add('number-cell');
        }
      }
      var hint = document.createElement('p');
      hint.className = 'table-hint';
      hint.textContent = 'Scroll sideways to see all columns';
      hint.hidden = true;
      wrap.appendChild(hint);
    });
  }

  function notebookNotes(note) {
    var section = document.createElement('section');
    section.className = 'notebook-notes';
    var label = document.createElement('label');
    label.htmlFor = 'notebook-note';
    label.textContent = 'My notes';
    var input = document.createElement('textarea');
    input.id = 'notebook-note';
    input.rows = 5;
    input.placeholder = 'Explain a mechanism in your own words, or record a question to revisit…';
    var status = document.createElement('p');
    status.className = 'notebook-save';
    status.setAttribute('aria-live', 'polite');
    var key = 'prep.notebook.' + note.id;
    input.value = recall(key, '');
    status.textContent = input.value ? 'Saved in this browser' : 'Notes are saved in this browser';
    input.addEventListener('input', function () {
      try {
        localStorage.setItem(key, input.value);
        status.textContent = 'Saved in this browser';
      } catch (e) {
        status.textContent = 'Could not save here. Copy these notes before leaving.';
      }
    });
    section.append(label, input, status);
    return section;
  }

  function sizeNotebookTables() {
    el.doc.querySelectorAll('.table-scroll').forEach(function (wrap) {
      var table = wrap.querySelector('table'), hint = wrap.querySelector('.table-hint');
      if (table && hint) hint.hidden = table.scrollWidth <= wrap.clientWidth + 1;
    });
  }

  /* System-design notes follow markdown/system-design/AGENTS.md, so their
     plain Markdown carries enough shape for a study layout:
     - "[!CAUTION] Breaks when:" closes a design section; it gets its own box.
     - Alerts remain fully visible in the prose column so rules and warnings
       can be read alongside the worked example.
     - The <details> under "### Check yourself" become question cards with
       got-it / missed-it marks kept in this browser.
     - The first column of a "Step" table becomes a numbered marker. */
  var WIDE = { FIGURE: 1, H2: 1, H3: 1 };

  function isWide(node) {
    return WIDE[node.tagName] || node.classList.contains('table-scroll') || node.classList.contains('mermaid-figure');
  }

  function studyLayout(host, note) {
    renderStudyTables(host);
    host.querySelectorAll(':scope > .callout').forEach(function (q) {
      var kind = q.dataset.alert;
      if (kind === 'caution') {
        var p = q.querySelector('.callout-label + p');
        var lead = p && p.firstChild;
        if (lead && lead.nodeType === 3 && /^\s*Breaks when:\s*/.test(lead.nodeValue)) {
          lead.nodeValue = lead.nodeValue.replace(/^\s*Breaks when:\s*/, '');
          lead.nodeValue = lead.nodeValue.charAt(0).toUpperCase() + lead.nodeValue.slice(1);
          q.querySelector('.callout-label').textContent = 'Breaks when';
          q.classList.add('callout-next');
        }
        return;
      }
      // Keep explanatory notes and warnings fully visible in the reading flow.
    });

    host.querySelectorAll(':scope > .table-scroll table').forEach(function (table) {
      var th = table.querySelector('thead th');
      if (!th || th.textContent.trim() !== 'Step') return;
      table.classList.add('step-table');
      table.querySelectorAll('tbody tr > td:first-child').forEach(function (td) {
        if (/^\d+$/.test(td.textContent.trim())) td.innerHTML = '<span class="num">' + td.textContent.trim() + '</span>';
      });
    });

    var missed = [];
    host.querySelectorAll(':scope > h3').forEach(function (h) {
      if (headingText(h).trim() !== 'Check yourself') return;
      var grid = document.createElement('div');
      grid.className = 'qgrid';
      var sec = h.previousElementSibling;
      while (sec && sec.tagName !== 'H2') sec = sec.previousElementSibling;
      var secNo = sec ? (headingText(sec).trim().match(/^(\d+)\./) || [])[1] : '';
      var node = h.nextElementSibling;
      var n = 0;
      while (node && node.tagName === 'DETAILS') {
        var next = node.nextElementSibling;
        var card = questionCard(node, note.id + '#' + h.id + ':' + (++n), missed);
        card.dataset.label = (secNo ? 'section ' + secNo + ', ' : '') + 'question ' + n;
        grid.appendChild(card);
        node = next;
      }
      if (n) h.after(grid);
    });

    if (missed.length) {
      var review = document.createElement('p');
      review.className = 'q-review';
      review.append('Missed last time: ');
      missed.forEach(function (card, i) {
        var b = document.createElement('button');
        b.type = 'button';
        b.textContent = card.dataset.label;
        b.addEventListener('click', function () {
          card.scrollIntoView({ behavior: 'smooth', block: 'center' });
          card.classList.add('flash');
          setTimeout(function () { card.classList.remove('flash'); }, 1600);
        });
        if (i) review.append(', ');
        review.append(b);
      });
      host.insertBefore(review, host.firstChild);
    }
  }

  function renderStudyTables(host) {
    host.querySelectorAll('.slab-text').forEach(function (slab) {
      var code = slab.querySelector('code');
      if (!code) return;
      var lines = code.textContent.trimEnd().split('\n');
      var parts = [], plain = [], found = false;
      function flush() {
        if (!plain.length) return;
        var text = plain.join('\n').trim();
        if (text) {
          var pre = document.createElement('pre');
          pre.textContent = text;
          parts.push(pre);
        }
        plain = [];
      }
      function row(line) {
        var match = line.match(/^\s*\|(.+)\|\s*(.*?)\s*$/);
        if (!match) return null;
        return { cells: match[1].split('|').map(function (v) { return v.trim(); }), note: match[2] };
      }
      for (var i = 0; i < lines.length; i++) {
        var header = row(lines[i]), divider = row(lines[i + 1] || '');
        if (!header || !divider || header.cells.length !== divider.cells.length ||
            divider.note || !divider.cells.every(function (v) { return /^:?-{3,}:?$/.test(v); })) {
          plain.push(lines[i]); continue;
        }
        var end = i + 2, rows = [];
        while (end < lines.length && /^\s*\|/.test(lines[end])) { rows.push(row(lines[end])); end++; }
        if (!rows.length || rows.some(function (r) { return !r || r.cells.length !== header.cells.length; })) {
          plain.push(lines[i]); continue;
        }
        flush();
        var wrap = document.createElement('div');
        wrap.className = 'table-scroll';
        var table = document.createElement('table');
        var notes = rows.some(function (r) { return !!r.note; });
        var thead = table.createTHead(), tr = thead.insertRow();
        header.cells.concat(notes ? ['Observation'] : []).forEach(function (v) {
          var th = document.createElement('th'); th.scope = 'col'; th.textContent = v; tr.appendChild(th);
        });
        var tbody = table.createTBody();
        rows.forEach(function (r) {
          var tr = tbody.insertRow();
          r.cells.concat(notes ? [r.note] : []).forEach(function (v) { tr.insertCell().textContent = v; });
        });
        wrap.appendChild(table); parts.push(wrap); found = true; i = end - 1;
      }
      if (!found) return;
      flush();
      var example = document.createElement('div');
      example.className = 'study-example';
      parts.forEach(function (part) { example.appendChild(part); });
      // Preserve copying the exact original source, including annotations.
      var copy = slab.querySelector('.copy');
      if (copy) example.appendChild(copy);
      slab.replaceWith(example);
    });
  }

  /* A side note shows one line in the text column: its label and the start
     of its text. A click opens the rest in place. */
  function compactSide(q) {
    var body = document.createElement('div');
    body.className = 'side-body';
    Array.prototype.slice.call(q.children).forEach(function (n) {
      if (!n.classList.contains('callout-label')) body.appendChild(n);
    });
    var more = document.createElement('span');
    more.className = 'side-more';
    more.textContent = 'more';
    q.appendChild(body);
    q.appendChild(more);
    q.tabIndex = 0;
    q.setAttribute('role', 'button');
    q.setAttribute('aria-expanded', 'false');
    function toggle(event) {
      if (event.target.closest('a')) return;
      if (el.doc.classList.contains('study-wide') && !q.classList.contains('side-solo')) return;
      if (!q.classList.contains('clipped') && !q.classList.contains('open')) return;
      var open = q.classList.toggle('open');
      q.setAttribute('aria-expanded', String(open));
      more.textContent = open ? 'less' : 'more';
    }
    q.addEventListener('click', toggle);
    q.addEventListener('keydown', function (event) {
      if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); toggle(event); }
    });
  }

  /* Wide enough for prose, gutter and side column (the widths in app.css):
     move each side note in front of its paragraph so it floats beside it.
     Otherwise put it back under the paragraph and mark the notes whose
     one-line form cuts the text off; only those open on a click. */
  function placeSides() {
    if (el.doc.dataset.topic !== 'system-design') return;
    if (!placeSides.watch && window.ResizeObserver) {
      placeSides.watch = new ResizeObserver(function () { placeSides(); });
      placeSides.watch.observe(el.doc);
    }
    var fs = parseFloat(getComputedStyle(el.doc).fontSize);
    var wide = el.doc.clientWidth >= fs * (38 + 2 + 16) + 56;
    el.doc.classList.toggle('study-wide', wide);
    el.doc.querySelectorAll(':scope > .callout.side').forEach(function (q) {
      var a = q._anchor;
      if (a && a.isConnected) {
        if (wide) { if (a.previousElementSibling !== q) a.before(q); }
        else if (a.nextElementSibling !== q) a.after(q);
      }
      var floated = wide && !q.classList.contains('side-solo');
      if (floated) { q.classList.remove('clipped'); return; }
      if (q.classList.contains('open')) return;
      var body = q.querySelector('.side-body');
      q.classList.toggle('clipped', body.scrollWidth > body.clientWidth + 1);
    });
  }

  function figures() {
    return el.doc.querySelectorAll(':scope > .figure, :scope > .mermaid-figure');
  }

  function wireFigures() {
    figures().forEach(function (fig, i) {
      fig.dataset.fig = i;
      if (fig.querySelector(':scope > .fig-enlarge')) return;
      if (fig.classList.contains('figure')) {
        var enlarge = document.createElement('button');
        enlarge.type = 'button';
        enlarge.className = 'fig-enlarge';
        enlarge.textContent = 'Enlarge diagram';
        enlarge.addEventListener('click', function (e) {
          e.stopPropagation();
          var image = fig.querySelector('img');
          if (image) openLightbox(image);
        });
        fig.appendChild(enlarge);
      }
    });
  }

  function questionCard(details, key, missed) {
    var summary = details.querySelector('summary');
    var card = document.createElement('div');
    card.className = 'q';
    var text = document.createElement('p');
    text.className = 'q-text';
    text.innerHTML = summary.innerHTML;
    summary.remove();

    var ans = document.createElement('div');
    ans.className = 'q-ans';
    while (details.firstChild) ans.appendChild(details.firstChild);
    details.innerHTML = '<summary>Show answer</summary>';
    details.appendChild(ans);

    var mark = document.createElement('div');
    mark.className = 'q-mark';
    mark.innerHTML = 'Did you get it? <button type="button" data-v="got">Got it</button><button type="button" data-v="missed">Missed it</button>';
    details.appendChild(mark);

    var state = '';
    try { state = localStorage.getItem('study:' + key) || ''; } catch (e) {}
    if (state) card.dataset.state = state;
    if (state === 'missed') missed.push(card);
    mark.querySelectorAll('button').forEach(function (b) {
      b.addEventListener('click', function () {
        card.dataset.state = b.dataset.v;
        try { localStorage.setItem('study:' + key, b.dataset.v); } catch (e) {}
      });
    });

    card.appendChild(text);
    card.appendChild(details);
    return card;
  }

  /* Blockquotes that open with a bold label ("**Model answer:**", "**Interview
     gotcha.**") or a GitHub alert ("[!TIP]") become labelled callouts. The
     label picks the tone; anything unrecognised is a plain note. */
  var CALLOUT_KINDS = [
    [/^(problem|example)/, 'problem'],
    [/^model answer/, 'answer'],
    [/(gotcha|mistake|pitfall|warning|caution)/, 'caution'],
    [/(^|\s)staff|^production voice|^important|^rule/, 'staff'],
    [/(^|\s)tips?$|^interview/, 'tip']
  ];

  function calloutKind(label) {
    var l = label.toLowerCase();
    for (var i = 0; i < CALLOUT_KINDS.length; i++) {
      if (CALLOUT_KINDS[i][0].test(l)) return CALLOUT_KINDS[i][1];
    }
    return 'note';
  }

  function makeCallouts(host) {
    host.querySelectorAll('blockquote').forEach(function (q) {
      var p = q.firstElementChild;
      if (!p || p.tagName !== 'P') return;

      var label = null;
      var lead = p.firstChild;
      var alert = lead && lead.nodeType === 3 && lead.nodeValue.match(/^\s*\[!(\w+)\]/);
      if (alert) {
        q.dataset.alert = alert[1].toLowerCase();
        label = alert[1].charAt(0) + alert[1].slice(1).toLowerCase();
        lead.nodeValue = lead.nodeValue.slice(alert[0].length);
      } else {
        if (lead && lead.nodeType === 3 && !lead.nodeValue.trim()) lead = lead.nextSibling;
        if (!lead || lead.tagName !== 'STRONG' || lead.textContent.length > 48) return;
        label = lead.textContent.replace(/[\s.:]+$/, '');
        lead.remove();
      }

      var rest = p.firstChild;
      if (rest && rest.nodeType === 3) rest.nodeValue = rest.nodeValue.replace(/^[\s.:]+/, '');
      if (!p.textContent.trim() && !p.querySelector('img')) p.remove();

      var tag = document.createElement('p');
      tag.className = 'callout-label';
      tag.textContent = label;
      q.insertBefore(tag, q.firstChild);
      q.className = 'callout callout-' + calloutKind(label);
    });
  }

  function articleHead(note) {
    var head = document.createElement('header');
    head.className = 'doc-head';
    var trail = note.topicLabel + (note.groupLabel ? ' · ' + note.groupLabel : '');
    var chips = note.topic === 'system-design' ? ['Updated ' + note.modified] : [note.minutes + ' min read', note.sections + ' sections'];
    if (note.topic !== 'system-design' && note.images) chips.push(note.images + ' diagram' + (note.images > 1 ? 's' : ''));
    if (note.topic !== 'system-design') chips.push('Updated ' + note.modified);
    head.innerHTML =
      '<p class="kicker">' + escapeHtml(trail) + '</p>' +
      '<h1>' + escapeHtml(note.title) + '</h1>' +
      '<div class="meta">' +
        chips.map(function (c) { return '<span class="chip">' + escapeHtml(c) + '</span>'; }).join('') +
        (note.topic === 'system-design' ? '' : progressChip(note)) +
        '<button class="chip mark-chip" data-mark="top"></button>' +
        (note.lab ? '<a class="chip link" href="#/' + note.lab + '">View the code →</a>' : '') +
      '</div>';
    return head;
  }

  // How far you got last time, while the note is not complete.
  function progressChip(note) {
    if (readMap()[note.id]) return '';
    var pct = parseInt(recall(LS.progress + note.id, '0'), 10);
    if (!(pct >= 3)) return '';
    return '<span class="chip ring" style="--pct:' + pct + '"><i></i>' + pct + '% read</span>';
  }

  function pager(note) {
    var i = state.order.indexOf(note.id);
    var prev = i > 0 ? state.byId[state.order[i - 1]] : null;
    var next = i > -1 && i < state.order.length - 1 ? state.byId[state.order[i + 1]] : null;

    var wrap = document.createElement('nav');
    wrap.className = 'pager';
    wrap.dataset.id = note.id;

    [['Previous', prev, ''], ['Up next', next, 'next']].forEach(function (spec) {
      var b = document.createElement('button');
      b.className = spec[2];
      if (spec[1]) {
        b.innerHTML = '<span>' + spec[0] + '</span><b>' + escapeHtml(spec[1].title) +
          (spec[2] ? ' <i aria-hidden="true">→</i>' : '') + '</b>' +
          (spec[2] ? '<em>' + spec[1].minutes + ' min read · ' + escapeHtml(spec[1].topicLabel || '') + '</em>' : '');
        b.addEventListener('click', function () {
          go(spec[1].id);
        });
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
      s.src = 'vendor/mermaid.min.js?v=11.16.0';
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
        fontFamily: 'ui-monospace, SFMono-Regular, Menlo, monospace',
        class: { hideEmptyMembersBox: true },
        // Wrap long messages and pack the lifelines closer, so a sequence fits the column.
        sequence: { wrap: true, width: 120, actorMargin: 24, boxMargin: 6, noteMargin: 6, messageMargin: 28, mirrorActors: false }
      });
      var stamp = Date.now();
      figures.forEach(function (fig, n) {
        var source = fig.dataset.mermaid;
        var id = 'mmd-' + stamp + '-' + n;
        var job = /^\s*classDiagram/.test(source) ? drawClassDiagram(fig, source, id)
          : mermaid.render(id, source).then(function (out) { fig.innerHTML = out.svg; });
        job.then(function () { delete fig.dataset.mermaid; }).catch(function () {
          // Leave the source block visible. A broken diagram is still readable text.
          // Mermaid can leave its error drawing in the body.
          document.querySelectorAll('[id^="d' + id + '"]').forEach(function (x) { x.remove(); });
        });
      });
    }).catch(function () { toast('Could not load the diagram renderer'); });
  }

  function svgSize(svg) {
    var m = svg.match(/viewBox="[-\d.e]+ [-\d.e]+ ([\d.e]+) ([\d.e]+)"/);
    return m ? { w: +m[1], h: +m[2] } : { w: 1, h: 1 };
  }

  // The class diagram without members: class names, annotations and links.
  // The members make most diagrams too wide to read in the column.
  function classOverview(source, direction) {
    var out = [], body = null;
    source.split('\n').forEach(function (line) {
      var s = line.trim();
      if (body) {
        if (s === '}') {
          out.push(body.annots.length ? body.head + ' {\n' + body.annots.join('\n') + '\n}' : body.head);
          body = null;
        } else if (/^<<.*>>$/.test(s)) body.annots.push(line);
        return;
      }
      if (/^class\s.*\{$/.test(s)) { body = { head: line.replace(/\s*\{$/, ''), annots: [] }; return; }
      if (/^direction\s/.test(s)) return;
      // "Name : +member" adds a member. A link label has an arrow before its colon.
      if (/^[\w~,]+\s*:/.test(s)) return;
      out.push(line);
    });
    return out.join('\n').replace(/^(\s*classDiagram[^\n]*)/, '$1\n    direction ' + direction);
  }

  // Inline, the overview in the direction that fits the column better.
  // "Members" swaps in the full diagram; the picture viewer always shows it.
  // SVG text labels: an HTML label is wrapped at Mermaid's estimated width, and
  // when the real font is wider the box hides the end of the line.
  var SVG_LABELS = '%%{init: {"htmlLabels": false}}%%\n';

  function drawClassDiagram(fig, source, id) {
    var col = fig.clientWidth - 34;
    return Promise.all([
      mermaid.render(id + '-tb', SVG_LABELS + classOverview(source, 'TB')),
      mermaid.render(id + '-lr', SVG_LABELS + classOverview(source, 'LR')),
      mermaid.render(id + '-full', SVG_LABELS + source)
    ]).then(function (outs) {
      var fit = outs.slice(0, 2).map(function (out) {
        var size = svgSize(out.svg);
        return { svg: out.svg, scale: Math.min(1, col / size.w), h: size.h };
      });
      // The larger scale wins. When both fit, the shorter one wins.
      var best = fit[0].scale !== fit[1].scale
        ? (fit[0].scale > fit[1].scale ? fit[0] : fit[1])
        : (fit[0].h <= fit[1].h ? fit[0] : fit[1]);
      fig._views = { overview: best.svg, full: outs[2].svg, col: col };
      showClassView(fig, recall(LS.members, 'off') === 'on');
    });
  }

  function showClassView(fig, full) {
    var tools = fig.querySelector('.mmd-tools');
    fig.textContent = '';
    var scroll = document.createElement('div');
    scroll.className = 'mmd-scroll';
    scroll.innerHTML = full ? fig._views.full : fig._views.overview;
    fig.appendChild(scroll);
    fig.classList.toggle('mmd-full', full);
    if (full) {
      // Keep the members at least half size. Scroll sideways for the rest.
      var svg = scroll.querySelector('svg'), w = svgSize(fig._views.full).w;
      svg.style.maxWidth = 'none';
      svg.style.width = Math.min(w, Math.max(fig._views.col, w * 0.5)) + 'px';
      scroll.scrollLeft = (scroll.scrollWidth - scroll.clientWidth) / 2;
    }

    if (!tools) {
      tools = document.createElement('div');
      tools.className = 'mmd-tools';
      tools.innerHTML = '<button type="button" class="cd-chip mmd-members">⊞</button>';
      tools.firstChild.addEventListener('click', function () {
        var on = !fig.classList.contains('mmd-full');
        store(LS.members, on ? 'on' : 'off');
        showClassView(fig, on);
      });
    }
    fig.insertBefore(tools, fig.firstChild);
    var btn = tools.firstChild;
    btn.classList.toggle('on', full);
    btn.setAttribute('aria-pressed', String(full));
    btn.setAttribute('aria-label', full ? 'Hide class members' : 'Show class members');
    btn.textContent = full ? '⊟' : '⊞';
    btn.title = full ? 'Show class names and links only' : 'Show fields and methods';

    liveClassDiagram(fig, state.patterns || []);
    // One row: the Members button sits at the end of the pattern chips.
    var bar = fig.querySelector(':scope > .cd-bar');
    if (bar) { bar.hidden = false; bar.appendChild(tools); }
  }

  function fullDiagram(fig) {
    var box = document.createElement('div');
    box.innerHTML = fig._views.full;
    return box.querySelector('svg');
  }

  /* ───────────────────── class diagrams: links + patterns ───────────────────── */

  // Reads the note's "| Pattern | Where | Why it fits |" table(s). The classes
  // of a pattern are the backticked names in the Where column: `Policy[K,V]`
  // counts as Policy and `Group.Rebuild` as Group. Rows with the same pattern
  // name merge, so a note can list Strategy once per interface.
  function readPatterns(host) {
    var byName = {}, order = [];
    host.querySelectorAll('table').forEach(function (table) {
      var head = table.querySelectorAll('thead th');
      if (head.length < 2 || !/^pattern/i.test(head[0].textContent.trim()) ||
          !/^where/i.test(head[1].textContent.trim())) return;
      table.querySelectorAll('tbody tr').forEach(function (row) {
        var cells = row.children;
        var name = cells[0].textContent.trim();
        if (!name || !cells[1]) return;
        if (!byName[name]) { byName[name] = { name: name, classes: {}, why: [], rows: [] }; order.push(name); }
        var row = { classes: {}, why: cells[2] ? cells[2].textContent.trim() : '' };
        cells[1].querySelectorAll('code').forEach(function (code) {
          var cls = code.textContent.trim().replace(/[\[<~(].*$/, '').split('.')[0];
          if (cls) { byName[name].classes[cls] = true; row.classes[cls] = true; }
        });
        if (row.why) byName[name].why.push(row.why);
        byName[name].rows.push(row);
      });
    });
    return order.map(function (n) { return byName[n]; });
  }

  // Hover (or tap) a class to light up its links and the patterns it takes
  // part in. Hover a pattern to light up its classes. Works for any Mermaid
  // classDiagram; patterns appear only when the note has a pattern table.
  function liveClassDiagram(fig, patterns) {
    var svg = fig.querySelector(':scope > svg, :scope > .mmd-scroll > svg');
    if (!svg) return;
    var anchor = svg.parentNode === fig ? svg : svg.parentNode;

    // Mermaid 11 puts the render id in front of each element id.
    var prefix = svg.id + '-';
    function localId(x) { return x.id.indexOf(prefix) === 0 ? x.id.slice(prefix.length) : x.id; }

    var nodes = {};
    svg.querySelectorAll('g.node').forEach(function (g) {
      var m = localId(g).match(/^classId-(.+)-\d+$/);
      if (m) { nodes[m[1]] = g; g.dataset.cls = m[1]; g.setAttribute('tabindex', '0'); }
    });
    var names = Object.keys(nodes);
    if (!names.length) return;

    // Edge ids look like id_From_To_7. Names can hold "_", so try each split.
    var edges = [];
    svg.querySelectorAll('path.relation').forEach(function (path) {
      var m = localId(path).match(/^id_(.+)_\d+$/);
      if (!m) return;
      var parts = m[1].split('_');
      for (var i = 1; i < parts.length; i++) {
        var a = parts.slice(0, i).join('_'), b = parts.slice(i).join('_');
        if (nodes[a] && nodes[b]) { edges.push({ path: path, a: a, b: b }); return; }
      }
    });

    // A class that implements or extends a listed interface takes part in
    // the same pattern (MemoryStore with GroupStore), so add it. The hollow
    // triangle marker tells which end is the parent.
    var parentOf = {};
    edges.forEach(function (e) {
      var start = e.path.getAttribute('marker-start') || '', end = e.path.getAttribute('marker-end') || '';
      if (/extensionEnd/.test(end)) (parentOf[e.a] = parentOf[e.a] || []).push(e.b);
      if (/extensionStart/.test(start)) (parentOf[e.b] = parentOf[e.b] || []).push(e.a);
    });
    var used = patterns.map(function (p) {
      var classes = {};
      Object.keys(p.classes).forEach(function (c) { classes[c] = true; });
      names.forEach(function (n) {
        (parentOf[n] || []).forEach(function (parent) { if (p.classes[parent]) classes[n] = true; });
      });
      return { name: p.name, why: p.why, rows: p.rows || [], classes: classes };
    }).filter(function (p) {
      return names.some(function (n) { return p.classes[n]; });
    });

    var bar = document.createElement('div');
    bar.className = 'cd-bar';
    if (!used.length) bar.hidden = true;
    bar.innerHTML = (used.length ? '<span class="cd-label">Patterns</span>' + used.map(function (p, i) {
      return '<button type="button" class="cd-chip" data-p="' + i + '">' + escapeHtml(p.name) + '</button>';
    }).join('') : '');
    // Fixed height and always present: if it opened on hover, the diagram
    // would jump away from the pointer and the hover would flicker.
    var hint = '<p class="cd-none">Hover or tap a class to see its links' +
      (used.length ? ' and patterns, or hover a pattern to see its classes' : '') + '.</p>';
    var info = document.createElement('div');
    info.className = 'cd-info';
    info.innerHTML = hint;
    info.setAttribute('aria-live', 'polite');
    fig.insertBefore(info, anchor);
    fig.insertBefore(bar, info);
    fig.classList.add('cd-live');

    // Each edge label sits on its edge; find the owner by distance, once, on
    // first use (the diagram must be laid out to measure it).
    var labelOwner = null;
    function measureLabels() {
      labelOwner = [];
      var samples = edges.map(function (e) {
        var len = e.path.getTotalLength(), ctm = e.path.getScreenCTM(), pts = [];
        for (var d = 0; d <= len; d += Math.max(4, len / 40)) {
          var p = e.path.getPointAtLength(d);
          pts.push(ctm ? new DOMPoint(p.x, p.y).matrixTransform(ctm) : p);
        }
        return pts;
      });
      svg.querySelectorAll('g.edgeLabel, g.edgeTerminals').forEach(function (label) {
        var r = label.getBoundingClientRect();
        if (!r.width) return;
        var cx = r.left + r.width / 2, cy = r.top + r.height / 2, best = -1, bestD = Infinity;
        samples.forEach(function (pts, i) {
          pts.forEach(function (p) {
            var d = Math.hypot(p.x - cx, p.y - cy);
            if (d < bestD) { bestD = d; best = i; }
          });
        });
        if (best >= 0) labelOwner.push({ label: label, edge: edges[best] });
      });
    }

    function light(set, edgeTest) {
      if (!labelOwner) measureLabels();
      svg.classList.add('cd-focus');
      names.forEach(function (n) { nodes[n].classList.toggle('cd-hot', !!set[n]); });
      edges.forEach(function (e) { e.path.classList.toggle('cd-hot', !!edgeTest(e)); });
      labelOwner.forEach(function (o) { o.label.classList.toggle('cd-hot', !!edgeTest(o.edge)); });
    }

    function clear() {
      svg.classList.remove('cd-focus');
      svg.querySelectorAll('.cd-hot, .cd-self').forEach(function (x) { x.classList.remove('cd-hot', 'cd-self'); });
      bar.querySelectorAll('.cd-chip').forEach(function (c) { c.classList.remove('on'); });
      info.innerHTML = hint;
    }

    function showClass(name) {
      var set = {}; set[name] = true;
      var links = [];
      edges.forEach(function (e) {
        if (e.a === name && links.indexOf(e.b) < 0) links.push(e.b);
        if (e.b === name && links.indexOf(e.a) < 0) links.push(e.a);
      });
      links.forEach(function (l) { set[l] = true; });
      light(set, function (e) { return e.a === name || e.b === name; });
      nodes[name].classList.add('cd-self');

      var mine = used.filter(function (p) { return p.classes[name]; });
      bar.querySelectorAll('.cd-chip').forEach(function (c) {
        c.classList.toggle('on', mine.indexOf(used[+c.dataset.p]) >= 0);
      });
      var duty = state.responsibilities[name], role = state.roles[name];
      info.innerHTML = '<p><b>' + escapeHtml(name) + '</b> · ' +
        (links.length ? 'linked to ' + links.map(escapeHtml).join(', ') : 'no links') + '</p>' +
        (duty ? '<p class="cd-duty">' + rcCap(escapeHtml(duty)) + '.</p>' : '') +
        (role ? '<p class="cd-duty">Called by ' + escapeHtml(role.by) + '. Implemented by ' + escapeHtml(role.impl) + '.</p>' : '') +
        (mine.length ? mine.map(function (p) {
          // Only the rows that name this class or the interface it implements.
          var own = p.rows.filter(function (r) {
            return r.classes[name] || (parentOf[name] || []).some(function (par) { return r.classes[par]; });
          }).map(function (r) { return r.why; });
          return '<p><span class="cd-tag">' + escapeHtml(p.name) + '</span>' + escapeHtml((own.length ? own : p.why).join(' ')) + '</p>';
        }).join('') : (used.length ? '<p class="cd-none">Not part of a listed pattern.</p>' : ''));
    }

    function showPattern(i) {
      var p = used[i];
      light(p.classes, function (e) { return p.classes[e.a] && p.classes[e.b]; });
      bar.querySelectorAll('.cd-chip').forEach(function (c) { c.classList.toggle('on', +c.dataset.p === i); });
      var inDiagram = names.filter(function (n) { return p.classes[n]; });
      info.innerHTML = '<p><span class="cd-tag">' + escapeHtml(p.name) + '</span>' +
        inDiagram.map(escapeHtml).join(', ') + '</p><p>' + escapeHtml(p.why.join(' ')) + '</p>';
    }

    // A tap pins the view so touch screens work; hover and focus show it live.
    var pinned = null;
    function pin(key, show) {
      if (pinned === key) { pinned = null; clear(); return; }
      pinned = key; show();
    }
    names.forEach(function (n) {
      var g = nodes[n];
      g.addEventListener('mouseenter', function () { if (!pinned) showClass(n); });
      g.addEventListener('mouseleave', function () { if (!pinned) clear(); });
      g.addEventListener('focus', function () { showClass(n); });
      g.addEventListener('blur', function () { if (!pinned) clear(); });
      g.addEventListener('click', function () { pin('c:' + n, function () { showClass(n); }); });
    });
    // A type elsewhere in the note asks to be shown: pin it.
    // The Members button draws the diagram again, so drop the old listener.
    if (fig._cdShow) fig.removeEventListener('cd-show', fig._cdShow);
    fig._cdShow = function (event) {
      var n = event.detail;
      if (!nodes[n]) return;
      pinned = 'c:' + n;
      showClass(n);
    };
    fig.addEventListener('cd-show', fig._cdShow);
    bar.querySelectorAll('.cd-chip').forEach(function (c) {
      var i = +c.dataset.p;
      c.addEventListener('mouseenter', function () { if (!pinned) showPattern(i); });
      c.addEventListener('mouseleave', function () { if (!pinned) clear(); });
      c.addEventListener('focus', function () { if (!pinned) showPattern(i); });
      c.addEventListener('blur', function () { if (!pinned) clear(); });
      c.addEventListener('click', function () { pin('p:' + i, function () { showPattern(i); }); });
    });
  }

  /* ───────────────────────── LLD render contract ─────────────────────────
     markdown/lld/LLD_PLAYBOOK.md gives each LLD section a fixed shape: an exact
     heading, exact table headers, and fixed bold paragraph leads. This pass
     finds those shapes and draws a visual for each one. The Markdown the
     visual came from stays one click away ("Text"). A section that does not
     match its shape stays as plain Markdown. */

  // Standard terms for what a noun becomes. The last two show only when used.
  var RC_BINS = [
    { id: 'entity',       name: 'Entity',       def: 'Has an identity and a lifecycle.' },
    { id: 'value object', name: 'Value Object', def: 'No identity. Equal when the fields are equal.' },
    { id: 'interface',    name: 'Interface',    def: 'Behaviour behind an interface: a port or a strategy.' },
    { id: 'attribute',    name: 'Attribute',    def: 'A field or a role inside another type.' },
    { id: 'derived',      name: 'Derived',      def: 'Calculated from other data. Not a source of truth.' },
    { id: 'event',        name: 'Event',        def: 'An immutable record that something happened.', optional: true },
    { id: 'implementation', name: 'Implementation', def: 'A concrete type behind an interface.', optional: true }
  ];

  function sectionKey(h) {
    return headingText(h).replace(/^\s*\d+[.)]\s*/, '').trim().toLowerCase();
  }

  // Top-level sections: each h2 with the nodes up to the next h2 or h1.
  function rcSections(host) {
    var out = [], cur = null;
    Array.prototype.slice.call(host.children).forEach(function (node) {
      if (node.tagName === 'H1') { cur = null; return; }
      if (node.tagName === 'H2') { cur = { h: node, key: sectionKey(node), nodes: [] }; out.push(cur); return; }
      if (cur) cur.nodes.push(node);
    });
    return out;
  }

  // Split a section's nodes at its h3 headings.
  function rcSubsections(nodes) {
    var out = [], cur = null;
    nodes.forEach(function (node) {
      if (node.tagName === 'H3') { cur = { h: node, key: sectionKey(node), nodes: [] }; out.push(cur); return; }
      if (cur) cur.nodes.push(node);
    });
    return out;
  }

  // The first table whose leading headers are exactly `headers`.
  function rcTable(nodes, headers) {
    for (var i = 0; i < nodes.length; i++) {
      var n = nodes[i];
      var table = n.tagName === 'TABLE' ? n : n.querySelector && n.querySelector(':scope > table');
      if (!table) continue;
      var ths = table.querySelectorAll('thead th');
      if (ths.length < headers.length) continue;
      var match = headers.every(function (h, k) { return ths[k].textContent.trim().toLowerCase() === h.toLowerCase(); });
      if (!match) continue;
      return {
        node: n,
        rows: Array.prototype.map.call(table.querySelectorAll('tbody tr'), function (tr) {
          return Array.prototype.map.call(tr.children, function (td) {
            return { html: td.innerHTML.trim(), text: td.textContent.trim() };
          });
        })
      };
    }
    return null;
  }

  // A paragraph that opens with **Label:** (or **Label.**). Returns the rest.
  function rcLead(node, test) {
    if (!node || node.tagName !== 'P') return null;
    var first = node.firstChild;
    while (first && first.nodeType === 3 && !first.nodeValue.trim()) first = first.nextSibling;
    if (!first || first.tagName !== 'STRONG') return null;
    var label = first.textContent.trim().replace(/[:.]\s*$/, '');
    if (!test(label.toLowerCase(), label)) return null;
    var clone = node.cloneNode(true);
    clone.removeChild(clone.querySelector('strong'));
    return { node: node, label: label, html: clone.innerHTML.trim().replace(/^[:.]\s*/, '') };
  }

  function rcFindLead(nodes, name) {
    for (var i = 0; i < nodes.length; i++) {
      var hit = rcLead(nodes[i], function (l) { return l === name; });
      if (hit) return hit;
    }
    return null;
  }

  // Leads often continue a sentence in lower case; a card starts one.
  function rcCap(html) {
    return html.replace(/^([a-z])/, function (c) { return c.toUpperCase(); });
  }

  function rcEl(tag, cls, html) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (html !== undefined) n.innerHTML = html;
    return n;
  }

  /* Put `visual` where `anchor` was, with the source text one click away. */
  function rcMount(anchor, textNodes, visual, label) {
    var wrap = rcEl('div', 'rc');
    var bar = rcEl('div', 'rc-bar',
      '<span class="rc-label">' + escapeHtml(label) + '</span><span class="rc-tools"></span>' +
      '<button type="button" class="rc-swap" title="Show source text" aria-label="Show source text" aria-pressed="false">' + TEXT_VIEW_ICON + '</button>');
    var text = rcEl('div', 'rc-text');
    text.hidden = true;
    anchor.parentNode.insertBefore(wrap, anchor);
    textNodes.forEach(function (n) { if (n) text.appendChild(n); });
    wrap.appendChild(bar);
    wrap.appendChild(visual);
    wrap.appendChild(text);
    bar.querySelector('.rc-swap').addEventListener('click', function (event) {
      var showText = text.hidden;
      text.hidden = !showText;
      visual.hidden = showText;
      event.currentTarget.innerHTML = showText ? VISUAL_VIEW_ICON : TEXT_VIEW_ICON;
      event.currentTarget.setAttribute('aria-pressed', String(showText));
      event.currentTarget.setAttribute('aria-label', showText ? 'Show visual' : 'Show source text');
      event.currentTarget.title = showText ? 'Show visual' : 'Show source text';
    });
    return bar.querySelector('.rc-tools');
  }

  function rcTool(slot, label, onClick) {
    var b = rcEl('button', 'rc-tool', escapeHtml(label));
    b.type = 'button';
    b.addEventListener('click', onClick);
    slot.appendChild(b);
    return b;
  }

  function rcIconTool(slot, label, icon, onClick) {
    var b = rcEl('button', 'rc-tool rc-icon-tool', icon);
    b.type = 'button';
    b.title = label;
    b.setAttribute('aria-label', label);
    b.addEventListener('click', onClick);
    slot.appendChild(b);
    return b;
  }

  /* Flip cards: both faces share one grid cell, so a card is as tall as its
     longer face and the grid never jumps when a card turns. */
  function rcFlip(front, back, cls) {
    var card = rcEl('div', 'rc-flip' + (cls ? ' ' + cls : ''),
      '<div class="rc-flip-in"><div class="rc-face front">' + front + '</div>' +
      '<div class="rc-face back">' + back + '</div></div>');
    card.tabIndex = 0;
    card.setAttribute('role', 'button');
    card.setAttribute('aria-pressed', 'false');
    function turn() {
      var on = card.classList.toggle('flipped');
      card.setAttribute('aria-pressed', on ? 'true' : 'false');
    }
    card.addEventListener('click', function (event) { if (!event.target.closest('a, .rc-type')) turn(); });
    card.addEventListener('keydown', function (event) {
      if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); turn(); }
    });
    return card;
  }

  function rcFlipAll(slot, grid) {
    var b = rcIconTool(slot, 'Flip all cards', FLIP_ICON, function () {
      var cards = grid.querySelectorAll('.rc-flip');
      var anyFront = Array.prototype.some.call(cards, function (c) { return !c.classList.contains('flipped'); });
      cards.forEach(function (c) {
        c.classList.toggle('flipped', anyFront);
        c.setAttribute('aria-pressed', anyFront ? 'true' : 'false');
      });
      b.innerHTML = anyFront ? COLLAPSE_ALL_ICON : FLIP_ICON;
      b.title = anyFront ? 'Show card fronts' : 'Flip all cards';
      b.setAttribute('aria-label', b.title);
    });
  }

  /* ── one renderer per section ── */

  // The opening phrase of a bullet: its text up to the first colon, full stop,
  // comma or semicolon that ends a word. Punctuation inside code does not count.
  function rcOpening(li) {
    var out = rcEl('span'), done = false;
    Array.prototype.forEach.call(li.childNodes, function (node) {
      if (done) return;
      if (node.nodeType === 3) {
        var m = node.nodeValue.match(/[:.,;](\s|$)/);
        if (m) { out.appendChild(document.createTextNode(node.nodeValue.slice(0, m.index))); done = true; return; }
      }
      out.appendChild(node.cloneNode(true));
    });
    return out.innerHTML.trim();
  }

  function rcPositioning(sec) {
    var ul = sec.nodes.filter(function (n) { return n.tagName === 'UL'; })[0];
    if (!ul) return;
    var staff = rcFindLead(sec.nodes, 'staff signal');
    var lead = ul.previousElementSibling;  // "What the interviewer grades:"
    if (!lead || lead.tagName !== 'P' || !/:\s*$/.test(lead.textContent)) lead = null;
    var items = Array.prototype.map.call(ul.children, function (li) {
      return { label: rcOpening(li), html: li.innerHTML };
    });

    var row = rcEl('div', 'rc-sig-row', '<span class="k">Graded</span>');
    items.forEach(function (it, i) {
      var b = rcEl('button', 'rc-sig-b', '<span class="n">' + (i + 1) + '</span>' + it.label);
      b.type = 'button';
      ['mouseenter', 'focus', 'click'].forEach(function (ev) { b.addEventListener(ev, function () { pick(i); }); });
      row.appendChild(b);
    });
    var detail = rcEl('p', 'rc-sig-d');
    var v = rcEl('div', 'rc-sig');
    v.appendChild(row);
    v.appendChild(detail);
    if (staff) v.appendChild(rcEl('div', 'rc-banner', '<span class="k">Staff signal</span><p>' + rcCap(staff.html) + '</p>'));

    var cur = -1;
    function pick(i) {
      if (i === cur) return;
      var first = cur < 0;
      cur = i;
      Array.prototype.forEach.call(row.querySelectorAll('.rc-sig-b'), function (b, k) { b.classList.toggle('on', k === i); });
      detail.innerHTML = rcCap(items[i].html);
      if (!first) rcEnter(detail, 0);
    }
    rcMount(lead || ul, [lead, ul, staff && staff.node], v, 'Graded signals · ' + items.length);
    pick(0);
  }

  // One bar split into writes and reads; each part is as wide as its share of the actions.
  function rcDesigning(sec) {
    var t = rcTable(sec.nodes, ['Action', 'What it does', 'Writes?']);
    if (!t) return;
    var rows = t.rows.map(function (r) { return { name: r[0].html, what: r[1].html, write: /^yes/i.test(r[2].text) }; });
    var bar = rcEl('div', 'rc-split');
    var toks = [];
    [true, false].forEach(function (write) {
      var part = rows.filter(function (r) { return r.write === write; });
      if (!part.length) return;
      var seg = rcEl('div', 'rc-split-seg ' + (write ? 'w' : 'r'),
        '<span class="k">' + (write ? 'Writes · change state' : 'Reads · change nothing') + '</span><div class="toks"></div>');
      seg.style.flexGrow = part.length;
      part.forEach(function (r) {
        var b = rcEl('button', 'rc-tok', r.name);
        b.type = 'button';
        b._row = r;
        ['mouseenter', 'focus', 'click'].forEach(function (ev) { b.addEventListener(ev, function () { pick(b); }); });
        seg.querySelector('.toks').appendChild(b);
        toks.push(b);
      });
      bar.appendChild(seg);
    });
    var detail = rcEl('p', 'rc-split-d');
    var v = rcEl('div', 'rc-split-wrap');
    v.appendChild(bar);
    v.appendChild(detail);

    var curTok = null;
    function pick(b) {
      if (b === curTok) return;
      var first = !curTok;
      curTok = b;
      toks.forEach(function (x) { x.classList.toggle('on', x === b); });
      detail.innerHTML = '<b>' + b._row.name + '</b>' + b._row.what;
      if (!first) rcEnter(detail, 0);
    }
    rcMount(t.node, [t.node], v, 'Actions · ' + rows.length);
    pick(toks[0]);
  }

  /* A count in a block's bar of the items the reader has opened. */
  function rcSeen(slot, n) {
    var box = rcEl('span', 'rc-seen', '<span class="bar"><i></i></span><span class="ct">0/' + n + ' seen</span>');
    slot.appendChild(box);
    var seen = {};
    return function (i) {
      seen[i] = true;
      var k = Object.keys(seen).length;
      box.querySelector('.ct').textContent = k + '/' + n + ' seen';
      box.querySelector('i').style.width = Math.round(100 * k / n) + '%';
      box.classList.toggle('done', k === n);
    };
  }

  // The note's text without `skip`. A block that is already drawn counts once, by its source text.
  function rcNoteText(host, skip) {
    var parts = [];
    Array.prototype.forEach.call(host.children, function (n) {
      if (skip.indexOf(n) > -1) return;
      var src = n.classList.contains('rc') ? n.querySelector('.rc-text') : n;
      if (src) parts.push(src.textContent);
    });
    return parts.join(' ');
  }

  // Uses of a term, with any suffix: "evict" also counts "evicted" and "evicts".
  function rcCount(text, term) {
    var re = new RegExp('(^|[^\\w])' + term.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '\\w*', 'gi');
    return (text.match(re) || []).length;
  }

  function rcGlossary(sec, ctx) {
    var t = rcTable(sec.nodes, ['Term', 'Meaning in this design']);
    if (!t) return;
    t.rows.forEach(function (r) { ctx.terms.push({ term: r[0].text, def: r[1].text }); });

    // Word size follows how often the rest of the note uses the term.
    var text = rcNoteText(sec.h.parentNode, [sec.h].concat(sec.nodes));
    var uses = t.rows.map(function (r) { return rcCount(text, r[0].text); });
    var lo = Math.sqrt(Math.min.apply(null, uses)), hi = Math.sqrt(Math.max.apply(null, uses));
    var cloud = rcEl('div', 'rc-cloud-words');
    t.rows.forEach(function (r, i) {
      var f = hi > lo ? (Math.sqrt(uses[i]) - lo) / (hi - lo) : 0.5;
      var w = rcEl('button', 'rc-word' + (f > 0.6 ? ' big' : ''), r[0].html);
      w.type = 'button';
      w.style.fontSize = (13 + Math.round(f * 13)) + 'px';
      ['mouseenter', 'focus', 'click'].forEach(function (ev) { w.addEventListener(ev, function () { pick(i); }); });
      cloud.appendChild(w);
    });
    var def = rcEl('p', 'rc-cloud-def');
    var v = rcEl('div', 'rc-cloud');
    v.appendChild(cloud);
    v.appendChild(def);

    var cur = -1;
    function pick(i) {
      if (i === cur) return;
      var first = cur < 0;
      cur = i;
      Array.prototype.forEach.call(cloud.children, function (w, k) { w.classList.toggle('on', k === i); });
      def.innerHTML = '<b>' + t.rows[i][0].html + '</b>' + t.rows[i][1].html;
      if (!first) rcEnter(def, 0);
    }
    rcMount(t.node, [t.node], v, 'Terms · ' + t.rows.length + ' · bigger means used more');
    pick(uses.indexOf(Math.max.apply(null, uses)));
  }

  function rcClarifying(sec) {
    var t = rcTable(sec.nodes, ['Question', 'What it changes']);
    if (!t) return;
    var assume = rcFindLead(sec.nodes, 'assumptions');
    var n = t.rows.length;
    var v = rcEl('div', 'rc-clarify');
    var track = rcEl('div', 'rc-track');
    t.rows.forEach(function (r, i) {
      var b = rcEl('button', 'rc-stop', String(i + 1));
      b.type = 'button';
      b.title = r[0].text;
      b.setAttribute('aria-label', 'Question ' + (i + 1));
      b.addEventListener('click', function () { pick(i); });
      b.addEventListener('mouseenter', function () { pick(i); });
      track.appendChild(b);
    });
    track.addEventListener('keydown', function (event) {
      var d = event.key === 'ArrowRight' ? 1 : event.key === 'ArrowLeft' ? -1 : 0;
      if (!d) return;
      event.preventDefault();
      pick((cur + d + n) % n);
      track.children[cur].focus();
    });
    var card = rcEl('div', 'rc-stop-card');
    v.appendChild(track);
    v.appendChild(card);
    if (assume) {
      v.appendChild(rcEl('div', 'rc-strip', '<span class="k">Assumptions</span>' +
        assume.html.split(/;\s*/).filter(Boolean).map(function (a) {
          return '<span class="rc-pill">' + rcCap(a.replace(/\.\s*$/, '')) + '</span>';
        }).join('')));
    }

    // In recall mode the answer waits for a click.
    var cur = -1, shown = {}, mark = function () {};
    function draw() {
      var hide = document.body.classList.contains('recall') && !shown[cur];
      card.innerHTML = '<span class="k">Question ' + (cur + 1) + ' of ' + n + '</span>' +
        '<p class="q">' + t.rows[cur][0].html + '</p>' +
        (hide ? '<button type="button" class="rc-reveal">What does it change?</button>'
              : '<span class="k ok">What it changes</span><p>' + t.rows[cur][1].html + '</p>');
      var btn = card.querySelector('.rc-reveal');
      if (btn) btn.addEventListener('click', function () { shown[cur] = true; draw(); });
      else mark(cur);
    }
    function pick(i) {
      if (i === cur) return;
      var dir = cur < 0 ? 0 : i > cur ? 1 : -1;
      cur = i;
      Array.prototype.forEach.call(track.children, function (b, k) { b.classList.toggle('on', k === i); });
      track.children[i].classList.add('seen');
      draw();
      if (dir) rcEnter(card, dir * 18);
    }
    var tools = rcMount(t.node, [t.node, assume && assume.node], v, 'Clarifying questions · ' + n);
    mark = rcSeen(tools, n);
    pick(0);
  }

  function rcRequirements(sec) {
    var t = rcTable(sec.nodes, ['Requirement', 'Primary use case', 'Observable result']);
    if (!t) return;
    var n = t.rows.length;
    var list = rcEl('div', 'rc-req-list');
    t.rows.forEach(function (r, i) {
      var b = rcEl('button', 'rc-req-item', '<span class="n">R' + (i + 1) + '</span><span class="t">' + r[0].html + '</span>');
      b.type = 'button';
      b.addEventListener('click', function () { pick(i); });
      list.appendChild(b);
    });
    list.addEventListener('keydown', function (event) {
      var d = event.key === 'ArrowDown' ? 1 : event.key === 'ArrowUp' ? -1 : 0;
      if (!d) return;
      event.preventDefault();
      pick((cur + d + n) % n);
      list.children[cur].focus();
    });
    var detail = rcEl('div', 'rc-req-detail');
    var v = rcEl('div', 'rc-reqs');
    v.appendChild(list);
    v.appendChild(detail);

    var cur = -1, mark = function () {};
    function pick(i) {
      if (i === cur) return;
      var first = cur < 0;
      cur = i;
      Array.prototype.forEach.call(list.children, function (b, k) { b.classList.toggle('on', k === i); });
      list.children[i].classList.add('seen');
      var r = t.rows[i];
      detail.innerHTML = '<span class="k">R' + (i + 1) + '</span><p class="ttl">' + r[0].html + '</p>' +
        '<span class="k">Use case</span><p>' + r[1].html + '</p>' +
        '<span class="k ok">You can see</span><p>' + r[2].html + '</p>';
      if (!first) rcEnter(detail, 0);
      mark(i);
    }
    var tools = rcMount(t.node, [t.node], v, 'Requirements · ' + n);
    mark = rcSeen(tools, n);
    pick(0);
  }

  function rcEntities(sec) {
    var t = rcTable(sec.nodes, ['Noun', 'Becomes', 'Reason']);
    // The responsibility block feeds the class diagram's hover panel, and
    // shows as a labelled list in place of the code block.
    var slab = sec.nodes.filter(function (n) { return n.classList && n.classList.contains('slab'); })[0];
    if (slab) {
      var duties = [];
      (slab.querySelector('pre code') || slab.querySelector('pre') || slab).textContent.split('\n').forEach(function (line) {
        var m = line.match(/^\s*(\w+)\s{2,}(\S.*)$/);
        if (!m) return;
        state.responsibilities[m[1]] = m[2].trim();
        duties.push(m);
      });
      if (duties.length) {
        var dutyLead = rcFindLead(sec.nodes, 'responsibilities');
        var list = rcEl('dl', 'rc-duties', duties.map(function (m) {
          return '<dt><code>' + escapeHtml(m[1]) + '</code></dt><dd>' + escapeHtml(m[2].trim()).replace(/^[a-z](?=[a-z]*\s)/, function (c) { return c.toUpperCase(); }) + '</dd>';
        }).join(''));
        // The list starts folded; the wrapper keeps the fold when the reader
        // swaps to the source text and back.
        var fold = rcEl('div', 'rc-duties-fold');
        fold.appendChild(list);
        list.hidden = true;
        var dutyTools = rcMount(slab, [dutyLead && dutyLead.node, slab], fold,
          'Responsibilities · ' + duties.length + ' types the design keeps, one job each');
        var dutyToggle = rcTool(dutyTools, 'Show', function () {
          list.hidden = !list.hidden;
          dutyToggle.textContent = list.hidden ? 'Show' : 'Hide';
          dutyToggle.setAttribute('aria-expanded', String(!list.hidden));
        });
        dutyToggle.setAttribute('aria-expanded', 'false');
      }
    }
    if (!t) return;
    var nouns = rcFindLead(sec.nodes, 'nouns');

    var items = t.rows.map(function (r, i) {
      var head = r[1].text.toLowerCase();
      var word = (RC_BINS.filter(function (b) { return head.indexOf(b.id) === 0; })[0] || {}).id || '';
      var type = (r[1].html.match(/<code>([^<]+)<\/code>/) || [])[1] || '';
      return { i: i, noun: r[0].html, bin: word, type: type, reason: r[2].html };
    });
    var v = rcEl('div', 'rc-sorter');
    v.innerHTML =
      '<p class="rc-sub">Pick a noun, then pick the bin it belongs in.</p>' +
      '<div class="rc-pool"></div>' +
      '<div class="rc-bins">' + RC_BINS.filter(function (b) {
        return !b.optional || items.some(function (it) { return it.bin === b.id; });
      }).map(function (b) {
        return '<div class="rc-bin" data-bin="' + b.id + '" role="button" tabindex="0">' +
          '<p class="rc-bin-h"><b>' + b.name + '</b><span>' + b.def + '</span></p><div class="rc-bin-items"></div></div>';
      }).join('') + '</div>';
    var pool = v.querySelector('.rc-pool');
    var picked = null, misses = 0;

    // Hover on a noun shows the responsibility line of the type it becomes.
    // A field such as Session.play shows the line of its owner.
    function dutyTip(it) {
      var base = it.type.split('.')[0], duty = state.responsibilities[base];
      if (!duty) return '';
      var line = base + ': ' + rcCap(duty) + '.';
      return base === it.type ? line : it.type + ' is a field of ' + base + '. ' + line;
    }

    function chipFor(it) {
      var chip = rcEl('button', 'rc-noun', it.noun);
      chip.type = 'button';
      chip.dataset.i = it.i;
      var tip = dutyTip(it);
      if (tip) chip.dataset.tip = tip;
      chip.addEventListener('click', function () {
        pool.querySelectorAll('.rc-noun.sel').forEach(function (c) { c.classList.remove('sel'); });
        picked = picked === it ? null : it;
        if (picked) chip.classList.add('sel');
        v.classList.toggle('picking', !!picked);
      });
      return chip;
    }
    items.forEach(function (it) { pool.appendChild(chipFor(it)); });

    function place(it) {
      var chip = pool.querySelector('.rc-noun[data-i="' + it.i + '"]');
      if (chip) chip.remove();
      var bin = v.querySelector('.rc-bin[data-bin="' + it.bin + '"] .rc-bin-items');
      if (!bin) return;
      var card = rcEl('div', 'rc-sorted',
        '<b>' + it.noun + '</b>' + (it.type ? ' → <code>' + escapeHtml(it.type) + '</code>' : '') +
        '<p>' + it.reason + '</p>');
      card.title = 'Click to put it back';
      card.addEventListener('click', function (event) {
        event.stopPropagation();  // a click here must not drop a picked noun into the bin
        unplace(it, card);
      });
      bin.appendChild(card);
      score();
    }

    // Back to the pool, in its table position.
    function unplace(it, card) {
      card.remove();
      var done = pool.querySelector('.rc-done');
      if (done) done.remove();
      var next = Array.prototype.filter.call(pool.querySelectorAll('.rc-noun'), function (c) { return +c.dataset.i > it.i; })[0];
      pool.insertBefore(chipFor(it), next || null);
      score();
    }

    function score() {
      var left = pool.querySelectorAll('.rc-noun').length;
      status.textContent = (items.length - left) + '/' + items.length + ' sorted' +
        (misses ? ' · ' + misses + ' miss' + (misses > 1 ? 'es' : '') : '');
      if (!left) pool.innerHTML = '<p class="rc-done">All sorted.</p>';
    }

    v.querySelectorAll('.rc-bin').forEach(function (bin) {
      function drop() {
        if (!picked) return;
        if (bin.dataset.bin === picked.bin) {
          place(picked);
        } else {
          misses++;
          bin.classList.remove('miss');
          void bin.offsetWidth;  // restart the shake
          bin.classList.add('miss');
          setTimeout(function () { bin.classList.remove('miss'); }, 900);
          score();
        }
        picked = null;
        v.classList.remove('picking');
        pool.querySelectorAll('.rc-noun.sel').forEach(function (c) { c.classList.remove('sel'); });
      }
      bin.addEventListener('click', drop);
      bin.addEventListener('keydown', function (event) {
        if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); drop(); }
      });
    });

    var tools = rcMount(t.node, [nouns && nouns.node, t.node], v, 'Noun sorter · ' + items.length + ' nouns');
    var status = rcEl('span', 'rc-status');
    tools.appendChild(status);
    rcIconTool(tools, 'Sort all nouns', SORT_ICON, function () {
      items.forEach(function (it) { if (pool.querySelector('.rc-noun[data-i="' + it.i + '"]')) place(it); });
    });
    score();
  }

  function rcCoreTypes(sec) {
    var order = ['primitives and enums', 'value types', 'interfaces', 'entities'];
    var subs = rcSubsections(sec.nodes).filter(function (s) { return order.indexOf(s.key) > -1; });
    if (subs.length < 2) return;
    var v = rcEl('div', 'tab-widget rc-tabs');
    var nav = rcEl('div', 'tab-widget-nav');
    var panels = rcEl('div', 'tab-widget-panels');
    v.appendChild(nav);
    v.appendChild(panels);
    var originals = [];
    subs.forEach(function (s, i) {
      var btn = rcEl('button', 'tab-widget-btn' + (i ? '' : ' active'), escapeHtml(headingText(s.h)));
      btn.type = 'button';
      var panel = rcEl('div', 'tab-widget-panel' + (i ? '' : ' active'));
      s.nodes.forEach(function (n) { panel.appendChild(n.cloneNode(true)); });
      // A subsection can hold its own code tabs (Generic, Non-generic).
      panel.querySelectorAll('.tab-widget').forEach(wireTabWidget);
      btn.addEventListener('click', function () {
        // Direct children only, so a switch here leaves the inner code tabs alone.
        Array.prototype.forEach.call(nav.children, function (b) { b.classList.remove('active'); });
        Array.prototype.forEach.call(panels.children, function (p) { p.classList.remove('active'); });
        btn.classList.add('active');
        panel.classList.add('active');
      });
      nav.appendChild(btn);
      panels.appendChild(panel);
      originals.push(s.h);
      originals.push.apply(originals, s.nodes);
      if (s.key === 'interfaces') {
        s.nodes.forEach(function (n) {
          n.textContent.split('\n').forEach(function (line) {
            var m = line.match(/\/\/\s*(\w+) is called by (.+?); implemented by (.+?)\.?\s*$/);
            if (m) state.roles[m[1]] = { by: m[2], impl: m[3] };
          });
        });
      }
    });
    rcMount(subs[0].h, originals, v, 'Core types · ' + subs.length + ' groups');
  }

  function rcPatterns(sec) {
    var t = rcTable(sec.nodes, ['Pattern', 'Where', 'Why it fits']);
    if (t) {
      var groups = [], byName = {};
      t.rows.forEach(function (r) {
        var g = byName[r[0].text];
        if (!g) { g = byName[r[0].text] = { name: r[0].html, rows: [] }; groups.push(g); }
        g.rows.push(r);
      });
      var v = rcEl('div', 'rc-patterns', groups.map(function (g) {
        return '<div class="rc-pattern"><p class="rc-pattern-h">' + g.name + '</p>' + g.rows.map(function (r) {
          return '<div class="rc-where">' + r[1].html + '</div><p>' + r[2].html + '</p>';
        }).join('') + '</div>';
      }).join(''));
      rcMount(t.node, [t.node], v, 'Patterns · click a type to find it in the diagram');
    }

    var solid = rcSubsections(sec.nodes).filter(function (s) { return s.key === 'solid in this design'; })[0];
    if (!solid) return;
    var names = ['single responsibility', 'open/closed', 'liskov substitution', 'interface segregation', 'dependency inversion'];
    var leads = [];
    solid.nodes.forEach(function (n) {
      var hit = rcLead(n, function (l) { return names.indexOf(l) > -1; });
      if (hit) leads.push(hit);
    });
    if (!leads.length) return;
    var tabs = rcEl('div', 'tab-widget rc-tabs rc-solid');
    var nav = rcEl('div', 'tab-widget-nav');
    var panels = rcEl('div', 'tab-widget-panels');
    tabs.appendChild(nav);
    tabs.appendChild(panels);
    leads.forEach(function (l, i) {
      var btn = rcEl('button', 'tab-widget-btn' + (i ? '' : ' active'),
        '<b>' + l.label.charAt(0) + '</b> ' + escapeHtml(l.label));
      btn.type = 'button';
      var panel = rcEl('div', 'tab-widget-panel' + (i ? '' : ' active'), '<p>' + rcCap(l.html) + '</p>');
      btn.addEventListener('click', function () {
        nav.querySelectorAll('.active').forEach(function (b) { b.classList.remove('active'); });
        panels.querySelectorAll('.active').forEach(function (p) { p.classList.remove('active'); });
        btn.classList.add('active');
        panel.classList.add('active');
      });
      nav.appendChild(btn);
      panels.appendChild(panel);
    });
    rcMount(solid.h, [solid.h].concat(leads.map(function (l) { return l.node; })), tabs, 'SOLID in this design');
  }

  function rcDecisions(sec) {
    var subs = rcSubsections(sec.nodes);
    var cards = [];
    subs.forEach(function (s) {
      var chosen = rcFindLead(s.nodes, 'chosen');
      if (!chosen) return;
      var rejected = [];
      s.nodes.forEach(function (n) {
        var hit = rcLead(n, function (l) { return l.indexOf('rejected:') === 0; });
        if (hit) rejected.push(hit);
      });
      cards.push({ s: s, chosen: chosen, rejected: rejected });
    });
    if (!cards.length) return;
    var grid = rcEl('div', 'rc-flips rc-decisions');
    var originals = [];
    cards.forEach(function (c) {
      var title = escapeHtml(headingText(c.s.h));
      grid.appendChild(rcFlip(
        '<p class="ttl">' + title + '</p><span class="k ok">Chosen</span><p>' + rcCap(c.chosen.html) + '</p>' +
          (c.rejected.length ? '<span class="hint">' + c.rejected.length + ' rejected option' +
            (c.rejected.length > 1 ? 's' : '') + ' on the back</span>' : ''),
        '<p class="ttl">' + title + '</p>' + c.rejected.map(function (r) {
          return '<span class="k no">Rejected</span><p><b>' + r.label.replace(/^rejected:\s*/i, '') + '.</b> ' + r.html + '</p>';
        }).join(''),
        'wide'));
      originals.push(c.s.h);
      originals.push.apply(originals, c.s.nodes);
    });
    var tools = rcMount(cards[0].s.h, originals, grid, 'Decisions · ' + cards.length);
    rcFlipAll(tools, grid);
  }

  function rcEdgeCases(sec) {
    var t = rcTable(sec.nodes, ['Scenario', 'Handling']);
    if (!t) return;
    var v = rcEl('div', 'rc-quiz');
    var list = rcEl('div', 'rc-quiz-list');
    t.rows.forEach(function (r) {
      var item = rcEl('div', 'rc-q',
        '<p class="s">' + r[0].html + '</p><p class="a">' + r[1].html + '</p>');
      item.tabIndex = 0;
      item.setAttribute('role', 'button');
      item.dataset.text = (r[0].text + ' ' + r[1].text).toLowerCase();
      function show() { item.classList.toggle('open'); count(); }
      item.addEventListener('click', function (event) { if (!event.target.closest('a, .rc-type')) show(); });
      item.addEventListener('keydown', function (event) {
        if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); show(); }
      });
      list.appendChild(item);
    });
    var find = rcEl('input', 'rc-find');
    find.type = 'search';
    find.placeholder = 'Filter the scenarios…';
    find.addEventListener('input', function () {
      var q = find.value.trim().toLowerCase();
      list.querySelectorAll('.rc-q').forEach(function (it) { it.hidden = !!q && it.dataset.text.indexOf(q) < 0; });
    });
    v.appendChild(find);
    v.appendChild(list);
    var tools = rcMount(t.node, [t.node], v, 'Edge cases · say the handling, then check');
    var status = rcEl('span', 'rc-status');
    tools.appendChild(status);
    function count() {
      status.textContent = list.querySelectorAll('.rc-q.open').length + '/' + t.rows.length + ' open';
    }
    var openAll = rcIconTool(tools, 'Open all edge cases', EXPAND_ALL_ICON, function () {
      var anyClosed = list.querySelector('.rc-q:not(.open)');
      list.querySelectorAll('.rc-q').forEach(function (it) { it.classList.toggle('open', !!anyClosed); });
      openAll.innerHTML = anyClosed ? COLLAPSE_ALL_ICON : EXPAND_ALL_ICON;
      openAll.title = anyClosed ? 'Close all edge cases' : 'Open all edge cases';
      openAll.setAttribute('aria-label', openAll.title);
      count();
    });
    count();
  }

  function rcExtensions(sec) {
    var t = rcTable(sec.nodes, ['Extension', 'What changes']);
    if (!t) return;
    var v = rcEl('div', 'rc-exts', t.rows.map(function (r) {
      return '<div class="rc-ext"><b>' + r[0].html + '</b><p>' + r[1].html + '</p></div>';
    }).join(''));
    rcMount(t.node, [t.node], v, 'Extension points · click a type to find it in the diagram');
  }

  function rcSummary(sec, ctx, note) {
    var inv = rcSubsections(sec.nodes).filter(function (s) { return s.key === 'invariants'; })[0];
    if (!inv) return;
    var ol = inv.nodes.filter(function (n) { return n.tagName === 'OL'; })[0];
    if (!ol) return;
    var key = 'prep.inv.' + note.id;
    var known = {};
    try { known = JSON.parse(recall(key, '{}')) || {}; } catch (e) {}
    var items = Array.prototype.map.call(ol.children, function (li) {
      var hit = rcLead(rcEl('p', '', li.innerHTML), function () { return true; });
      return hit ? { name: hit.label, html: hit.html } : { name: '', html: li.innerHTML };
    });
    var v = rcEl('ol', 'rc-invariants');
    items.forEach(function (it, i) {
      var row = rcEl('li', known[i] ? 'known' : '',
        '<label class="chk" title="I can state this invariant"><input type="checkbox"' + (known[i] ? ' checked' : '') + '></label>' +
        '<div class="body" role="button" tabindex="0"><b>' + escapeHtml(it.name || 'Invariant ' + (i + 1)) + '</b>' +
        '<p>' + it.html + '</p></div>');
      row.querySelector('input').addEventListener('change', function (event) {
        if (event.target.checked) known[i] = 1; else delete known[i];
        row.classList.toggle('known', event.target.checked);
        store(key, JSON.stringify(known));
        count();
      });
      var body = row.querySelector('.body');
      function open() { row.classList.toggle('open'); }
      body.addEventListener('click', function (event) { if (!event.target.closest('a, .rc-type')) open(); });
      body.addEventListener('keydown', function (event) {
        if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); open(); }
      });
      v.appendChild(row);
    });
    var tools = rcMount(inv.h, [inv.h, ol], v, 'Invariants · name them, then check');
    var status = rcEl('span', 'rc-status');
    tools.appendChild(status);
    function count() {
      status.textContent = Object.keys(known).length + '/' + items.length + ' known';
    }
    var showAll = rcIconTool(tools, 'Show all invariants', EXPAND_ALL_ICON, function () {
      var anyClosed = v.querySelector('li:not(.open)');
      v.querySelectorAll('li').forEach(function (li) { li.classList.toggle('open', !!anyClosed); });
      showAll.innerHTML = anyClosed ? COLLAPSE_ALL_ICON : EXPAND_ALL_ICON;
      showAll.title = anyClosed ? 'Hide all invariants' : 'Show all invariants';
      showAll.setAttribute('aria-label', showAll.title);
    });
    count();
  }

  /* Rejected approaches, one at a time: the trace, with the reason beside it as a
     red margin note. Each `### Naive N` must hold one trace block and one
     **Fails because:** line; otherwise the section stays as Markdown. */
  function rcNaive(sec) {
    var items = [];
    var ok = rcSubsections(sec.nodes).every(function (s) {
      var slab = s.nodes.filter(function (n) { return n.classList && n.classList.contains('slab'); })[0];
      var fails = rcFindLead(s.nodes, 'fails because');
      if (!slab || !fails) return false;
      items.push({
        title: escapeHtml(headingText(s.h).replace(/^\s*naive\s+\d+\s*[:.]\s*/i, '')),
        trace: escapeHtml((slab.querySelector('pre code') || slab.querySelector('pre') || slab).textContent.replace(/\s+$/, '')),
        why: rcCap(fails.html),
        nodes: [s.h].concat(s.nodes)
      });
      return true;
    });
    if (!ok || !items.length) return;

    var n = items.length, cur = 0;
    var v = rcEl('div', 'rc-pen');
    v.tabIndex = 0;
    function draw() {
      var it = items[cur];
      v.innerHTML =
        '<div class="rc-pen-top"><span class="k">Naive ' + (cur + 1) + ' of ' + n + '</span>' +
        '<span class="rc-pen-nav"><button type="button" class="rc-tool" data-d="-1" aria-label="Previous approach">‹</button>' +
        '<button type="button" class="rc-tool" data-d="1" aria-label="Next approach">›</button></span></div>' +
        '<p class="rc-pen-title"><span class="rc-pen-x" aria-hidden="true">✕</span><span>' + it.title + '</span></p>' +
        '<div class="rc-pen-body"><pre class="rc-pen-trace">' + it.trace + '</pre>' +
        '<div class="rc-pen-note"><span class="k">Fails because</span><p>' + it.why + '</p></div></div>';
      v.querySelectorAll('[data-d]').forEach(function (b) {
        b.addEventListener('click', function () { step(+b.dataset.d); });
      });
    }
    function step(d) {
      cur = (cur + d + n) % n;
      draw();
      rcEnter(v.querySelector('.rc-pen-title'), d * 20);
      rcEnter(v.querySelector('.rc-pen-body'), d * 20);
    }
    v.addEventListener('keydown', function (event) {
      if (event.key === 'ArrowRight' || event.key === 'ArrowLeft') {
        event.preventDefault();
        step(event.key === 'ArrowRight' ? 1 : -1);
      }
    });
    draw();
    var first = items[0].nodes[0];
    rcMount(first, [].concat.apply([], items.map(function (it) { return it.nodes; })), v, 'Rejected approaches · ' + n);
  }

  /* Chosen algorithm: every case title is visible at once, and one case is open.
     The original nodes move into the panels, so code blocks and pictures keep
     their tools. reveal() opens the panel of a linked case. */
  function rcCases(sec) {
    var subs = rcSubsections(sec.nodes).filter(function (s) { return /^\s*case\s+\d+/i.test(headingText(s.h)); });
    if (subs.length < 2) return;
    var wrap = rcEl('div', 'rc-cases');
    var bar = rcEl('div', 'rc-bar', '<span class="rc-label">Cases · ' + subs.length + '</span>');
    var nav = rcEl('div', 'rc-case-nav');
    wrap.appendChild(bar);
    wrap.appendChild(nav);
    subs[0].h.parentNode.insertBefore(wrap, subs[0].h);
    var buttons = [], panels = [];
    subs.forEach(function (s, i) {
      var title = headingText(s.h).replace(/^\s*case\s+\d+\s*[:.]\s*/i, '');
      var b = rcEl('button', 'rc-case-btn', '<span class="n">' + (i + 1) + '</span>' + escapeHtml(title));
      b.type = 'button';
      b.addEventListener('click', function () { show(i); });
      nav.appendChild(b);
      var panel = rcEl('div', 'rc-case-panel');
      panel.dataset.i = i;
      panel.appendChild(s.h);
      s.nodes.forEach(function (n) { panel.appendChild(n); });
      wrap.appendChild(panel);
      buttons.push(b);
      panels.push(panel);
    });
    var shown = -1;
    function show(i) {
      buttons.forEach(function (b, k) { b.classList.toggle('on', k === i); });
      panels.forEach(function (p, k) { p.hidden = k !== i; });
      if (shown >= 0 && shown !== i) rcEnter(panels[i], i > shown ? 18 : -18);
      shown = i;
    }
    wrap._showCase = show;
    show(0);
  }

  // A state machine's transition table starts folded under its diagram.
  function rcFoldTransitions(host) {
    rcSections(host).forEach(function (sec) {
      if (!/state machine|lifecycle/.test(sec.key)) return;
      sec.nodes.forEach(function (n) {
        var table = n.tagName === 'TABLE' ? n : n.querySelector && n.querySelector(':scope > table');
        if (!table) return;
        var ths = table.querySelectorAll('thead th');
        if (ths.length < 2 || ths[0].textContent.trim().toLowerCase() !== 'from' ||
            ths[1].textContent.trim().toLowerCase() !== 'event') return;
        var box = rcEl('details', 'rc-transitions');
        box.appendChild(rcEl('summary', '', 'Transitions table · ' + table.querySelectorAll('tbody tr').length + ' rows'));
        n.parentNode.insertBefore(box, n);
        box.appendChild(n);
        box.addEventListener('toggle', function () { if (box.open) rcEnter(n, 0); });
      });
    });
  }

  var RC_RENDERERS = {
    'interview positioning': rcPositioning,
    'what are we designing?': rcDesigning,
    'glossary': rcGlossary,
    'clarifying questions': rcClarifying,
    'requirements and use cases': rcRequirements,
    'why not the naive approach?': rcNaive,
    'chosen algorithm: visualised': rcCases,
    'how we derive the entities': rcEntities,
    'core types': rcCoreTypes,
    'design patterns used': rcPatterns,
    'key design decisions and rejected alternatives': rcDecisions,
    'edge cases the interviewer will probe': rcEdgeCases,
    'extension points': rcExtensions,
    'staff-level summary': rcSummary
  };

  function renderContract(host, note) {
    state.responsibilities = {};
    state.roles = {};
    state.diagramClasses = {};
    if (note.topic !== 'lld') return;

    // Class names from the note's class diagram, so a backticked type anywhere
    // in the note can point at its box.
    host.querySelectorAll('.mermaid-figure').forEach(function (fig) {
      var src = fig.dataset.mermaid || '';
      if (!/^\s*classDiagram/.test(src)) return;
      src.replace(/^\s*class\s+(\w+)/gm, function (m, name) { state.diagramClasses[name] = true; });
    });

    var ctx = { terms: [] };
    rcSections(host).forEach(function (sec) {
      var fn = RC_RENDERERS[sec.key];
      if (!fn) return;
      try { fn(sec, ctx, note); } catch (e) { console.warn('render contract: ' + sec.key, e); }
    });
    rcFoldTransitions(host);
    rcLinkTypes(host);
    if (ctx.terms.length) rcGlossaryHover(host, ctx.terms);
  }

  /* A backticked type that the class diagram draws: hover shows its
     responsibility, click shows it in the diagram. */
  function rcLinkTypes(host) {
    var names = state.diagramClasses;
    if (!Object.keys(names).length) return;
    host.querySelectorAll('code').forEach(function (code) {
      if (code.closest('pre, .slab, .mermaid-figure, .rc-text, h1, h2, h3, h4')) return;
      var name = code.textContent.trim().replace(/[\[<~(].*$/, '').split('.')[0];
      if (!names[name]) return;
      code.classList.add('rc-type');
      code.dataset.cls = name;
      code.tabIndex = 0;
      var tip = state.responsibilities[name];
      if (tip) code.dataset.tip = name + ': ' + rcCap(tip) + '.';
    });
  }

  var rcTipNode = null;
  function rcTip(target) {
    if (!rcTipNode) {
      rcTipNode = rcEl('div', 'rc-tip');
      rcTipNode.hidden = true;
      document.body.appendChild(rcTipNode);
    }
    if (!target) { rcTipNode.hidden = true; return; }
    rcTipNode.textContent = target.dataset.tip;
    rcTipNode.hidden = false;
    var box = target.getBoundingClientRect(), pane = el.pane.getBoundingClientRect();
    var w = rcTipNode.offsetWidth, h = rcTipNode.offsetHeight;
    var left = Math.max(pane.left + 8, Math.min(box.left, pane.right - w - 12));
    var top = box.top - h - 8;
    if (top < pane.top + 4) top = box.bottom + 8;
    rcTipNode.style.left = left + 'px';
    rcTipNode.style.top = top + 'px';
  }

  function rcShowInDiagram(name) {
    var fig = el.doc.querySelector('.cd-live');
    if (!fig) return toast('The class diagram is still loading');
    reveal(fig, 'center');
    fig.dispatchEvent(new CustomEvent('cd-show', { detail: name }));
  }

  /* Glossary terms get a dotted underline and a hover meaning: the first use
     in each section, outside code, headings, tables and the visuals. */
  function rcGlossaryHover(host, terms) {
    var sorted = terms.slice().sort(function (a, b) { return b.term.length - a.term.length; });
    var byLower = {};
    sorted.forEach(function (t) { byLower[t.term.toLowerCase()] = t; });
    var re = new RegExp('\\b(' + sorted.map(function (t) {
      return t.term.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    }).join('|') + ')(?:s|es)?\\b', 'i');

    var seen = {};
    Array.prototype.slice.call(host.children).forEach(function (block) {
      if (block.tagName === 'H2') { seen = {}; return; }
      if (/^H[1-4]$/.test(block.tagName) || block.classList.contains('rc') ||
          block.classList.contains('slab') || block.classList.contains('mermaid-figure') ||
          block.classList.contains('table-scroll')) return;
      var walker = document.createTreeWalker(block, NodeFilter.SHOW_TEXT);
      var nodes = [];
      while (walker.nextNode()) nodes.push(walker.currentNode);
      nodes.forEach(function (node) {
        if (node.parentNode.closest('code, pre, a, strong, button, .rc-term, figure, table')) return;
        var m = node.nodeValue.match(re);
        if (!m) return;
        var t = byLower[m[1].toLowerCase()];
        if (!t || seen[t.term]) return;
        seen[t.term] = true;
        var after = node.splitText(m.index);
        after.splitText(m[0].length);
        var span = rcEl('span', 'rc-term');
        span.dataset.tip = t.term + ': ' + t.def;
        span.tabIndex = 0;
        span.textContent = after.nodeValue;
        after.parentNode.replaceChild(span, after);
      });
    });
  }

  /* ───────────────────────── outline + scroll spy ───────────────────────── */

  function buildOutline(note) {
    // h1[id]: the note's own part headings. The title h1 in .doc-head has no id.
    var heads = Array.prototype.slice.call(el.doc.querySelectorAll('h1[id], h2, h3'))
      .filter(function (h) { return !h.closest('.rc-text, .rc-case-panel'); });
    state.headings = heads;
    el.outline.classList.add('note-outline');

    var topLevel = heads.filter(function (h) { return h.tagName !== 'H3'; });
    el.outline.innerHTML =
      '<div class="outline-compact"></div>' +
      '<div class="outline-full" hidden><div class="outline-full-head"><span>All sections</span>' +
        '<button type="button" class="outline-close" title="Close all sections" aria-label="Close all sections">' +
          '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="m4 4 8 8m0-8-8 8"/></svg></button></div>' +
        '<div class="outline-full-list">' + topLevel.map(function (h) { return outlineLink(note, h, 'outline-full-item'); }).join('') + '</div></div>';

    el.outline.querySelectorAll('[data-outline-target]').forEach(function (a) {
      a.addEventListener('click', function () {
        var target = document.getElementById(a.dataset.outlineTarget);
        if (target) reveal(target);
        history.replaceState(null, '', '#/' + note.id + '::' + a.dataset.outlineTarget);
        closeOutlineAll();
      });
    });
    el.outline.querySelector('.outline-close').addEventListener('click', closeOutlineAll);

    buildRailSections(note);
    markSpy();
  }

  /* The open note lists its sections under its entry in the library rail:
     the section being read with its h3s, and two sections either side. The
     window follows the scroll; "All sections" shows every h2. A click on a
     section scrolls to it; a click on the open note folds or unfolds the list. */
  function buildRailSections(note) {
    var oldContents = $('study-contents');
    if (oldContents) oldContents.remove();
    var oldSwitch = $('study-nav-switch');
    if (oldSwitch) oldSwitch.remove();
    var item = el.topics.querySelector('.note-item[data-id="' + CSS.escape(note.id) + '"]');
    if (!item) return;
    var box = document.createElement('div');
    box.className = 'rail-sections';
    var group = null;
    state.headings.forEach(function (h) {
      if (h.tagName !== 'H3' || !group) {
        group = document.createElement('div');
        group.className = 'rail-sec-group';
        box.appendChild(group);
        group.insertAdjacentHTML('beforeend', outlineLink(note, h, 'rail-sec'));
        return;
      }
      group.insertAdjacentHTML('beforeend', outlineLink(note, h, 'rail-sec rail-sub'));
    });
    box.querySelectorAll('[data-outline-target]').forEach(function (a) {
      a.addEventListener('click', function () {
        var target = document.getElementById(a.dataset.outlineTarget);
        if (target) reveal(target);
        history.replaceState(null, '', '#/' + note.id + '::' + a.dataset.outlineTarget);
        document.body.classList.remove('rail-open');
      });
    });
    var all = document.createElement('button');
    all.type = 'button';
    all.className = 'rail-sec-all';
    all.textContent = 'All ' + box.children.length + ' sections';
    all.addEventListener('click', function () {
      var on = box.classList.toggle('all');
      all.textContent = on ? 'Nearby sections' : 'All ' + box.querySelectorAll('.rail-sec-group').length + ' sections';
      updateRailSections(markSpy.last);
    });
    box.appendChild(all);
    {
      var switcher = document.createElement('div');
      switcher.id = 'study-nav-switch';
      switcher.setAttribute('role', 'group');
      switcher.setAttribute('aria-label', 'Navigation view');
      switcher.innerHTML = '<button type="button" aria-pressed="true">This note</button><button type="button" aria-pressed="false">Library</button>';
      var contents = document.createElement('nav');
      contents.id = 'study-contents';
      contents.setAttribute('aria-label', 'On this page');
      var title = document.createElement('p');
      title.className = 'study-contents-title';
      title.textContent = note.title;
      contents.appendChild(title);
      contents.appendChild(box);
      all.remove();
      box.classList.add('all');
      switcher.querySelectorAll('button').forEach(function (button, index) {
        button.addEventListener('click', function () {
          document.body.classList.toggle('study-library', index === 1);
          switcher.querySelectorAll('button').forEach(function (b) { b.setAttribute('aria-pressed', String(b === button)); });
          el.rail.scrollTop = 0;
        });
      });
      el.topics.before(switcher, contents);
      el.rail.scrollTop = 0;
    }
  }

  function toggleRailSections() {
    var box = el.rail.querySelector('.rail-sections');
    if (!box) return false;
    box.hidden = !box.hidden;
    return true;
  }

  function updateRailSections(active) {
    var box = el.rail.querySelector('.rail-sections');
    if (!box || !active) return;
    var parent = outlineParent(active);
    var current = null;
    box.querySelectorAll('.rail-sec').forEach(function (a) {
      var id = a.dataset.outlineTarget;
      a.classList.toggle('on', id === parent.id || id === active.id);
      if (id === parent.id) current = a.parentNode;
    });
    var groups = Array.prototype.slice.call(box.querySelectorAll('.rail-sec-group'));
    var at = groups.indexOf(current);
    var everything = box.classList.contains('all');
    groups.forEach(function (g, i) {
      var d = Math.abs(i - at);
      g.classList.toggle('current', g === current);
      g.classList.toggle('far', !everything && d === 2);
      g.hidden = !everything && d > 2;
    });
    // Keep the current section in view inside the rail without moving the page.
    var on = box.querySelector('.rail-sec.on:last-of-type') || box.querySelector('.rail-sec.on');
    if (on && !box.hidden && !document.body.classList.contains('study-reader')) {
      var r = on.getBoundingClientRect(), v = el.rail.getBoundingClientRect();
      if (r.top < v.top + 60 || r.bottom > v.bottom - 20) el.rail.scrollTop += r.top - v.top - v.height / 3;
    }
  }

  function outlineLink(note, h, className) {
    var number = (headingText(h).match(/^\d+\.?/) || [''])[0];
    var text = headingText(h).replace(/^\d+\.\s*/, '');
    return '<button type="button" class="' + className + '" data-outline-target="' + h.id + '">' +
      (number ? '<span class="outline-num">' + escapeHtml(number.replace('.', '')) + '</span>' : '') +
      '<span>' + escapeHtml(text) + '</span></button>';
  }

  function outlineParent(active) {
    if (active.tagName !== 'H3') return active;
    for (var i = state.headings.indexOf(active) - 1; i >= 0; i--) {
      if (state.headings[i].tagName !== 'H3') return state.headings[i];
    }
    return active;
  }

  function updateOutlineCompact(active) {
    var compact = el.outline.querySelector('.outline-compact');
    if (!compact || !active || !state.current) return;
    var parent = outlineParent(active);
    var sections = state.headings.filter(function (h) { return h.tagName !== 'H3'; });
    var center = sections.indexOf(parent);
    var nearby = sections.slice(Math.max(0, center - 2), Math.min(sections.length, center + 3));
    compact.innerHTML = '<div class="outline-wheel" aria-label="Nearby sections">' + nearby.map(function (h) {
      var distance = sections.indexOf(h) - center;
      var depth = Math.abs(distance) === 2 ? 'far' : 'near';
      var direction = distance < 0 ? 'before' : 'after';
      if (!distance) {
        var sub = active === parent ? '' : '<span class="outline-wheel-sub">' + escapeHtml(headingText(active)) + '</span>';
        return '<button type="button" class="outline-wheel-item current" title="Open all sections" aria-label="Open all sections">' +
          '<span class="outline-wheel-kicker">On this page</span>' +
          '<span class="outline-wheel-title">' + escapeHtml(headingText(parent)) + '</span>' + sub +
          '<span class="outline-progress"><i></i><span></span></span></button>';
      }
      return outlineLink(state.current, h, 'outline-wheel-item ' + direction + ' ' + depth);
    }).join('') + '</div>';
    compact.querySelector('.outline-wheel-item.current').addEventListener('click', openOutlineAll);
    compact.querySelectorAll('[data-outline-target]').forEach(function (item) {
      item.addEventListener('click', function () {
        var target = document.getElementById(item.dataset.outlineTarget);
        if (target) reveal(target);
        history.replaceState(null, '', '#/' + state.current.id + '::' + item.dataset.outlineTarget);
      });
    });
    el.outline.querySelectorAll('.outline-full-item').forEach(function (item) {
      item.classList.toggle('on', item.dataset.outlineTarget === parent.id || item.dataset.outlineTarget === active.id);
    });
    updateOutlineProgress();
  }

  function updateOutlineProgress() {
    var progress = el.outline.querySelector('.outline-progress > span');
    if (!progress) return;
    var max = Math.max(1, el.pane.scrollHeight - el.pane.clientHeight);
    progress.textContent = Math.round(el.pane.scrollTop / max * 100) + '% read';
  }

  function openOutlineAll() {
    var full = el.outline.querySelector('.outline-full');
    if (!full) return;
    full.hidden = false;
    el.outline.classList.add('all-open');
    full.querySelector('.outline-close').focus();
  }

  function closeOutlineAll() {
    var full = el.outline.querySelector('.outline-full');
    if (!full || full.hidden) return;
    full.hidden = true;
    el.outline.classList.remove('all-open');
    var trigger = el.outline.querySelector('.outline-wheel-item.current');
    if (trigger) trigger.focus();
  }

  /* Each h2 folds: a click on the heading hides its nodes up to the next h2
     or h1. Folds are remembered per note. */
  function setupFolds(note) {
    var saved = {};
    var storedFolds = recall(LS.folds + note.id, null);
    (storedFolds || '').split(',').forEach(function (id) { if (id) saved[id] = true; });
    var cur = null;
    Array.prototype.forEach.call(el.doc.children, function (node) {
      if (node.tagName === 'H1') { cur = null; return; }
      if (node.tagName === 'H2' && node.id) {
        cur = node;
        cur._fold = [];
        cur.classList.add('foldable');
        var btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'fold-btn';
        btn.setAttribute('aria-label', 'Fold or unfold this section');
        cur.appendChild(btn);
        return;
      }
      if (cur && !node.classList.contains('doc-head')) { cur._fold.push(node); node._foldOwner = cur; }
    });
    foldHeads().forEach(function (h) {
      var words = h._fold.reduce(function (sum, n) { return sum + (n.textContent.match(/\S+/g) || []).length; }, 0);
      h.dataset.foldInfo = Math.max(1, Math.round(words / 230)) + ' min';
      var review = note.topic === 'system-design' && /^\d*\.?\s*Interview Positioning$/i.test(headingText(h).trim());
      if (review) h.classList.add('study-review-heading');
      setFold(h, storedFolds === null && review ? true : !!saved[h.id]);
    });
  }

  function foldHeads() {
    return Array.prototype.slice.call(el.doc.querySelectorAll(':scope > h2.foldable'));
  }

  function setFold(h, on) {
    h.classList.toggle('folded', on);
    h.querySelector('.fold-btn').setAttribute('aria-expanded', on ? 'false' : 'true');
    h._fold.forEach(function (n) { n.classList.toggle('fold-hidden', on); });
  }

  function saveFolds() {
    if (!state.current) return;
    store(LS.folds + state.current.id, foldHeads()
      .filter(function (h) { return h.classList.contains('folded'); })
      .map(function (h) { return h.id; }).join(','));
  }

  // Section content appears immediately so reading position stays predictable.
  function toggleFold(h) {
    setFold(h, !h.classList.contains('folded'));
    saveFolds();
    markSpy.last = null;
    markSpy();
  }

  // Fold every section, or unfold them all when every one is already folded.
  function toggleAllFolds() {
    var heads = foldHeads();
    if (!heads.length) return;
    var fold = heads.some(function (h) { return !h.classList.contains('folded'); });
    heads.forEach(function (h) { setFold(h, fold); });
    saveFolds();
    markSpy.last = null;
    markSpy();
    toast(fold ? 'All sections folded' : 'All sections unfolded');
  }

  // A contents jump lands directly at its heading. A brief tint confirms it.
  function glideTo(node, block) {
    var pane = el.pane, pr = pane.getBoundingClientRect(), r = node.getBoundingClientRect();
    var margin = parseFloat(getComputedStyle(node).scrollMarginTop) || 0;
    var target = block === 'center'
      ? pane.scrollTop + r.top - pr.top - (pr.height - r.height) / 2
      : pane.scrollTop + r.top - pr.top - margin;
    target = Math.max(0, Math.min(target, pane.scrollHeight - pane.clientHeight));
    pane.scrollTo({ top: target, behavior: 'instant' });
    arrive(node);
  }

  function arrive(node) {
    if (!/^H[1-4]$/.test(node.tagName) || !motionOK()) return;
    node.classList.remove('arrive');
    void node.offsetWidth;
    node.classList.add('arrive');
    setTimeout(function () { node.classList.remove('arrive'); }, 750);
  }

  // Unfold the section that holds a node, then scroll to the node.
  function reveal(node, block, instant) {
    if (node._fold && node.classList.contains('folded')) {
      setFold(node, false);
      saveFolds();
    }
    var top = node;
    while (top.parentNode && top.parentNode !== el.doc) top = top.parentNode;
    if (top._foldOwner && top._foldOwner.classList.contains('folded')) {
      setFold(top._foldOwner, false);
      saveFolds();
    }
    // A case in a closed panel: open the panel, and show its case list.
    var panel = node.closest && node.closest('.rc-case-panel');
    if (panel) {
      if (panel.hidden) panel.parentNode._showCase(+panel.dataset.i);
      if (node.parentNode === panel && node.tagName === 'H3') node = panel.parentNode;
    }
    var box = node.closest && node.closest('details.rc-transitions');
    if (box) box.open = true;
    glideTo(node, block, instant);
  }

  // Reading time per h2 section, from the words between one h2 and the next.
  function sectionMinutes() {
    var out = {}, current = null, words = 0;
    function close() { if (current) out[current] = Math.round(words / 230); }
    Array.prototype.forEach.call(el.doc.children, function (node) {
      if (node.tagName === 'H1') { close(); current = null; return; }
      if (node.tagName === 'H2') { close(); current = node.id; words = 0; return; }
      if (current) words += (node.textContent.match(/\S+/g) || []).length;
    });
    close();
    return out;
  }

  /* The active section is whichever heading last crossed the reading line. */
  function markSpy() {
    var heads = state.headings;
    if (!heads.length) return;

    var line = Math.max(150, window.innerHeight * 0.3);  // the heading you are reading, not the one you just passed
    var active = null;
    for (var i = 0; i < heads.length; i++) {
      if (heads[i].closest('.fold-hidden')) continue;
      if (heads[i].getBoundingClientRect().top <= line) active = heads[i];
      else break;
    }
    if (!active) active = heads[0];
    var started = active.getBoundingClientRect().top <= line;
    if (markSpy.last === active && markSpy.started === started) return;
    markSpy.last = active;
    markSpy.started = started;

    var crumbSec = el.crumb.querySelector('.crumb-sec');
    if (crumbSec) crumbSec.textContent = started ? headingText(active) : '';

    updateOutlineCompact(active);
    updateRailSections(active);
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

  /* The reading position is the first block in view and the pixels scrolled
     into it. A plain scrollTop drifts on reload, because diagrams draw after
     the restore and change the height above it. */
  function readingSpot() {
    var top = el.pane.getBoundingClientRect().top;
    var kids = el.doc.children;
    for (var i = 0; i < kids.length; i++) {
      var r = kids[i].getBoundingClientRect();
      if (r.height && r.bottom > top) return i + ':' + Math.round(top - r.top);
    }
    return '';
  }

  /* Scroll back to the saved block, and hold it there while diagrams and
     images change the layout. The first scroll, click, or key by the reader
     releases it. */
  function restoreSpot(id) {
    var spot = recall(LS.spot + id, '').split(':');
    var node = spot[0] !== '' ? el.doc.children[+spot[0]] : null;
    var offset = +spot[1] || 0;
    function pin() {
      if (node && node.getBoundingClientRect().height) {
        el.pane.scrollTop += node.getBoundingClientRect().top - el.pane.getBoundingClientRect().top + offset;
      } else {
        var saved = parseInt(recall(LS.scroll + id, '0'), 10);
        if (saved > 0) el.pane.scrollTo({ top: saved, behavior: 'instant' });
      }
    }
    pin();
    if (!node || typeof ResizeObserver === 'undefined') return;
    var token = state.token;
    var watch = new ResizeObserver(function () { if (token === state.token) pin(); else release(); });
    var events = ['wheel', 'touchstart', 'pointerdown', 'keydown'];
    function release() {
      watch.disconnect();
      events.forEach(function (type) { window.removeEventListener(type, release, true); });
    }
    watch.observe(el.doc);
    events.forEach(function (type) { window.addEventListener(type, release, true); });
    setTimeout(release, 5000);
  }

  function saveScroll() {
    if (!state.current) return;
    store(LS.scroll + state.current.id, String(Math.round(el.pane.scrollTop)));
    store(LS.spot + state.current.id, readingSpot());
    var span = el.pane.scrollHeight - el.pane.clientHeight;
    if (span > 40) {
      store(LS.progress + state.current.id, String(Math.round(Math.min(1, el.pane.scrollTop / span) * 100)));
    }
  }

  function openNote(id, anchor) {
    var note = state.byId[id];
    if (!note) return showMissing(id);

    saveScroll();
    var token = ++state.token;
    state.settling = true;
    state.current = note;
    document.body.classList.remove('code-mode');
    document.body.classList.add('study-reader');
    document.body.classList.remove('study-library');
    closeSymPop();
    store(LS.last, id);
    document.title = note.title + ' · Prep Reader';
    el.crumb.innerHTML = '<b>' + escapeHtml(note.title) + '</b><span class="crumb-sec"></span>';
    el.outline.dataset.topic = note.topic;
    markRailActive(id);

    return fetch('../' + note.path, { cache: 'no-cache' })
      .then(function (r) {
        if (!r.ok) throw new Error(r.status + ' ' + r.statusText);
        return r.text();
      })
      .then(function (text) {
        if (token !== state.token) return; // a newer navigation won
        var host = renderMarkdown(text, note);
        var nodes = Array.prototype.slice.call(host.childNodes);

        el.doc.textContent = '';
        el.doc.dataset.topic = note.topic;
        el.doc.appendChild(articleHead(note));
        el.pane.scrollTop = 0;

        return new Promise(function (resolve) { mount(el.doc, nodes, token, function () {
          if (token !== state.token) return resolve();
          setupFolds(note);
          placeSides();
          wireFigures();
          sizeNotebookTables();
          el.doc.appendChild(notebookNotes(note));
          el.doc.appendChild(finishBar());
          el.doc.appendChild(pager(note));
          paintMarkButtons();
          buildOutline(note);
          drawDiagrams();

          // A reload returns to the reading position, not to the section an
          // outline click left in the hash.
          var reloaded = state.reloadPending && recall(LS.spot + id, '');
          state.reloadPending = false;
          var target = anchor && !reloaded && document.getElementById(anchor);
          if (target) reveal(target, 'start', true);
          else restoreSpot(id);
          setTimeout(function () { if (token === state.token) state.settling = false; }, 500);
          markSpy.last = null;
          sweep();
          collapseTitle();
          resolve();
        }); });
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
      last = LEGACY_NOTE_IDS[last] || last;
      var id = last && (state.byId[last] || state.labById[last]) ? last : state.order[0];
      return go(id);
    }
    if (LEGACY_NOTE_IDS[target.id]) {
      return go(LEGACY_NOTE_IDS[target.id], target.anchor);
    }
    if (state.labById[target.id]) return openLab(target.id, target.anchor);
    if (state.current && state.current.id === target.id && target.anchor) {
      var node = document.getElementById(target.anchor);
      if (node) { reveal(node); return; }
    }
    transition(function () { return openNote(target.id, target.anchor); });
  }

  /* ───────────────────────── lab code view ─────────────────────────
     A note that links to a folder under labs/ gets a second page: the lab's
     code, with a file tree, line links, a symbol outline, and jump to
     definition. Files are fetched from the repo at runtime, like notes. */

  var LAB_LANG = { go: 'go', md: 'markdown', json: 'json', yaml: 'yaml', yml: 'yaml',
                   sh: 'bash', sql: 'sql', proto: 'protobuf', py: 'python',
                   js: 'javascript', ts: 'typescript', mod: 'go' };
  var KIND_MARK = { type: 'T', func: 'ƒ', method: 'm', const: 'c', var: 'v' };

  function labForPath(repoPath) {
    for (var i = 0; i < state.labs.length; i++) {
      var dir = state.labs[i].dir;
      if (repoPath === dir || repoPath.indexOf(dir + '/') === 0) return state.labs[i];
    }
    return null;
  }

  // "group.go:42" → { file: 'group.go', line: 42 }; no anchor → the overview.
  function parseLabAnchor(anchor) {
    if (!anchor) return { file: null, line: 0 };
    var hit = anchor.match(/^(.*?)(?::(\d+))?$/);
    return { file: hit[1] || null, line: hit[2] ? parseInt(hit[2], 10) : 0 };
  }

  function labLang(path) {
    var ext = path.split('.').pop().toLowerCase();
    return LAB_LANG[ext] || null;
  }

  /* Versions of one file, declared in the lab's .reader.json (build-reader.py).
     cache.go and nongeneric/cache.go become one entry in the file list, with a
     tab for each version in the file bar. */
  function variantDir(lab, path) {
    var hit = (lab.variants || []).filter(function (v) { return v.dir && path.indexOf(v.dir + '/') === 0; })[0];
    return hit ? hit.dir : '';
  }

  function indexVariants(lab) {
    lab.versions = {};  // path → [{ label, path }], for a file with more than one version
    lab.primary = {};   // path → the version that the file list shows
    if (!lab.variants || lab.variants.length < 2) return;
    var groups = {};
    lab.files.forEach(function (f) {
      var d = variantDir(lab, f.path);
      var key = d ? f.path.slice(d.length + 1) : f.path;
      (groups[key] = groups[key] || {})[d] = f.path;
    });
    Object.keys(groups).forEach(function (key) {
      var tabs = lab.variants
        .filter(function (v) { return groups[key][v.dir] !== undefined; })
        .map(function (v) { return { label: v.label, path: groups[key][v.dir] }; });
      if (tabs.length < 2) return;
      tabs.forEach(function (t) { lab.versions[t.path] = tabs; lab.primary[t.path] = tabs[0].path; });
    });
  }

  // Both versions declare the same names. Prefer definitions in the open file's version.
  function sameVersion(lab, pool, path) {
    if (!lab.variants || !lab.variants.length || !path) return pool;
    var d = variantDir(lab, path);
    var near = pool.filter(function (s) { return variantDir(lab, s.file) === d; });
    return near.length ? near : pool;
  }

  function openLab(id, anchor) {
    var lab = state.labById[id];
    var target = parseLabAnchor(anchor);

    // Same lab already on screen: only switch the file or the line.
    if (state.current === lab && el.doc.querySelector('.lab') && lab.texts) {
      return showLabFile(lab, target);
    }

    saveScroll();
    var token = ++state.token;
    state.current = lab;
    state.headings = [];
    store(LS.last, id);
    document.title = lab.title + ' · Prep Reader';
    el.crumb.innerHTML = '<b>' + escapeHtml(lab.title) + '</b><span class="crumb-sec"></span>';
    document.body.classList.add('code-mode');
    document.body.classList.remove('study-reader', 'study-library');
    el.outline.classList.remove('note-outline');
    el.doc.textContent = '';
    el.doc.dataset.topic = lab.topic;
    el.outline.dataset.topic = lab.topic;
    el.outline.textContent = '';
    markRailActive(id);

    el.doc.appendChild(labHead(lab));
    var wrap = document.createElement('div');
    wrap.className = 'lab';
    wrap.innerHTML = '<nav class="lab-tree" aria-label="Files"></nav>' +
      '<section class="lab-main"><p class="lab-loading">Reading ' + lab.files.length + ' files…</p></section>';
    el.doc.appendChild(wrap);
    el.pane.scrollTop = 0;

    Promise.all(lab.files.map(function (f) {
      return fetch('../' + lab.dir + '/' + f.path, { cache: 'no-cache' })
        .then(function (r) {
          if (!r.ok) throw new Error(f.path + ': ' + r.status + ' ' + r.statusText);
          return r.text();
        });
    })).then(function (texts) {
      if (token !== state.token) return;
      lab.texts = {};
      lab.files.forEach(function (f, i) { lab.texts[f.path] = texts[i]; });
      indexLab(lab);
      indexVariants(lab);
      paintTree(lab, wrap.querySelector('.lab-tree'));
      wireCode(lab, wrap.querySelector('.lab-main'));
      showLabFile(lab, target);
    }).catch(function (err) {
      if (token !== state.token) return;
      wrap.querySelector('.lab-main').innerHTML = '<div class="notice"><h2>Could not read the lab</h2>' +
        '<p>' + escapeHtml(String(err.message)) + '</p></div>';
    });
  }

  function labHead(lab) {
    var head = document.createElement('header');
    head.className = 'doc-head';
    var note = state.byId[lab.note];
    head.innerHTML =
      '<a class="back" href="#/' + lab.note + '">← ' + escapeHtml(note ? (note.railTitle || note.title) : 'Design') + '</a>' +
      '<p class="kicker">' + escapeHtml(lab.topicLabel) + ' · Lab</p>' +
      '<h1>' + escapeHtml(lab.title) + '</h1>';
    return head;
  }

  function copyText(text) {
    if (navigator.clipboard && navigator.clipboard.writeText) return navigator.clipboard.writeText(text);
    var ta = document.createElement('textarea');
    ta.value = text;
    document.body.appendChild(ta);
    ta.select();
    try { document.execCommand('copy'); } catch (e) {}
    ta.remove();
    return Promise.resolve();
  }

  /* Definitions by name, with their doc comment and signature, for jump to
     definition, hover cards and references. */
  function indexLab(lab) {
    lab.defs = {};
    lab.symbols.forEach(function (s) {
      var lines = lab.texts[s.file].split('\n');
      var doc = [];
      for (var i = s.line - 2; i >= 0 && /^\s*\/\//.test(lines[i]); i--) {
        doc.unshift(lines[i].replace(/^\s*\/\/\s?/, ''));
      }
      s.doc = doc.join(' ');
      s.sig = lines[s.line - 1].trim().replace(/\s*\{\s*$/, '');
      (lab.defs[s.name] = lab.defs[s.name] || []).push(s);
    });
  }

  function paintTree(lab, nav) {
    function item(f) {
      var tabs = lab.versions[f.path];
      var mark = tabs ? '<i class="vm" title="Tabs: ' + escapeHtml(tabs.map(function (t) { return t.label; }).join(', ')) +
        '">⇄</i>' : '';
      return '<a class="lab-file" href="#/' + lab.id + '::' + f.path + '" data-path="' + escapeHtml(f.path) + '">' +
        '<span class="nm">' + escapeHtml(f.path) + '</span>' +
        '<span class="n">' + mark + f.lines + '</span></a>';
    }
    // A file with versions is listed once; the others open from its tabs.
    var listed = lab.files.filter(function (f) { return !lab.primary[f.path] || lab.primary[f.path] === f.path; });
    var source = listed.filter(function (f) { return !f.test; });
    var tests = listed.filter(function (f) { return f.test; });
    nav.innerHTML =
      '<a class="lab-file overview" href="#/' + lab.id + '" data-path=""><span class="nm">Overview</span></a>' +
      '<p class="rail-label">Source</p>' + source.map(item).join('') +
      (tests.length ? '<p class="rail-label">Tests</p>' + tests.map(item).join('') : '');
  }

  function showLabFile(lab, target) {
    var main = el.doc.querySelector('.lab-main');
    if (!main) return;
    closeSymPop();
    var file = target.file && lab.texts[target.file] !== undefined ? target.file : null;
    var listed = file ? (lab.primary[file] || file) : '';

    el.doc.querySelectorAll('.lab-file').forEach(function (a) {
      a.classList.toggle('on', a.dataset.path === listed);
    });
    var sec = el.crumb.querySelector('.crumb-sec');
    if (sec) sec.textContent = file || 'Overview';

    if (!file) {
      main.dataset.file = '';
      paintOverview(lab, main);
      labOutline(lab, null);
      return;
    }
    // A switch to another version of the same file keeps the scroll position.
    var prev = main.dataset.file;
    var sibling = !!prev && prev !== file && !!lab.primary[file] && lab.primary[prev] === lab.primary[file];
    var top = el.pane.scrollTop;
    if (prev !== file) {
      main.dataset.file = file;
      paintFile(lab, file, main);
      labOutline(lab, file);
    }
    if (sibling && !target.line) {
      markLine(main, 0, false);
      el.pane.scrollTop = top;
      return;
    }
    markLine(main, target.line, true);
  }

  function paintOverview(lab, main) {
    var types = function (path) {
      return lab.symbols.filter(function (s) { return s.file === path && s.kind === 'type'; });
    };
    // Go files when the lab has them; otherwise every file. One card for a file with versions.
    var listed = lab.files.filter(function (f) { return !lab.primary[f.path] || lab.primary[f.path] === f.path; });
    var goFiles = listed.filter(function (f) { return /\.go$/.test(f.path); });
    var cards = (goFiles.length ? goFiles : listed).map(function (f) {
      var t = types(f.path);
      var tabs = lab.versions[f.path];
      return '<a class="lab-card' + (f.test ? ' test' : '') + '" href="#/' + lab.id + '::' + f.path + '">' +
        '<span class="top"><b>' + escapeHtml(f.path) + '</b><span>' + f.lines + ' lines</span></span>' +
        (tabs ? '<span class="vers">' + tabs.map(function (v) { return '<i>' + escapeHtml(v.label) + '</i>'; }).join('') + '</span>' : '') +
        (f.summary ? '<span class="sum">' + escapeHtml(f.summary) + '</span>' : '') +
        (t.length ? '<span class="types">' + t.map(function (s) {
          return '<code>' + escapeHtml(s.name) + '</code>';
        }).join('') + '</span>' : '') +
        '</a>';
    }).join('');
    main.innerHTML =
      '<p class="lab-intro">Each card is one file: its first doc comment and the types it declares. ' +
      'Open a file, then click a name to jump to its definition. Click a definition to list its uses.</p>' +
      '<div class="lab-cards">' + cards + '</div>';
  }

  function paintFile(lab, path, main) {
    var meta = lab.files.filter(function (f) { return f.path === path; })[0];
    var text = lab.texts[path].replace(/\n$/, '');
    var lang = labLang(path);
    var html = lang && hljs.getLanguage(lang)
      ? hljs.highlight(text, { language: lang, ignoreIllegals: true }).value
      : escapeHtml(text);
    var rows = splitHtmlLines(html).map(function (line, i) {
      return '<span class="row" data-n="' + (i + 1) + '"><a class="ln" href="#/' + lab.id + '::' +
        path + ':' + (i + 1) + '">' + (i + 1) + '</a><span class="lc">' + line + '</span></span>';
    }).join('');

    var tabs = lab.versions[path];
    var vers = tabs ? '<nav class="lab-vers" aria-label="Versions of this file">' + tabs.map(function (t) {
      return '<a' + (t.path === path ? ' class="on" aria-current="page"' : '') + ' href="#/' + lab.id + '::' + t.path +
        '" title="' + escapeHtml(t.path) + '">' + escapeHtml(t.label) + '</a>';
    }).join('') + '</nav>' : '';

    main.innerHTML =
      '<div class="lab-bar">' + vers + '<b>' + escapeHtml(path) + '</b>' +
        (meta.test ? '<span class="tag">test</span>' : '') +
        '<span class="n">' + meta.lines + ' lines</span>' +
        '<button class="tool icon-tool copy-file" title="Copy the file" aria-label="Copy the file">' + COPY_ICON + '</button>' +
        '<a class="tool" href="../' + lab.dir + '/' + path + '" target="_blank" rel="noopener">Raw</a></div>' +
      '<pre class="lab-pre"><code class="hljs">' + rows + '</code></pre>';

    main.querySelector('.copy-file').addEventListener('click', function () {
      copyText(lab.texts[path]).then(function () { toast('Copied ' + path); });
    });
    if (/\.go$/.test(path)) linkSymbols(lab, path, main.querySelector('code'));
  }

  /* hljs spans can cross line breaks (block comments, raw strings). Close the
     open spans at each break and reopen them on the next line. */
  function splitHtmlLines(html) {
    var lines = [], cur = '', stack = [];
    html.split(/(<span[^>]*>|<\/span>|\n)/).forEach(function (tok) {
      if (tok === '\n') {
        lines.push(cur + stack.map(function () { return '</span>'; }).join(''));
        cur = stack.join('');
      } else if (tok.indexOf('<span') === 0) {
        stack.push(tok); cur += tok;
      } else if (tok === '</span>') {
        stack.pop(); cur += tok;
      } else {
        cur += tok;
      }
    });
    lines.push(cur);
    return lines;
  }

  /* Wrap every name that the package declares. A method name links only
     after a dot, so a local `Add` variable does not. */
  function linkSymbols(lab, path, code) {
    var walker = document.createTreeWalker(code, NodeFilter.SHOW_TEXT);
    var nodes = [];
    while (walker.nextNode()) nodes.push(walker.currentNode);
    nodes.forEach(function (node) {
      var parent = node.parentNode;
      if (parent.closest('.hljs-comment, .hljs-string, .ln')) return;
      var text = node.nodeValue, re = /[A-Za-z_]\w*/g, m, last = 0, frag = null;
      while ((m = re.exec(text))) {
        var defs = lab.defs[m[0]];
        if (!defs) continue;
        var row = parent.closest('.row');
        var lineNo = row ? parseInt(row.dataset.n, 10) : 0;
        var here = defs.filter(function (d) { return d.file === path && d.line === lineNo; });
        var dotted = here.length ? here[0].kind === 'method'
          : m.index > 0 && text.charAt(m.index - 1) === '.';
        var pool = defs.filter(function (d) { return (d.kind === 'method') === dotted; });
        if (!pool.length) continue;
        var isDef = here.length > 0;
        frag = frag || document.createDocumentFragment();
        frag.appendChild(document.createTextNode(text.slice(last, m.index)));
        var span = document.createElement('span');
        span.className = 'sym' + (isDef ? ' def' : '');
        span.dataset.name = m[0];
        span.dataset.method = dotted ? '1' : '';
        span.tabIndex = 0;
        span.textContent = m[0];
        frag.appendChild(span);
        last = m.index + m[0].length;
      }
      if (!frag) return;
      frag.appendChild(document.createTextNode(text.slice(last)));
      parent.replaceChild(frag, node);
    });
  }

  function symPool(lab, span) {
    var dotted = span.dataset.method === '1';
    return (lab.defs[span.dataset.name] || []).filter(function (d) { return (d.kind === 'method') === dotted; });
  }

  // `from` is the open file; with versions, only files of its version count as uses.
  function references(lab, name, method, from) {
    var re = new RegExp((method ? '\\.' : '\\b') + name + '\\b');
    var out = [];
    var scoped = lab.variants && lab.variants.length && from;
    lab.files.forEach(function (f) {
      if (!/\.go$/.test(f.path)) return;
      if (scoped && variantDir(lab, f.path) !== variantDir(lab, from)) return;
      lab.texts[f.path].split('\n').forEach(function (line, i) {
        var bare = line.replace(/\/\/.*$/, '');
        if (!re.test(bare)) return;
        var isDef = (lab.defs[name] || []).some(function (d) { return d.file === f.path && d.line === i + 1; });
        if (!isDef) out.push({ file: f.path, line: i + 1, text: line.trim() });
      });
    });
    return out;
  }

  /* One delegated handler set per code pane: click a name to jump, click a
     definition to list uses, hover a name to read its doc comment. */
  function wireCode(lab, main) {
    var hoverTimer = null;

    main.addEventListener('click', function (event) {
      var ln = event.target.closest('.ln');
      if (ln) {
        event.preventDefault();
        history.replaceState(null, '', ln.getAttribute('href'));
        markLine(main, parseInt(ln.textContent, 10), false);
        return;
      }
      var span = event.target.closest('.sym');
      if (!span) return;
      clearTimeout(hoverTimer);
      var pool = sameVersion(lab, symPool(lab, span), main.dataset.file);
      if (span.classList.contains('def')) {
        var method = pool[0].kind === 'method';
        var refs = references(lab, span.dataset.name, method, main.dataset.file);
        // Uses are found by name, so say so when two types declare the same method.
        var shared = pool.length > 1 ? ' (any of ' + pool.map(function (d) { return d.recv || d.file; }).join(', ') + ')' : '';
        openSymPop(span, lab, (refs.length ? refs.length + ' use' + (refs.length > 1 ? 's' : '') : 'No uses') +
          ' of ' + (method ? '.' : '') + span.dataset.name + shared, refs);
      } else if (pool.length === 1) {
        go(lab.id, pool[0].file + ':' + pool[0].line);
      } else {
        openSymPop(span, lab, pool.length + ' definitions of ' + span.dataset.name, pool.map(function (d) {
          return { file: d.file, line: d.line, text: d.sig };
        }));
      }
    });

    main.addEventListener('keydown', function (event) {
      if (event.key === 'Enter' && event.target.classList.contains('sym')) event.target.click();
    });

    main.addEventListener('mouseover', function (event) {
      var span = event.target.closest('.sym');
      if (!span || symPop.pinned) return;
      clearTimeout(hoverTimer);
      hoverTimer = setTimeout(function () { openSymCard(span, sameVersion(lab, symPool(lab, span), main.dataset.file)); }, 260);
    });
    main.addEventListener('mouseout', function (event) {
      if (!event.target.closest('.sym')) return;
      clearTimeout(hoverTimer);
      if (!symPop.pinned) closeSymPop();
    });
  }

  function markLine(main, n, scroll) {
    main.querySelectorAll('.row.hit').forEach(function (r) { r.classList.remove('hit'); });
    if (!n) { if (scroll) el.pane.scrollTop = 0; return; }
    var row = main.querySelector('.row[data-n="' + n + '"]');
    if (!row) return;
    row.classList.add('hit');
    if (scroll) row.scrollIntoView({ block: 'center' });
    el.outline.querySelectorAll('li').forEach(function (li) {
      li.classList.toggle('on', parseInt(li.dataset.line, 10) === n);
    });
  }

  /* The outline lists the symbols of the open file in source order, methods
     indented under their type. On the overview it lists every type. */
  function labOutline(lab, path) {
    var syms = lab.symbols.filter(function (s) { return path ? s.file === path : s.kind === 'type'; });
    var html = '<p class="rail-label">' + (path ? 'In this file' : 'Types') + '</p>';
    if (syms.length) {
      html += '<ol>' + syms.map(function (s) {
        var label = s.recv && !path ? s.recv + '.' + s.name : s.name;
        return '<li class="' + (s.kind === 'method' ? 'h3' : 'h2') + '" data-line="' + (path ? s.line : 0) + '">' +
          '<a href="#/' + lab.id + '::' + s.file + ':' + s.line + '">' +
          '<span><i class="kind k-' + s.kind + '">' + KIND_MARK[s.kind] + '</i>' + escapeHtml(label) + '</span>' +
          (path ? '' : '<span class="min">' + escapeHtml(s.file) + '</span>') + '</a></li>';
      }).join('') + '</ol>';
    } else {
      html += '<p class="stat" style="border:0;margin:0;padding-left:4px">No declarations.</p>';
    }
    var count = function (k) { return lab.symbols.filter(function (s) { return s.kind === k; }).length; };
    html += '<div class="stat">' +
      '<div><b>' + count('type') + '</b> types</div>' +
      '<div><b>' + count('func') + '</b> funcs · <b>' + count('method') + '</b> methods</div>' +
      '<div><b>' + lab.lines.toLocaleString() + '</b> lines</div></div>';
    el.outline.innerHTML = html;
  }

  /* ── symbol popover: a hover card, or a pinned list after a click ── */

  var symPop = { node: null, pinned: false };

  function popNode() {
    if (!symPop.node) {
      symPop.node = document.createElement('div');
      symPop.node.className = 'sym-pop';
      symPop.node.hidden = true;
      document.body.appendChild(symPop.node);
      document.addEventListener('mousedown', function (event) {
        if (symPop.pinned && !symPop.node.contains(event.target) && !event.target.closest('.sym')) closeSymPop();
      });
      el.pane.addEventListener('scroll', function () { if (!symPop.pinned) closeSymPop(); }, { passive: true });
    }
    return symPop.node;
  }

  function placePop(node, anchor) {
    var box = anchor.getBoundingClientRect();
    node.hidden = false;
    var w = node.offsetWidth, h = node.offsetHeight;
    var left = Math.max(8, Math.min(box.left, window.innerWidth - w - 8));
    var top = box.bottom + 6;
    if (top + h > window.innerHeight - 8) top = Math.max(8, box.top - h - 6);
    node.style.left = left + 'px';
    node.style.top = top + 'px';
  }

  function openSymCard(span, pool) {
    if (!pool.length) return;
    var node = popNode();
    node.classList.remove('pinned');
    node.innerHTML = pool.slice(0, 3).map(function (d) {
      return '<div class="card"><code class="sig">' + escapeHtml(d.sig) + '</code>' +
        (d.doc ? '<p>' + escapeHtml(d.doc) + '</p>' : '') +
        '<span class="where">' + escapeHtml(d.file) + ':' + d.line + '</span></div>';
    }).join('') + (pool.length > 3 ? '<span class="where">+' + (pool.length - 3) + ' more</span>' : '');
    placePop(node, span);
  }

  function openSymPop(span, lab, title, items) {
    var node = popNode();
    symPop.pinned = true;
    node.classList.add('pinned');
    node.innerHTML = '<p class="ttl">' + escapeHtml(title) + '</p>' + items.slice(0, 40).map(function (r) {
      return '<a href="#/' + lab.id + '::' + r.file + ':' + r.line + '">' +
        '<span class="where">' + escapeHtml(r.file) + ':' + r.line + '</span>' +
        '<code>' + escapeHtml(r.text) + '</code></a>';
    }).join('');
    node.querySelectorAll('a').forEach(function (a) {
      a.addEventListener('click', function () { closeSymPop(); });
    });
    placePop(node, span);
  }

  function closeSymPop() {
    if (!symPop.node) return;
    symPop.pinned = false;
    symPop.node.hidden = true;
  }

  /* ───────────────────────── progress ───────────────────────── */

  function updateProgress() {
    var span = el.pane.scrollHeight - el.pane.clientHeight;
    var pct = span > 40 ? Math.min(1, el.pane.scrollTop / span) : 0;
    el.progress.style.width = (pct * 100).toFixed(1) + '%';
    updateOutlineProgress();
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
    parkSpot();
  }

  /* Keep the reading position current while you read, rather than only when
     you leave the note. A view transition clears the pane before openNote
     runs, so a save made at that point records the top of the page, and a tab
     closed from outside the browser never fires beforeunload at all.

     Nothing is parked while a note is settling. Opening one resets the pane to
     the top, which fires a scroll event of its own: parking on that would
     overwrite the very position that is about to be restored. */
  var spotTimer = null;
  function parkSpot() {
    if (spotTimer || !state.current || state.settling) return;
    spotTimer = setTimeout(function () { spotTimer = null; saveScroll(); }, 450);
  }

  el.pane.addEventListener('scroll', onScroll, { passive: true });

  /* Show the title in the top bar after the article title leaves view. */
  var titleFrame = 0;
  function collapseTitle() {
    titleFrame = 0;
    var h1 = el.doc.querySelector('.doc-head h1');
    if (!h1) return;
    var top = el.pane.getBoundingClientRect().top, r = h1.getBoundingClientRect();
    h1.style.opacity = '';
    h1.style.transform = '';
    el.topbar.classList.toggle('titled', r.bottom < top + 6);
  }

  el.pane.addEventListener('scroll', function () {
    if (!titleFrame) titleFrame = requestAnimationFrame(collapseTitle);
  }, { passive: true });
  window.addEventListener('resize', onScroll);

  window.addEventListener('beforeunload', saveScroll);
  window.addEventListener('pagehide', saveScroll);
  state.reloadPending = ((performance.getEntriesByType && performance.getEntriesByType('navigation')[0]) || {}).type === 'reload';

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

    var words = query.split(/\s+/);
    var commandHits = COMMANDS.filter(function (c) {
      var hay = (c.title + ' ' + (c.words || '')).toLowerCase();
      return words.every(function (w) { return hay.indexOf(w) > -1; });
    }).slice(0, 5).map(function (c) {
      return { ic: 'cmd', title: c.title, path: c.key ? 'key ' + c.key : '', snippet: null, run: c.run };
    });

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

    var codeHits = [];
    state.labs.forEach(function (lab) {
      if (lab.title.toLowerCase().indexOf(query) > -1) {
        noteHits.push({ id: lab.id, anchor: null, ic: '{ }', title: lab.title, path: lab.topicLabel, snippet: null });
      }
      if (query.length < 2) return;
      lab.symbols.forEach(function (s) {
        if (codeHits.length > 16) return;
        var name = (s.recv ? s.recv + '.' : '') + s.name;
        if (name.toLowerCase().indexOf(query) < 0) return;
        codeHits.push({ id: lab.id, anchor: s.file + ':' + s.line, ic: '{ }',
                        title: name, path: lab.name + ' · ' + s.file, snippet: null });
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
    if (commandHits.length) groups.push({ label: 'Actions', hits: commandHits });
    if (noteHits.length) groups.push({ label: 'Notes', hits: noteHits.slice(0, 12) });
    if (headingHits.length) groups.push({ label: 'Sections', hits: headingHits.slice(0, 12) });
    if (codeHits.length) groups.push({ label: 'Code', hits: codeHits });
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
    if (hit.run) return hit.run();
    go(hit.id, hit.anchor);
  }

  function openPalette() {
    ensureBodies();
    el.keys.hidden = true;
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

  /* ───────────────────────── picture viewer ───────────────────────── */

  var ZOOMS = [1, 1.5, 2, 3, 4];
  var lb = { node: null, base: 0, ratio: 1, step: 0, drag: null, dragged: false, wheelAt: 0 };

  function openLightbox(source) {
    var box = source.getBoundingClientRect();
    var node = source.cloneNode(true);
    var isImg = node.tagName === 'IMG';

    // A full class diagram is not on the page, so it has no box. Use its viewBox.
    var vb = !isImg && source.viewBox && source.viewBox.baseVal;
    lb.ratio = isImg && source.naturalWidth
      ? source.naturalWidth / source.naturalHeight
      : vb && vb.width ? vb.width / vb.height : box.width / box.height || 1;
    lb.base = Math.min(window.innerWidth * 0.92, (window.innerHeight - 90) * lb.ratio);
    if (isImg && source.naturalWidth) lb.base = Math.min(lb.base, source.naturalWidth * 2);

    if (isImg) node.draggable = false;
    else ['style', 'width', 'height'].forEach(function (a) { node.removeAttribute(a); });

    lb.node = node;
    el.lbStage.textContent = '';
    el.lbStage.appendChild(node);
    el.lightbox.hidden = false;
    zoomLightbox(0);
  }

  function closeLightbox() {
    el.lightbox.hidden = true;
    el.lbStage.textContent = '';
    lb.node = null;
  }

  /* Zoom around a point (the click or the cursor), so what you aimed at stays put. */
  function zoomLightbox(step, at) {
    if (!lb.node) return;
    step = Math.max(0, Math.min(ZOOMS.length - 1, step));
    var stage = el.lbStage;
    var r = lb.node.getBoundingClientRect();
    var px = at ? at.clientX : stage.clientWidth / 2;
    var py = at ? at.clientY : stage.clientHeight / 2;
    var fx = r.width ? Math.max(0, Math.min(1, (px - r.left) / r.width)) : 0.5;
    var fy = r.height ? Math.max(0, Math.min(1, (py - r.top) / r.height)) : 0.5;

    lb.step = step;
    var w = lb.base * ZOOMS[step];
    lb.node.style.width = w + 'px';
    if (lb.node instanceof SVGElement) lb.node.style.height = w / lb.ratio + 'px';

    var n = lb.node.getBoundingClientRect();
    stage.scrollLeft += n.left + fx * n.width - px;
    stage.scrollTop += n.top + fy * n.height - py;
    el.lbScale.textContent = Math.round(ZOOMS[step] * 100) + '%';
    el.lightbox.classList.toggle('zoomed', step > 0);
  }

  el.lbStage.addEventListener('pointerdown', function (event) {
    if (event.target === el.lbStage || event.button !== 0) return;
    lb.drag = { x: event.clientX, y: event.clientY,
                left: el.lbStage.scrollLeft, top: el.lbStage.scrollTop, moved: false };
  });
  window.addEventListener('pointermove', function (event) {
    if (!lb.drag) return;
    var dx = event.clientX - lb.drag.x, dy = event.clientY - lb.drag.y;
    if (Math.abs(dx) + Math.abs(dy) > 4) {
      lb.drag.moved = true;
      el.lightbox.classList.add('dragging');
    }
    el.lbStage.scrollLeft = lb.drag.left - dx;
    el.lbStage.scrollTop = lb.drag.top - dy;
  });
  window.addEventListener('pointerup', function () {
    if (!lb.drag) return;
    lb.dragged = lb.drag.moved;
    lb.drag = null;
    el.lightbox.classList.remove('dragging');
  });
  el.lbStage.addEventListener('click', function (event) {
    var dragged = lb.dragged;
    lb.dragged = false;
    if (dragged) return;
    if (event.target === el.lbStage) return closeLightbox();
    zoomLightbox(lb.step ? 0 : 2, event);
  });
  el.lbStage.addEventListener('wheel', function (event) {
    if (!event.ctrlKey && !event.metaKey) return;  // trackpad pinch arrives as ctrl+wheel
    event.preventDefault();
    var now = Date.now();
    if (now - lb.wheelAt < 140) return;
    lb.wheelAt = now;
    zoomLightbox(lb.step + (event.deltaY < 0 ? 1 : -1), event);
  }, { passive: false });
  el.lightbox.querySelector('.lightbox-tools').addEventListener('click', function (event) {
    var b = event.target.closest('button');
    if (!b) return;
    if (b.hasAttribute('data-close')) return closeLightbox();
    var z = parseInt(b.dataset.zoom, 10);
    zoomLightbox(z === 0 ? 0 : lb.step + z);
  });

  /* ───────────────────────── controls ───────────────────────── */

  $('open-palette').addEventListener('click', openPalette);

  function toggleRead() {
    var note = state.current;
    if (!note || note.files) return;
    var on = !readMap()[note.id];
    setRead(note.id, on);
    paintMarkButtons();
    readToast(note, on);
  }

  function stepNote(delta) {
    if (!state.current) return;
    var id = state.current.files ? state.current.note : state.current.id;
    var i = state.order.indexOf(id) + delta;
    if (i < 0 || i >= state.order.length) return;
    go(state.order[i]);
  }

  /* Note changes use the same brief fade in either direction. */
  function transition(update) {
    if (!document.startViewTransition || !motionOK() || document.hidden || !state.current) return update();
    document.startViewTransition(update);
  }

  function randomUnread() {
    var read = readMap();
    var pool = state.order.filter(function (id) {
      return !read[id] && !(state.current && state.current.id === id);
    });
    if (!pool.length) return toast('Every note is marked read');
    go(pool[Math.floor(Math.random() * pool.length)]);
  }

  function noteUrl(id, anchor) {
    return location.origin + location.pathname + '#/' + id + (anchor ? '::' + anchor : '');
  }

  function copyText(text, message) {
    navigator.clipboard.writeText(text).then(
      function () { toast(message); },
      function () { toast('Could not copy the link'); });
  }

  function openKeys() { closePalette(); el.keys.hidden = false; }
  function closeKeys() { el.keys.hidden = true; }
  el.keys.addEventListener('mousedown', function (event) {
    if (event.target === el.keys) closeKeys();
  });

  // Everything here can also be run by name from the ⌘K palette.
  var COMMANDS = [
    { title: 'Toggle recall mode', key: 'r', words: 'hide quiz practice', run: function () { $('t-recall').click(); } },
    { title: 'Toggle focus mode', key: 'f', words: 'rails distraction', run: function () { $('t-focus').click(); } },
    { title: 'Choose a theme', key: 'y', words: 'skin colours palette look style type typography paper marginalia letterpress blueprint cut paste night journal', run: openSkins },
    { title: 'Switch theme', key: 't', words: 'dark light auto', run: function () { $('t-theme').click(); } },
    { title: 'Change reading width', key: 'w', words: 'narrow wide measure', run: function () { $('t-width').click(); } },
    { title: 'Mark this note complete, or undo', key: 'm', words: 'done finished progress read tick', run: toggleRead },
    { title: 'Show or hide the library', key: '\\', words: 'left rail sidebar collapse panel', run: toggleRail },
    { title: 'Show or hide the contents', key: 'o', words: 'right outline sidebar collapse panel', run: toggleOutline },
    { title: 'Fold or unfold all sections', key: 'c', words: 'collapse expand headings', run: toggleAllFolds },
    { title: 'Next note', key: ']', words: 'forward', run: function () { stepNote(1); } },
    { title: 'Previous note', key: '[', words: 'back', run: function () { stepNote(-1); } },
    { title: 'Open a random unread note', key: '', words: 'surprise shuffle', run: randomUnread },
    { title: 'Copy link to this note', key: '', words: 'share url', run: function () {
      if (state.current) copyText(noteUrl(state.current.id), 'Link to “' + state.current.title + '” copied');
    } },
    { title: 'Show keyboard shortcuts', key: '?', words: 'help keys', run: openKeys }
  ];

  el.doc.addEventListener('click', function (event) {
    var more = event.target.closest('.slab-more');
    if (more) {
      more.parentNode.classList.remove('long');
      more.remove();
      return;
    }
    var mark = event.target.closest('.h-anchor');
    if (mark && state.current) {
      event.preventDefault();
      var h = mark.parentNode;
      history.replaceState(null, '', mark.getAttribute('href'));
      glideTo(h);
      return copyText(noteUrl(state.current.id, h.id), 'Link to “' + headingText(h) + '” copied');
    }
    var fold = event.target.closest('h2.foldable');
    if (fold && !event.target.closest('a') && !String(window.getSelection())) return toggleFold(fold);
    if (document.body.classList.contains('recall')) {
      var hidden = event.target.closest('.slab:not(.revealed), tbody tr:not(.revealed), .callout-answer:not(.revealed)');
      if (hidden && !hidden.closest('.mermaid-figure')) {
        event.preventDefault();
        hidden.classList.add('revealed');
        return;
      }
    }
    var img = event.target.closest('.figure img');
    if (img) return openLightbox(img);
    var fig = event.target.closest('.mermaid-figure');
    // In a live class diagram a click on a class or a pattern pins it instead.
    if (fig && event.target.closest('.cd-bar, .cd-info, .mmd-tools, .cd-live g.node')) return;
    var svg = fig && (fig._views ? fullDiagram(fig) : fig.querySelector(':scope > svg'));
    if (svg) openLightbox(svg);
  });

  $('t-recall').addEventListener('click', function () {
    var on = !document.body.classList.contains('recall');
    setRecall(on);
    toast(on ? 'Recall on · click hidden code or table rows to reveal' : 'Recall off');
  });

  $('t-focus').addEventListener('click', function () {
    setFocus(!document.body.classList.contains('focus'));
  });

  // Diagrams are drawn for light or dark, so a change of mode redraws them.
  function setMode(next) {
    applyTheme(next);
    if (!$('skins-veil').hidden) paintSkins();
    if (state.current && el.doc.querySelector('.mermaid-figure')) {
      var at = el.pane.scrollTop;
      openNote(state.current.id);
      setTimeout(function () { el.pane.scrollTo({ top: at, behavior: 'instant' }); }, 60);
    }
  }

  $('t-theme').addEventListener('click', function () {
    var modes = ['auto', 'light', 'dark'];
    setMode(modes[(modes.indexOf(document.documentElement.dataset.themeMode) + 1) % 3]);
  });

  $('t-skins').addEventListener('click', openSkins);
  $('skins-grid').addEventListener('click', function (event) {
    var card = event.target.closest('.skin-card');
    if (card) applySkin(card.dataset.id, card.dataset.shade);
  });
  $('skins-auto').addEventListener('click', function () {
    setMode(document.documentElement.dataset.themeMode === 'auto' ? resolveShade('auto') : 'auto');
  });
  $('skins-veil').addEventListener('mousedown', function (event) {
    if (event.target === $('skins-veil')) closeSkins();
  });

  $('t-width').addEventListener('click', function () {
    var current = recall(LS.width, 'normal');
    var i = WIDTHS.map(function (w) { return w.id; }).indexOf(current);
    applyWidth(WIDTHS[(i + 1) % WIDTHS.length].id);
  });

  function stepFont(delta) {
    var current = parseInt(recall(LS.fs, '19'), 10);
    var i = FONT_SIZES.indexOf(current);
    if (i < 0) i = 2;
    applyFontSize(FONT_SIZES[Math.max(0, Math.min(FONT_SIZES.length - 1, i + delta))]);
  }
  $('t-bigger').addEventListener('click', function () { stepFont(1); });
  $('t-smaller').addEventListener('click', function () { stepFont(-1); });
  $('t-rail').addEventListener('click', toggleRail);
  $('t-outline').addEventListener('click', toggleOutline);
  el.doc.addEventListener('click', function (event) {
    if (event.target.closest('[data-mark]')) return toggleRead();
    var type = event.target.closest('.rc-type');
    if (type) { rcTip(null); rcShowInDiagram(type.dataset.cls); }
  });
  ['mouseover', 'focusin'].forEach(function (kind) {
    el.doc.addEventListener(kind, function (event) {
      var t = event.target.closest && event.target.closest('[data-tip]');
      if (t) rcTip(t);
    });
  });
  ['mouseout', 'focusout'].forEach(function (kind) {
    el.doc.addEventListener(kind, function (event) {
      if (event.target.closest && event.target.closest('[data-tip]')) rcTip(null);
    });
  });
  el.pane.addEventListener('scroll', function () { rcTip(null); }, { passive: true });

  document.addEventListener('keydown', function (event) {
    var typing = /^(INPUT|TEXTAREA)$/.test(event.target.tagName);

    if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
      event.preventDefault();
      return el.veil.hidden ? openPalette() : closePalette();
    }
    if (typing) return;

    if (!el.lightbox.hidden) {
      if (event.key === 'Escape') closeLightbox();
      else if (event.key === '+' || event.key === '=') zoomLightbox(lb.step + 1);
      else if (event.key === '-') zoomLightbox(lb.step - 1);
      else if (event.key === '0') zoomLightbox(0);
      return;
    }

    if (!$('skins-veil').hidden) {
      if (event.key === 'Escape' || event.key === 'y') closeSkins();
      return;
    }

    if (!el.keys.hidden) {
      if (event.key === 'Escape' || event.key === '?') closeKeys();
      return;
    }

    if (event.key === '?') { event.preventDefault(); return openKeys(); }
    if (event.key === '/') { event.preventDefault(); return openPalette(); }
    if (event.key === 'Escape') {
      if (el.outline.classList.contains('all-open')) return closeOutlineAll();
      closeSymPop();
      return closePalette();
    }
    if (event.metaKey || event.ctrlKey || event.altKey) return;

    var key = event.key.toLowerCase();
    if (key === 'f') { event.preventDefault(); setFocus(!document.body.classList.contains('focus')); }
    else if (key === 't') { $('t-theme').click(); }
    else if (key === 'y') { openSkins(); }
    else if (key === 'w') { $('t-width').click(); }
    else if (key === 'r') { $('t-recall').click(); }
    else if (key === 'm') { toggleRead(); }
    else if (key === '\\') { toggleRail(); }
    else if (key === 'o') { toggleOutline(); }
    else if (key === 'c') { toggleAllFolds(); }
    else if (key === '[' || key === ']') { stepNote(key === ']' ? 1 : -1); }
  });

  window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', function () {
    if (document.documentElement.dataset.themeMode === 'auto') applyTheme('auto');
  });

  window.addEventListener('resize', sizeNotebookTables);
  if (window.ResizeObserver) new ResizeObserver(sizeNotebookTables).observe(el.pane);
  window.addEventListener('hashchange', route);

  /* ───────────────────────── boot ───────────────────────── */

  applyTheme(recall(LS.theme, 'auto'));
  // Adopt the chosen design once; later palette choices remain user preferences.
  if (recall('prep.design', '') !== 'lab-notebook-1') {
    store(LS.skin, 'paper');
    store('prep.design', 'lab-notebook-1');
  }
  // applyTheme already pulls in the theme remembered for that appearance.
  applyFontSize(parseInt(recall(LS.fs, '19'), 10));
  applyWidth(recall(LS.width, 'normal'));
  setFocus(recall(LS.focus, '0') === '1');
  setRecall(recall(LS.recall, '0') === '1');
  setPanel('rail', recall(LS.railClosed, '0') === '1');
  setPanel('outline', recall(LS.outlineClosed, '0') === '1');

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
      state.labs = index.labs || [];
      state.labs.forEach(function (l) { state.labById[l.id] = l; });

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
