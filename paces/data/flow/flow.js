/* paces flow player: DOM, state and transport. The document is data
 * (document.json); every word the player says that the document does not is in
 * strings.json. Nothing here knows what kind of routine it is showing.
 *
 * Views: an overview (before the first step), a step, and a done card.
 *
 * THE SEAM: `advance(by)` is the one way the position moves. Manual buttons,
 * keys and swipes call it; timed mode calls it when the clock (stopSeconds)
 * says a stop is over. A mode that advances on an external event (a camera
 * counting repetitions, say) is one more caller of `player.advance()`; nothing
 * else in this file would change. Nothing for that is built here. */
(function () {
  "use strict";
  var C = window.PacesFlowCore;
  var app = document.getElementById("app");
  var COUNT_IN_SECONDS = 5;

  function el(tag, attrs, children) {
    var node = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      if (k === "text") node.textContent = attrs[k];
      else if (k === "class") node.className = attrs[k];
      else if (k.slice(0, 2) === "on") node.addEventListener(k.slice(2), attrs[k]);
      else node.setAttribute(k, attrs[k]);
    });
    (children || []).forEach(function (c) { if (c) node.appendChild(c); });
    return node;
  }

  var SVG_NS = "http://www.w3.org/2000/svg";
  function icon(path, extra) {
    var svg = document.createElementNS(SVG_NS, "svg");
    svg.setAttribute("viewBox", "0 0 24 24"); svg.setAttribute("aria-hidden", "true");
    if (extra) svg.setAttribute("class", extra);
    (Array.isArray(path) ? path : [path]).forEach(function (d) {
      var p = document.createElementNS(SVG_NS, "path"); p.setAttribute("d", d); svg.appendChild(p);
    });
    return svg;
  }
  var ICONS = {
    prev: "M15 5l-7 7 7 7", next: "M9 5l7 7-7 7", play: "M8 5v14l11-7z",
    pause: ["M8 5v14", "M16 5v14"], check: "M5 12l5 5 9-10", list: ["M8 6h12", "M8 12h12", "M8 18h12", "M4 6h.01", "M4 12h.01", "M4 18h.01"],
    close: ["M6 6l12 12", "M18 6L6 18"],
    speaker: ["M4 9v6h4l5 4V5L8 9z", "M16.5 8.5a5 5 0 010 7", "M19 6a8.5 8.5 0 010 12"],
    speakerOff: ["M4 9v6h4l5 4V5L8 9z", "M17 9l5 6", "M22 9l-5 6"],
    sliders: ["M4 7h9", "M17 7h3", "M4 17h3", "M11 17h9", "M15 5v4", "M9 15v4"]
  };

  /* ── the public hook: window.pacesFlow ──────────────────────────────────
   * Scripts on the page read the player's state, listen to it, and may register
   * as a pace source (see docs/flow-player/HOSTS.md). It exists before the
   * player starts, so a script that loads early can register; calls made before
   * the player is ready are kept and applied when it is. */
  var listeners = {}, registered = [], impl = null, sourceCount = 0, homeSpec = null, commandQueue = [];
  /* the transport verbs a host may send; state().commands lists them so a generic input mapper can discover them */
  var COMMANDS = ["play", "pause", "next", "prev", "goto"];
  function send(name, arg) {
    if (COMMANDS.indexOf(name) < 0) return false;
    if (impl) return impl.command(name, arg);
    commandQueue.push([name, arg]); return true;       /* before ready: kept, applied in order when the player is */
  }
  function emit(name, data) {
    (listeners[name] || []).slice().forEach(function (cb) { try { cb(data); } catch (e) { if (window.console) console.error(e); } });
  }
  function off(name, cb) { listeners[name] = (listeners[name] || []).filter(function (f) { return f !== cb; }); }
  var pacesFlow = window.pacesFlow = {
    version: 1,
    state: function () { return impl ? impl.state() : { ready: false }; },
    on: function (name, cb) {
      (listeners[name] = listeners[name] || []).push(cb);
      if (name === "ready" && impl) cb(impl.state());
      return function () { off(name, cb); };
    },
    off: off,
    /* transport: the same handlers as the player's own buttons and keys, so a voice or gesture command behaves
     * exactly like a tap and emits the same "play" and "step" events. Each returns whether it was accepted;
     * a verb that does not apply to the current view (next on the overview) returns false. Sound needs a user
     * gesture on some browsers: a command may start the count silently there until the viewer has pressed once. */
    play: function () { return send("play"); },
    pause: function () { return send("pause"); },
    next: function () { return send("next"); },
    prev: function () { return send("prev"); },
    goto: function (index) { return send("goto", index); },
    command: function (name, arg) { return send(String(name), arg); },
    /* where "back" goes: a host that frames the player (a list of routines) names it,
     * { href, label }; the link opens in the top window. Without it the player shows none. */
    home: function (spec) { homeSpec = spec && spec.href ? { href: String(spec.href), label: String(spec.label || "") } : null; if (impl) impl.home(homeSpec); },
    /* register a pace source: { id, label } -> handle { pace(sample), addSwitch(spec), slot(group), unregister() } */
    registerSource: function (opts) {
      var o = opts || {};
      sourceCount += 1;
      var handle = { id: String(o.id || "source" + sourceCount), label: o.label || null, queue: [], rows: [], active: true,
        pace: function (sample) { if (!handle.active) return; if (impl) impl.pace(handle, sample); else handle.pending = sample; },
        /* before the player is ready the switch is queued and the returned object binds to its row then */
        addSwitch: function (spec) {
          if (!handle.active) return null;
          if (impl) return impl.addSwitch(handle, spec);
          var proxy = { real: null, want: !(spec && spec.checked === false),
            set: function (v) { if (proxy.real) proxy.real.set(v); else proxy.want = !!v; },
            get: function () { return proxy.real ? proxy.real.get() : proxy.want; },
            remove: function () { if (proxy.real) proxy.real.remove(); else proxy.gone = true; } };
          handle.queue.push({ spec: spec, proxy: proxy }); return proxy;
        },
        /* still(true): the followed person stands still, the count, voice and clip wait; still(false): they move, all go on.
         * Held only while "Follow me" is on and a timed run is counting; a pause the viewer pressed is never undone by it. */
        still: function (on) { if (!handle.active) return; if (impl) impl.still(handle, !!on); else handle.pendingStill = !!on; },
        /* the container for a control that is not a switch; null until the player is ready (use on("ready")) */
        slot: function (group) { return impl ? impl.slot(group) : null; },
        unregister: function () {
          if (!handle.active) return;
          handle.active = false;
          registered = registered.filter(function (h) { return h !== handle; });
          if (impl) impl.unmount(handle);
        } };
      registered.push(handle);
      if (impl) impl.mount(handle);
      return handle;
    }
  };

  function loadJson(url, globalKey) {
    return fetch(url).then(function (r) {
      if (!r.ok) throw new Error(r.status);
      return r.json();
    }).catch(function () {
      /* opened from disk: fetch is refused, so fall back to data.js */
      return new Promise(function (resolve, reject) {
        if (window.PACES_FLOW) return resolve(window.PACES_FLOW[globalKey]);
        var s = document.createElement("script");
        s.src = "data.js";
        s.onload = function () { window.PACES_FLOW ? resolve(window.PACES_FLOW[globalKey]) : reject(); };
        s.onerror = reject;
        document.head.appendChild(s);
      });
    });
  }

  /* optional scripts that join the player (named by strings.json "companions", a json list of script urls) */
  function loadCompanions(file) {
    if (!file) return;
    fetch(file).then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); }).then(function (list) {
      (Array.isArray(list) ? list : list.scripts || []).forEach(function (src) {
        var url; try { url = new URL(src, location.href); } catch (e) { return; }
        if (typeof src !== "string" || url.origin !== location.origin) return;      /* same origin only */
        var tag = document.createElement("script"); tag.src = src; tag.async = false;
        tag.onerror = function () { if (window.console) console.warn("companion not loaded: " + src); };
        document.head.appendChild(tag);
      });
    }).catch(function () { /* none: the player is as it was */ });
  }

  Promise.all([loadJson("document.json", "document"), loadJson("strings.json", "strings")])
    .then(function (r) {
      /* the spoken clips, when the folder was rendered with voice: strings.json names the manifest */
      if (!r[1].voiceManifest) return r.concat([null]);
      return loadJson(r[1].voiceManifest, "voice").then(function (m) { return r.concat([m || null]); }, function () { return r.concat([null]); });
    })
    .then(function (r) {
      try { start(r[0], r[1], r[2]); loadCompanions(r[1].companions); }
      catch (e) { app.textContent = "Could not show this document: " + e.message; if (window.console) console.error(e); }
    }, function () {
      /* strings.json is what would say this in the viewer's language, and it
       * is the thing that failed to load: this one line is the fallback. */
      app.textContent = "Could not load document.json and strings.json. Serve this folder (for example: python -m http.server) rather than opening the file directly.";
    });

  function start(doc, S, voiceManifest) {
    document.documentElement.lang = doc.lang || "en";
    document.documentElement.dir = /^(ar|he|fa|ur)(-|$)/i.test(doc.lang || "") ? "rtl" : "ltr";
    document.title = doc.title;
    var stops = C.buildStops(doc);
    var sources = {};
    (doc.sources || []).forEach(function (s) { sources[s.id] = s; });
    var groups = (doc.steps || []).length;
    /* the context line ("round 2 of 3 · step 1 of 4") is reserved on every step
     * only when some step has one, so the layout does not jump; none, no blank line */
    var hasContext = stops.some(function (s) { return s.rounds.length || (s.pos && s.pos.of > 1); });
    var grid = doc.metric && doc.metric.tempoBpm ? doc.metric : null;
    var V = window.PacesFlowVoice;
    var clips = voiceManifest && V ? voiceManifest.clips || {} : {};
    var voiceAvail = Object.keys(clips).length > 0;
    /* the viewer's choices, remembered per routine: three voice layers, mute, clip pace */
    var prefsKey = "paces-flow:" + (doc.id || doc.title);
    var prefs = { counts: true, names: true, cues: true, muted: false, follow: true, followSource: true, previousWindow: C.PREVIOUS_WINDOW_SECONDS };
    try { Object.assign(prefs, JSON.parse(localStorage.getItem(prefsKey) || "{}")); } catch (e) { /* no storage */ }
    function savePrefs() { try { localStorage.setItem(prefsKey, JSON.stringify(prefs)); } catch (e) { /* no storage */ } }
    var wide = window.matchMedia ? window.matchMedia("(min-width: 900px)") : { matches: false };

    var state = { paused: false, view: "overview", i: 0, mode: "manual", playing: false, waiting: false, countIn: 0,
      progress: 0, waited: 0, said: {}, finished: false, lastBeat: -1, lastWhole: -1, lastRep: -1,
      soundOn: true, clickOn: true, keepAwake: "playing", moreOpen: false, sheet: false,
      mediaIndex: {}, totalSeconds: 0, vt: null, announced: {}, leadTotal: 0,
      settings: { bpm: grid ? Number(grid.tempoBpm) : 0, secondsPerRep: 3, secondsPerStep: 30, pace: "rep" } };
    var hash = /s=(\d+)/.exec(location.hash);
    if (hash && Number(hash[1]) < stops.length) { state.i = Number(hash[1]); state.view = "step"; }

    if (!stops.length) { app.textContent = S.empty; return; }
    function fmt(template, values) {
      return template.replace(/\{(\w+)\}/g, function (_, k) { return values[k] === undefined ? "" : values[k]; });
    }
    function mmss(t) { var n = Math.max(0, Math.ceil(t)); return Math.floor(n / 60) + ":" + String(n % 60).padStart(2, "0"); }
    /* the one colour is a fact of the routine: the colour the strings' table gives the load
     * its steps carry (tokens.css --mark); with none, the text colour */
    var mark = C.markOf(doc, S.loadColours);
    if (mark) { document.documentElement.style.setProperty("--mark", mark[0]); document.documentElement.style.setProperty("--on-mark", mark[1]); }

    /* ── skeleton ─────────────────────────────────────────────── */
    var status = el("p", { class: "sr", "aria-live": "polite" });
    var titleEl = el("h1", { text: doc.title });
    var posEl = el("span", { class: "pos" });
    var modeBtn = el("button", { class: "chip modechip", type: "button", onclick: function () { toggleMode(); } });
    var paceBtn = el("button", { class: "chip pacechip", type: "button", "aria-expanded": "false", "aria-label": S.settings, title: S.settings, onclick: function () {
      var open = pace.hasAttribute("hidden"); if (open) pace.removeAttribute("hidden"); else pace.setAttribute("hidden", "");
      paceBtn.setAttribute("aria-expanded", String(open)); } });
    /* pressed = muted: the neutral chip is the normal state, the accent one says "sound is off" */
    var voiceBtn = el("button", { class: "chip voicechip", type: "button", "aria-pressed": "false", onclick: function () {
      prefs.muted = !prefs.muted; savePrefs(); if (prefs.muted) silence(); else replanVoice(); syncVoiceChip(); } });
    var layerBoxes = [];
    function syncVoiceChip() {
      voiceBtn.setAttribute("aria-pressed", String(prefs.muted));
      var label = prefs.muted ? S.voiceOff : S.voice;
      voiceBtn.setAttribute("aria-label", label); voiceBtn.setAttribute("title", label);
      voiceBtn.textContent = ""; voiceBtn.appendChild(icon(prefs.muted ? ICONS.speakerOff : ICONS.speaker));
      layerBoxes.forEach(function (b) { b.disabled = prefs.muted; });      /* muted: the switches wait, as they were */
    }
    paceBtn.appendChild(icon(ICONS.sliders));
    var pace = el("div", { class: "pace", hidden: "" });
    var homeSlot = el("span", { class: "homeslot" });
    function setHome(spec) {
      homeSlot.textContent = "";
      if (!spec) return;
      homeSlot.appendChild(el("a", { class: "home", href: spec.href, target: "_top", "aria-label": spec.label || S.home, title: spec.label || S.home },
        [icon(ICONS.prev), el("span", { class: "homelabel", text: spec.label || S.home })]));
    }
    syncVoiceChip();
    var strip = el("div", { class: "strip", "aria-hidden": "true" });
    var stripBtn = el("button", { class: "stripbtn", type: "button", onclick: function () { openSheet(); } }, [strip]);
    var cellsWide = el("div", { class: "ribbon" });
    var stage = el("main", { class: "stage" });
    var outline = el("nav", { class: "outline", "aria-label": S.allSteps });
    var prev = el("button", { class: "nav", type: "button", "aria-label": S.previous, onclick: function () { pressPrevious(); } }, [icon(ICONS.prev)]);
    var next = el("button", { class: "nav", type: "button", "aria-label": S.next, onclick: function () {
      if (state.i === stops.length - 1) { if (state.playing) { complete(); } else { state.finished = true; state.view = "done"; render(); } }
      else advance(1, true);
    } }, [icon(ICONS.next)]);
    var playBtn = el("button", { class: "play", type: "button", onclick: function () { togglePlay(); } });
    var playLabel = el("span", { class: "playlabel" });
    var beats = el("div", { class: "beats", "aria-hidden": "true" });
    var sheetEl = null;
    var bar = el("footer", { class: "bar" }, [el("div", { class: "barin" }, [prev,
      el("div", { class: "mid" }, [beats, el("div", { class: "playwrap" }, [playBtn, playLabel])]), next])]);

    app.textContent = "";
    app.appendChild(el("div", { class: "shell" }, [status,
      el("header", { class: "top" }, [homeSlot, el("div", { class: "titles" }, [titleEl, posEl]), el("div", { class: "modes" }, [voiceAvail ? voiceBtn : null, modeBtn, paceBtn])]),
      pace,
      el("div", { class: "ribwrap" }, [stripBtn, cellsWide]),
      el("div", { class: "layout" }, [stage, el("aside", { class: "side" }, [el("h2", { text: S.allSteps }), outline])]),
      bar]));

    /* ribbon cells: one per stop, a gap between groups and a wider one between rounds */
    var cells = [], stripCells = [], lastGroup = -1, lastRound = "";
    stops.forEach(function (s) {
      var roundKey = s.rounds.map(function (r) { return r.step.id + r.round; }).join("/");
      var cls = (s.group !== lastGroup ? " newgroup" : roundKey !== lastRound ? " newround" : "");
      lastGroup = s.group; lastRound = roundKey;
      var cell = el("button", { class: "cell" + cls, type: "button",
        "aria-label": (s.index + 1) + ". " + s.step.name, onclick: function () { go(s.index, true); } });
      cells[s.index] = cell; cellsWide.appendChild(cell);
      var tick = el("i", { class: cls });
      stripCells[s.index] = tick; strip.appendChild(tick);
    });
    stripBtn.appendChild(el("span", { class: "striplabel" }));

    /* outline rows (side pane and sheet share the builder) */
    function buildOutline(into, onPick) {
      var rows = [], lastChain = "";
      stops.forEach(function (s) {
        var chain = s.parents.map(function (p) { return p.id; }).join("/") + "|" + s.rounds.map(function (r) { return r.step.id + r.round; }).join("/");
        if (s.parents.length && chain !== lastChain) {
          var heading = s.parents.map(function (p) { return p.name; }).join(" › ");
          var rounds = s.rounds.filter(function (r) { return s.parents.indexOf(r.step) >= 0; })
            .map(function (r) { return C.formatRound(r, S); }).join(" · ");
          into.appendChild(el("p", { class: "olhead", text: heading + (rounds ? " · " + rounds : "") }));
        }
        lastChain = chain;
        var rowRounds = s.rounds.filter(function (r) { return r.step === s.step; }).map(function (r) { return C.formatRound(r, S); }).join(" · ");
        var b = el("button", { class: "ol" + (s.parents.length ? " nested" : ""), type: "button", onclick: function () { onPick(s.index); } }, [
          el("span", { class: "olname", text: s.step.name }),
          el("span", { class: "olcount", text: (rowRounds ? rowRounds + " · " : "") + C.formatCount(s.step, S) })]);
        rows[s.index] = b; into.appendChild(b);
      });
      return rows;
    }
    var outlineItems = buildOutline(outline, function (i) { go(i, true); });

    /* ── pace settings ────────────────────────────────────────── */
    function field(labelText, input) { return el("label", { class: "field" }, [el("span", { text: labelText }), input]); }
    function number(value, min, max, step, onchange) {
      var i = el("input", { type: "number", value: String(value), min: String(min), max: String(max), step: String(step) });
      i.addEventListener("input", function () { var v = Number(i.value); if (v > 0) onchange(v); });
      return i;
    }
    function toggle(label, key, onchange, layer) {
      var box = el("input", { type: "checkbox", role: "switch" });
      box.checked = !!prefs[key];
      box.addEventListener("change", function () { prefs[key] = box.checked; savePrefs(); if (onchange) onchange(); });
      if (layer) layerBoxes.push(box);
      return el("label", { class: "field" }, [el("span", { text: label }), box]);
    }
    var heading = function (text) { return el("p", { class: "fieldhead", text: text }); };
    pace.appendChild(heading(S.soundHead));
    if (grid) {
      var tempo = el("input", { type: "range", min: String(Math.round(state.settings.bpm * 0.5)), max: String(Math.round(state.settings.bpm * 1.5)), value: String(state.settings.bpm) });
      var tempoVal = el("output", { text: Math.round(state.settings.bpm) + " " + S.bpm });
      tempo.addEventListener("input", function () { state.settings.bpm = Number(tempo.value); replanVoice(); tempoVal.textContent = tempo.value + " " + S.bpm; });
      pace.appendChild(el("div", { class: "field" }, [el("span", { text: S.tempo }), tempo, tempoVal]));
      var click = el("input", { type: "checkbox", role: "switch", checked: "" });
      click.addEventListener("change", function () { state.clickOn = click.checked; });
      pace.appendChild(el("label", { class: "field" }, [el("span", { text: S.sound }), click]));
    }
    var sounds = el("input", { type: "checkbox", role: "switch", checked: "" });
    sounds.addEventListener("change", function () { state.soundOn = sounds.checked; });
    pace.appendChild(el("label", { class: "field" }, [el("span", { text: S.sounds }), sounds]));
    if (voiceAvail) {
      pace.appendChild(toggle(S.voiceCounts, "counts", replanVoice, true));
      pace.appendChild(toggle(S.voiceNames, "names", replanVoice, true));
      pace.appendChild(toggle(S.voiceCues, "cues", replanVoice, true));
    }
    var soundSlot = el("div", { class: "slot" });
    pace.appendChild(soundSlot);
    pace.appendChild(heading(S.videoHead));
    pace.appendChild(toggle(S.clipFollows, "follow", function () { syncClip(); }));
    pace.appendChild(heading(S.paceHead));
    var paceSlot = el("div", { class: "slot" });
    pace.appendChild(paceSlot);
    var awake = el("select", {}, [el("option", { value: "playing", text: S.awakePlaying }), el("option", { value: "open", text: S.awakeOpen }), el("option", { value: "never", text: S.awakeNever })]);
    awake.addEventListener("change", function () { state.keepAwake = awake.value; syncWakeLock(); });
    pace.appendChild(field(S.keepAwake, awake));
    var paceBy = el("select", {}, [el("option", { value: "rep", text: S.paceByRep }), el("option", { value: "step", text: S.paceByStep })]);
    var repField, stepField;
    function syncPace() { var byStep = state.settings.pace === "step"; repField.querySelector("input").disabled = byStep; stepField.querySelector("input").disabled = !byStep; }
    paceBy.addEventListener("change", function () { state.settings.pace = paceBy.value; syncPace(); replanVoice(); });
    pace.appendChild(field(S.paceBy, paceBy));
    repField = field(S.secondsPerRep, number(3, 0.5, 60, 0.5, function (v) { state.settings.secondsPerRep = v; replanVoice(); }));
    stepField = field(S.secondsPerStep, number(30, 1, 600, 1, function (v) { state.settings.secondsPerStep = v; replanVoice(); }));
    pace.appendChild(repField); pace.appendChild(stepField); syncPace();

    syncVoiceChip();

    /* ── what the big count shows ─────────────────────────────── */
    function bigCount(stop) {
      var m = stop.step.duration, forms = (S.units || {})[m.unit];
      var unitWord = forms ? (Number(m.value) === 1 ? forms[0] : forms[1]) : m.unit;
      if (C.isLearnerLed(stop.step)) {
        return state.playing && state.waiting ? { text: mmss(state.waited), sub: S.restUp } : { text: S.learnerLed, sub: "", small: true };
      }
      if (state.mode !== "timed" || (!state.playing && state.progress === 0 && state.countIn === 0)) {
        return { text: m.value, sub: unitWord };       /* the target, in the same spot as the count */
      }
      var total = C.stopSeconds(doc, stop, cfg());
      var byReps = !C.gridApplies(doc, m) && m.unit !== "second" && m.unit !== "minute" && state.settings.pace !== "step";
      if (C.gridApplies(doc, m)) {
        var n = Number(m.value);
        return { text: String(Math.min(n, Math.floor(state.progress * n) + 1)), sub: "/ " + n + " " + unitWord };
      }
      if (byReps) {
        var N = Number(m.value);
        return { text: String(Math.min(N, Math.floor(state.progress * N) + 1)), sub: "/ " + N + " " + unitWord };
      }
      return { text: mmss(total * (1 - state.progress)), sub: S.remaining };
    }

    /* ── rendering ────────────────────────────────────────────── */
    var overviewCounts = (function () {
      var rounds = 0;
      stops.forEach(function (s) { s.rounds.forEach(function (r) { rounds = Math.max(rounds, r.of); }); });
      var secs = 0;
      stops.forEach(function (s) { var t = C.stopSeconds(doc, s, cfg()); if (t) secs += t; });
      return { rounds: rounds, seconds: secs };
    })();
    function aboutText() {
      var t = 0; stops.forEach(function (s) { var x = C.stopSeconds(doc, s, cfg()); if (x) t += x; });
      return t ? fmt(S.about, { t: Math.max(1, Math.round(t / 60)) }) : "";
    }

    function render() {
      var s = stops[state.i];
      document.body.dataset.view = state.view;
      posEl.textContent = state.view === "overview" ? "" : state.view === "done" ? S.doneShort : fmt(S.position, { n: state.i + 1, total: stops.length });
      stripBtn.setAttribute("aria-label", S.allSteps + " · " + posEl.textContent);
      stripBtn.querySelector(".striplabel").textContent = posEl.textContent;
      var seen = state.view === "done" ? stops.length : state.view === "overview" ? 0 : state.i;
      cells.forEach(function (c, i) {
        c.className = c.className.replace(/ ?(on|done)\b/g, "") + (state.view === "step" && i === state.i ? " on" : i < seen ? " done" : "");
        if (state.view === "step" && i === state.i) c.setAttribute("aria-current", "step"); else c.removeAttribute("aria-current");
        c.style.removeProperty("--p");
      });
      stripCells.forEach(function (c, i) { c.className = c.className.replace(/ ?(on|done)\b/g, "") + (state.view === "step" && i === state.i ? " on" : i < seen ? " done" : ""); });
      outlineItems.forEach(function (o, i) { o.className = o.className.replace(/ ?on\b/, "") + (state.view === "step" && i === state.i ? " on" : ""); });
      if (state.view === "step" && outlineItems[state.i] && outlineItems[state.i].scrollIntoView && wide.matches) outlineItems[state.i].scrollIntoView({ block: "nearest" });
      stage.textContent = "";
      if (state.view === "overview") renderOverview();
      else if (state.view === "done") renderDone();
      else renderStep(s);
      modeBtn.textContent = state.mode === "timed" ? S.timed : S.manual;
      modeBtn.setAttribute("aria-pressed", String(state.mode === "timed"));
      modeBtn.setAttribute("aria-label", S.mode + ": " + modeBtn.textContent);
      var barOn = state.view === "step";
      bar.hidden = !barOn;
      var lastStop = state.i === stops.length - 1;
      prev.setAttribute("aria-disabled", String(state.i === 0));
      next.setAttribute("aria-disabled", "false");
      next.textContent = ""; next.appendChild(icon(lastStop ? ICONS.check : ICONS.next));
      next.setAttribute("aria-label", lastStop ? S.finish : S.next);
      var timed = state.mode === "timed";
      playBtn.hidden = !timed; playLabel.hidden = !timed;
      playBtn.textContent = "";
      var label = state.playing ? (state.waiting ? S.ready : S.pause) : S.play;
      playBtn.appendChild(icon(state.playing ? (state.waiting ? ICONS.check : ICONS.pause) : ICONS.play));
      playBtn.setAttribute("aria-label", label); playLabel.textContent = label;
      playBtn.classList.toggle("running", state.playing && !state.waiting);
      beats.hidden = !(timed && s && C.beatsIn(doc, s));
      drawBeats(-1);
      status.textContent = state.view === "step" ? posEl.textContent + " " + s.step.name : state.view === "done" ? S.done : "";
      try { history.replaceState(history.state, "", state.view === "step" ? "#s=" + state.i : location.pathname + location.search); } catch (e) { /* sandboxed frame */ }
    }

    /* the learner's units: rounds, steps (rests are not steps), the total */
    var learner = C.learnerCounts(doc, stops);
    function unitText(total, unit) { return C.formatMeasure({ value: String(total), unit: unit }, S); }
    function learnerBits() {
      var bits = [];
      if (learner.rounds > 1) bits.push(fmt(S.roundsCount, { n: learner.rounds }));
      bits.push(fmt(S.stepsCount, { n: learner.steps }));
      if (learner.total !== null) bits.push(unitText(learner.total, learner.unit));
      return bits;
    }
    function counts() {
      var bits = learnerBits();
      var about = aboutText(); if (about) bits.push(about);
      return bits.join(" · ");
    }

    function renderOverview() {
      var first = stops[0];
      stage.appendChild(el("article", { class: "card overview" }, [
        el("h2", { class: "ovtitle", text: doc.title }),
        el("p", { class: "ovcounts", text: counts() }),
        doc.credits ? el("p", { class: "ovcredit", text: doc.credits }) : null,
        el("button", { class: "bigbtn primary", type: "button", onclick: function () { beginTimed(); } }, [icon(ICONS.play), document.createTextNode(S.start)]),
        el("button", { class: "bigbtn ghost", type: "button", onclick: function () { state.mode = "manual"; go(0); state.view = "step"; render(); } }, [document.createTextNode(S.stepThrough)]),
        resourcesBlock(),
        el("p", { class: "ovnext", text: S.firstUp + " " + first.step.name })]));
    }

    function resourcesBlock() {
      var has = (doc.resources || []).length || (doc.notes || []).length;
      if (!has) return null;
      var box = el("div", { class: "ovbefore" });
      if ((doc.resources || []).length) {
        box.appendChild(el("h3", { text: S.needs }));
        box.appendChild(el("ul", {}, doc.resources.map(function (r) {
          var text = (r.quantity ? C.formatMeasure(r.quantity, S) + " · " : "") + r.name + (r.optional ? " (" + S.optional + ")" : "") + (r.note ? " — " + r.note : "");
          return el("li", { text: text });
        })));
      }
      if ((doc.notes || []).length) {
        box.appendChild(el("h3", { text: S.notes }));
        doc.notes.forEach(function (n) {
          var v = C.noteView(n, S);
          if (typeof n === "string") { box.appendChild(el("p", { text: n })); return; }
          var kids = [];
          if (v.who) kids.push(el("span", { class: "notewho", text: v.who + " " }));
          kids.push(document.createTextNode(v.text));
          if (v.quote) kids.push(el("q", { class: "notequote", text: v.quote }));
          box.appendChild(el("p", {}, kids));
        });
      }
      return box;
    }

    function renderDone() {
      stage.appendChild(el("article", { class: "card overview done" }, [
        el("h2", { class: "ovtitle", text: learner.rounds > 1 ? fmt(S.doneRounds, { n: learner.rounds }) : S.done }),
        el("p", { class: "ovcounts", text: state.totalSeconds >= 1 ? mmss(state.totalSeconds) : learnerBits().slice(learner.rounds > 1 ? 1 : 0).join(" · ") }),
        el("button", { class: "bigbtn primary", type: "button", onclick: function () { state.finished = false; state.totalSeconds = 0; state.mode = "timed"; go(0); state.view = "step"; render(); } }, [icon(ICONS.play), document.createTextNode(S.restart)]),
        el("button", { class: "bigbtn ghost", type: "button", onclick: function () { state.mode = "manual"; go(0); state.view = "step"; render(); } }, [document.createTextNode(S.stepThrough)])]));
    }

    function renderStep(s) {
      var step = s.step;
      var card = el("article", { class: "card" });
      stage.appendChild(card);
      var ctx = [];
      s.rounds.forEach(function (r) { if (s.parents.indexOf(r.step) >= 0) ctx.push(C.formatRound(r, S)); });
      if (s.pos && s.pos.of > 1) ctx.push(fmt(S.stepOf, { n: s.pos.n, of: s.pos.of }));
      if (ctx.length || hasContext) card.appendChild(el("p", { class: "context", text: ctx.join(" · ") || "\u00a0" }));

      var big = bigCount(s);
      var counting = state.countIn > 0;
      var dose = C.dosage(step);
      card.appendChild(el("div", { class: "head" }, [
        el("div", { class: "namecol" }, [el("h2", { text: C.shortName(step.name, doc.title), title: step.name }), dose ? el("p", { class: "dose", text: dose }) : null]),
        el("div", { class: "bigcount" + (big.text.length > 2 && !big.small ? " long" : "") + (counting ? " getready" : "") + (big.small && !counting ? " small" : ""), "data-big": "1", "aria-hidden": counting || state.playing ? "true" : "false" }, [
          el("span", { class: "bignum", text: counting ? String(Math.ceil(state.countIn)) : big.text }),
          el("span", { class: "bigsub", text: counting ? S.getReady : big.sub })]), repBars(step)]));
      if (card.querySelector(".reps")) card.classList.add("reps-shown");
      card.appendChild(el("div", { class: "fillbar" + (C.isLearnerLed(step) ? " none" : ""), "aria-hidden": "true" }, [el("i", {})]));

      var options = C.choices(C.listMedia(step));
      var shown = state.mediaIndex[step.id] || 0;
      if (shown >= options.length) shown = 0;
      if (options.length) {
        var clip = el("div", { class: "clip" }, [mediaNode(options[shown])]);
        card.appendChild(clip);
        if (options.length > 1) {
          clip.appendChild(el("div", { class: "alts", role: "group", "aria-label": S.versions }, options.map(function (o, i) {
            var name = o.label || (i === 0 ? S.main : fmt(S.alternative, { n: i }));
            return el("button", { class: "alt" + (i === shown ? " on" : ""), type: "button", "aria-pressed": String(i === shown), text: name,
              onclick: function () { state.mediaIndex[step.id] = i; render(); } });
          })));
        }
      }
      (s.heads || []).forEach(function (p) { if (!options.length) { var m = C.listMedia(p)[0]; if (m) card.appendChild(el("div", { class: "clip" }, [mediaNode(m)])); } });

      var badges = [];
      if (step.optional && !C.isRest(step)) badges.push(S.optional);
      if (step.variantOf) badges.push(fmt(S.variantOf, { step: step.variantOf }));
      if (badges.length) card.appendChild(el("p", { class: "badges", text: badges.join(" · ") }));

      (s.heads || []).forEach(function (p) { if (p.description) card.appendChild(el("p", { class: "lead", text: p.description })); });
      if (step.description) card.appendChild(el("p", { class: "desc", text: step.description }));

      /* notices are information, not instructions: apart from the cues */
      var allCues = C.cuesFor(doc, s);
      C.notices(allCues, S).forEach(function (n) { card.appendChild(el("p", { class: "notice", role: "note", text: n.text })); });

      /* cues: a short list up front, everything else behind one disclosure */
      var cueGroups = C.groupCues(allCues, S);
      var max = wide.matches ? 2 : 3;          /* glance size: the clip has the left half on a wide screen */
      var head = C.headCues(cueGroups, max);
      var cueBox = el("div", { class: "cues" });
      lastLabel = null;
      cueGroups.forEach(function (g) {
        var inHead = g.cues.filter(function (c) { return head.shown.indexOf(c) >= 0; });
        if (!inHead.length) return;
        var block = el("div", { class: "cuegroup" + (g.caution ? " caution" : "") }, [el("span", { class: "cuekind", text: g.label })]);
        lastLabel = null;
        inHead.forEach(function (c) { block.appendChild(cueLine(c, g.caution)); });
        cueBox.appendChild(block);
      });
      if (cueBox.childNodes.length) card.appendChild(cueBox);

      var extraCaptions = (step.spans || []).filter(function (sp) { return sp.caption; });
      var links = (step.spans || []).map(function (span) {
        var url = C.deepLink(sources[span.source], Number(span.start));
        return url ? el("a", { href: url, target: "_blank", rel: "noopener", text: fmt(S.watch, { t: mmss(Number(span.start)), role: S.roles[span.role] || span.role }) }) : null;
      }).filter(Boolean);
      if (head.hidden || extraCaptions.length || links.length) {
        var more = el("details", { class: "more" }, [el("summary", { text: head.hidden ? fmt(S.moreCues, { n: head.hidden }) : S.moreInfo })]);
        if (state.moreOpen) more.setAttribute("open", "");
        more.addEventListener("toggle", function () { state.moreOpen = more.open; });
        cueGroups.forEach(function (g) {
          var rest = g.cues.filter(function (c) { return head.shown.indexOf(c) < 0; });
          if (!rest.length) return;
          var block = el("div", { class: "cuegroup" + (g.caution ? " caution" : "") }, [el("span", { class: "cuekind", text: g.label })]);
          rest.forEach(function (c) { block.appendChild(cueLine(c, g.caution)); });
          more.appendChild(block);
        });
        extraCaptions.forEach(function (sp) { more.appendChild(el("p", { class: "caption", text: (sp.label ? sp.label + " — " : "") + sp.caption })); });
        if (links.length) more.appendChild(el("p", { class: "links" }, links));
        card.appendChild(more);
      }

      /* during a rest, what comes next with its picture */
      var isRest = C.isLearnerLed(step) || (step.tags || []).indexOf("between-passes") >= 0 || (step.tags || []).indexOf("rest") >= 0;
      var nxt = stops[state.i + 1];
      if (nxt && isRest) {
        var nm = C.listMedia(nxt.step)[0];
        card.appendChild(el("div", { class: "upnext" }, [el("span", { class: "cuekind", text: S.next2 }),
          nm ? mediaNode(nm, true) : null, el("b", { text: nxt.step.name })]));
      } else if (nxt) {
        card.appendChild(el("p", { class: "nextline", text: S.next2 + ": " + nxt.step.name }));
      }
      paintReps();
    }

    /* one bar per repetition, beside the count: filled as they are counted (paint). Only for a
     * step counted in repetitions, and only while there are few enough to see at a glance */
    var MAX_REP_BARS = 20;
    function repBars(step) {
      var m = step.duration || {}, n = Number(m.value);
      if (C.isLearnerLed(step) || m.unit !== "rep" || !(n > 1) || n > MAX_REP_BARS) return null;
      var bars = [];
      for (var k = 0; k < n; k++) bars.push(el("i", {}));
      return el("div", { class: "reps", "aria-hidden": "true" }, bars);
    }

    function paintReps() {
      var reps = stage.querySelector(".reps");
      if (!reps) return;
      var live = state.mode === "timed" && (state.playing || state.progress > 0) && state.countIn <= 0;
      var n = reps.children.length, at = live ? Math.min(n - 1, Math.floor(state.progress * n)) : -1;
      for (var k = 0; k < n; k++) reps.children[k].className = k < at ? "done" : k === at ? "on" : "";
    }

    var lastLabel = null;      /* a label shared by consecutive cues is printed once */
    function cueLine(c, caution) {
      var show = c.label && c.label !== lastLabel;
      lastLabel = c.label || null;
      return el("p", { class: "cue" + (caution ? " caution" : "") }, [
        show ? el("b", { class: "cuelabel", text: c.label + " " }) : null, document.createTextNode(c.text)]);
    }

    function mediaNode(m, small) {
      var cls = "media" + (small ? " small" : "");
      var ratioStyle = m.ratio && !small ? "aspect-ratio:" + m.ratio : null;
      if (m.kind === "video") {
        var v = el("video", { class: cls, loop: "", muted: "", playsinline: "", preload: "metadata" }, [el("source", { src: m.src, type: m.mime })]);
        if (ratioStyle) v.setAttribute("style", ratioStyle);
        if (!state.paused) v.setAttribute("autoplay", "");
        v.muted = true; if (m.poster) v.setAttribute("poster", m.poster);
        if (m.cycle) v._cycle = m.cycle;                      /* seconds of one repetition in the clip */
        /* a clip that cannot play falls back to its poster, else to nothing (no hole) */
        v.addEventListener("error", function () {
          if (m.poster) { var img = el("img", { class: cls, src: m.poster, alt: "" }); if (v.parentNode) v.parentNode.replaceChild(img, v); }
          else {
            /* nothing left to show: its version chips would switch between holes */
            var alts = v.parentNode && v.parentNode.querySelector(".alts");
            if (alts && !small) alts.remove();
            v.remove();
          }
        }, true);
        return v;
      }
      var image = el("img", { class: cls, src: m.src, alt: "" });
      if (ratioStyle) image.setAttribute("style", ratioStyle);
      return image;
    }

    /* the clip follows the count: one clip cycle spans one counted unit */
    function mainVideo() { return stage.querySelector("video.media:not(.small)"); }
    /* a paused run holds the demonstration still; a resume restarts it in step with the count */
    function applyMotion(resume) {
      stage.querySelectorAll("video").forEach(function (v) {
        if (state.paused) { try { v.pause(); } catch (e) { /* ignore */ } return; }
        if (resume && v === mainVideo() && v._cycle && state.mode === "timed") {
          var stop = stops[state.i], unit = C.unitSeconds(doc, stop, cfg());
          try { v.currentTime = C.clipPhase(state.progress * (C.stopSeconds(doc, stop, cfg()) || 0), unit, v._cycle); } catch (e) { /* not seekable yet */ }
        }
        if (v.paused) { var p = v.play(); if (p && p.catch) p.catch(function () { /* autoplay refused: the poster stays */ }); }
      });
    }
    function syncClip() {
      var v = mainVideo(); if (!v || !v._cycle) return;
      var unit = state.mode === "timed" && prefs.follow && !state.waiting && state.countIn <= 0 && state.view === "step"
        ? C.unitSeconds(doc, stops[state.i], cfg()) : null;
      var rate = unit ? C.clipRate(v._cycle, unit) : 1;
      if (Math.abs(v.playbackRate - rate) > 0.001) v.playbackRate = rate;
    }
    /* at the start of each unit the cycle must begin: a clamped rate would otherwise drift */
    function resyncClip() {
      var v = mainVideo();
      if (v && v._cycle && v.playbackRate !== 1 && C.needsResync(v.currentTime, v._cycle)) v.currentTime = 0;
    }

    function drawBeats(active) {
      if (beats.hidden) return;
      var n = grid.subdivisions || 1;
      if (beats.childNodes.length !== n) { beats.textContent = ""; for (var k = 0; k < n; k++) beats.appendChild(el("i", {})); }
      Array.prototype.forEach.call(beats.childNodes, function (b, k) { b.className = k === active ? "on" : ""; });
    }

    /* ── the sheet: every step, for jumping from a phone ──────── */
    function openSheet() {
      if (state.sheet) return;
      state.sheet = true;
      var list = el("div", { class: "sheetlist" });
      var rows = buildOutline(list, function (i) { closeSheet(true); go(i, true); });
      sheetEl = el("div", { class: "sheetwrap" }, [
        el("div", { class: "scrim", onclick: function () { closeSheet(); } }),
        el("section", { class: "sheet", role: "dialog", "aria-modal": "true", "aria-label": S.allSteps }, [
          el("div", { class: "sheethead" }, [el("h2", { text: S.allSteps }),
            el("button", { class: "nav small", type: "button", "aria-label": S.close, onclick: function () { closeSheet(); } }, [icon(ICONS.close)])]),
          list])]);
      document.body.appendChild(sheetEl);
      if (rows[state.i]) { rows[state.i].classList.add("on"); rows[state.i].scrollIntoView({ block: "center" }); }
      try { history.pushState({ sheet: true }, ""); } catch (e) { /* ignore */ }
    }
    function closeSheet(fromPick) {
      if (!state.sheet) return;
      state.sheet = false;
      if (sheetEl) { sheetEl.remove(); sheetEl = null; }
      if (!fromPick) { try { if (history.state && history.state.sheet) history.back(); } catch (e) { /* ignore */ } }
    }
    window.addEventListener("popstate", function () { if (state.sheet) closeSheet(true); });

    /* ── the one way the position moves ───────────────────────── */
    function go(i, fromUser, quiet, auto) {
      if (i < 0 || i >= stops.length) return false;
      state.said = {}; state.i = i; state.progress = 0; state.waited = 0; state.lastBeat = -1; state.lastWhole = -1; state.lastRep = -1;
      state.finished = false; state.waiting = false;
      if (state.view !== "step") state.view = "step";
      if (auto) resetPlan(); else silence();
      var jump = !quiet && fromUser && state.mode === "timed" && state.playing && !state.waiting && voiceOn();
      if (jump) beginLeadIn(i, V.VOICE.readyCountIn);
      render();
      emit("step", snapshot());
      if (!quiet && !jump) {
        if (state.mode === "timed" && state.playing) beginVoice();
        else if (state.mode === "manual" && fromUser && voiceOn()) { ensureAudio(); loadVoice().then(function () { if (state.i === i) speakManual(i); }); }
      }
      return true;
    }
    /* previous, like a media player: the start of this segment, then the one before */
    var lastPrevious = -Infinity;
    function pressPrevious() {
      var now = performance.now();
      var total = C.stopSeconds(doc, stops[state.i], cfg()) || 0;
      var target = C.previousTarget(state.i, state.progress * total, (now - lastPrevious) / 1000, prefs.previousWindow);
      lastPrevious = now;
      go(target, true);
    }
    function advance(by, fromUser) { return go(state.i + (by === undefined ? 1 : by), !!fromUser); }

    /* ── sound, wake lock ─────────────────────────────────────── */
    var audio = null;
    function ensureAudio() {
      try {
        audio = audio || new (window.AudioContext || window.webkitAudioContext)();
        /* the voice dips the viewer's music, it does not stop it (Safari) */
        try { if (navigator.audioSession) navigator.audioSession.type = "transient"; } catch (e) { /* unsupported */ }
        if (audio.state === "suspended") audio.resume();
        if (!audio._unlocked) {                    /* iOS: one silent sound inside the press unlocks playback */
          audio._unlocked = true;
          var u = audio.createBufferSource(); u.buffer = audio.createBuffer(1, 1, 22050); u.connect(audio.destination); u.start(0);
        }
      } catch (e) { audio = null; }
    }
    function tone(freq, seconds, volume) {
      if (!audio || (prefs.muted && voiceAvail)) return;
      var o = audio.createOscillator(), g = audio.createGain();
      o.frequency.value = freq;
      g.gain.setValueAtTime(volume || 0.12, audio.currentTime);
      g.gain.exponentialRampToValueAtTime(0.001, audio.currentTime + seconds);
      o.connect(g); g.connect(audio.destination); o.start(); o.stop(audio.currentTime + seconds + 0.02);
    }
    function clickSound(accent) { if (state.clickOn) tone(accent ? 1200 : 800, 0.06); }
    function pip() { if (state.soundOn) tone(660, 0.08, 0.1); }
    function changeTone() { if (state.soundOn && !(grid && state.clickOn)) tone(1040, 0.35, 0.14); }
    function finishTone() { if (state.soundOn) { tone(784, 0.2, 0.14); setTimeout(function () { tone(1046, 0.4, 0.14); }, 220); } }
    function rep() { if (state.soundOn) tone(520, 0.04, 0.08); }


    /* ── voice: pre-generated clips, scheduled by flow-voice.js ──── */
    var voice = { buffers: {}, loading: null, active: [] };
    var spoken = [];                        /* what was said and when: for tests and for diagnosis */
    function decode(bytes) {
      return new Promise(function (resolve) {
        try {
          var p = audio.decodeAudioData(bytes, resolve, function () { resolve(null); });
          if (p && p.catch) p.catch(function () { resolve(null); });
        } catch (e) { resolve(null); }
      });
    }
    /* fetched and decoded once, on the first Start (the press makes the audio context) */
    function loadVoice() {
      if (!voiceAvail || !audio) return Promise.resolve();
      if (voice.loading) return voice.loading;
      voice.loading = Promise.all(Object.keys(clips).map(function (id) {
        return fetch(clips[id].file).then(function (r) { return r.arrayBuffer(); }).then(decode)
          .then(function (b) { if (b) voice.buffers[id] = b; }).catch(function () { /* that clip stays silent */ });
      })).then(function () {
        /* a slow connection can finish after the start gave up waiting: the clips that
           arrived late must still be said, so the running stop is planned again with them */
        if (state.playing) replanVoice();
      });
      return voice.loading;
    }
    function withTimeout(promise, ms) { return Promise.race([promise, new Promise(function (r) { setTimeout(r, ms); })]); }
    if (voiceAvail) setTimeout(function () { Object.keys(clips).forEach(function (id) { fetch(clips[id].file).catch(function () {}); }); }, 0);

    /* a count never ducks; a cue under a count dips to V.VOICE.duck for that count */
    function duckCues(seconds) {
      var now = audio.currentTime;
      voice.active.forEach(function (h) {
        if (h.layer !== "cues") return;
        h.gain.gain.cancelScheduledValues(now);
        h.gain.gain.setTargetAtTime(V.VOICE.duck, now, 0.02);
        h.gain.gain.setTargetAtTime(1, now + seconds, 0.05);
      });
    }
    function say(id, layer, event, onend) {
      var buffer = voice.buffers[id];
      if (!audio || !buffer || prefs.muted) { if (onend) onend(); return; }
      if (layer === "counts") duckCues(buffer.duration);
      var src = audio.createBufferSource(), g = audio.createGain();
      src.buffer = buffer; src.connect(g); g.connect(audio.destination);
      spoken.push({ id: id, layer: layer, at: performance.now() / 1000, dur: buffer.duration });
      if (event && event.duck) {                 /* starts under a count: dip, then come up */
        g.gain.setValueAtTime(V.VOICE.duck, audio.currentTime);
        g.gain.setTargetAtTime(1, audio.currentTime + (event.duckFor || 0.5), 0.05);
      }
      var h = { src: src, gain: g, layer: layer };
      voice.active.push(h);
      src.onended = function () { var k = voice.active.indexOf(h); if (k >= 0) voice.active.splice(k, 1); if (onend) onend(); };
      src.start();
    }
    function resetPlan() { state.vt = null; }
    function silence() {
      state.vt = null;
      voice.active.splice(0).forEach(function (h) { h.src.onended = null; try { h.src.stop(); } catch (e) { /* already ended */ } });
    }
    /* the planner sees only the clips that decoded: a clip that failed is never counted on */
    function have() { var h = {}; Object.keys(voice.buffers).forEach(function (id) { h[id] = clips[id]; }); return h; }
    function voiceOn() { return voiceAvail && !prefs.muted && (prefs.counts || prefs.names || prefs.cues); }
    function roundOf(s) { return s.rounds.length ? s.rounds[s.rounds.length - 1].round : 1; }
    function headedRound(s) { var r = s.rounds[s.rounds.length - 1]; return r && (s.heads || []).indexOf(r.step) >= 0 ? r : null; }
    function cueItems(s) { return V.pickCues(C.cuesFor(doc, s), S, roundOf(s)); }
    /* what is said to introduce a stop: its round, its name, its set-up cues */
    function introItems(j) {
      var s = stops[j], out = [], r = headedRound(s);
      if (prefs.names) { if (r) out.push({ id: V.roundId(r.round, r.of), layer: "names", stop: j }); out.push({ id: V.nameId(s.step), layer: "names", stop: j }); }
      if (prefs.cues) cueItems(s).forEach(function (c) { if (c.early) out.push({ id: V.cueId(c.cue), layer: "cues", stop: j }); });
      return out;
    }
    /* the voices of stop i while it runs, and the announcement of the next one */
    function planStop(i) {
      var s = stops[i], total = C.stopSeconds(doc, s, cfg());
      if (total === null) return { events: [], dropped: [] };
      var unit = C.unitSeconds(doc, s, cfg()), m = s.step.duration;
      var next = stops[i + 1], ahead = next ? introItems(i + 1) : [];
      var said = state.announced[i] || {};
      var cueList = prefs.cues ? cueItems(s).filter(function (c) { return !said[V.cueId(c.cue)]; })
        .map(function (c) { return { id: V.cueId(c.cue), early: c.early }; }) : [];
      var plan = V.planStop({ total: total, unit: unit, n: unit ? Number(m.value) : 0, counts: prefs.counts, cues: prefs.cues,
        clips: have(), cueList: cueList, ahead: ahead });
      plan.total = total; plan.spokenCounts = plan.events.some(function (e) { return e.layer === "counts"; });
      return plan;
    }
    function clockNow() {
      var vt = state.vt; if (!vt) return 0;
      return vt.kind === "lead" ? state.leadTotal - state.countIn : state.progress * vt.total;
    }
    function seekVoice(vt) {
      var clock = clockNow();
      vt.ptr = 0; while (vt.ptr < vt.events.length && vt.events[vt.ptr].t < clock - 0.25) vt.ptr += 1;
    }
    function fireVoice() {
      var vt = state.vt; if (!vt) return;
      var clock = clockNow();
      while (vt.ptr < vt.events.length && vt.events[vt.ptr].t <= clock) {
        var e = vt.events[vt.ptr++];
        if (state.said[e.id]) continue;                 /* a replan must not say it twice */
        state.said[e.id] = true;
        say(e.id, e.layer, e);
        if (e.stop !== undefined) (state.announced[e.stop] = state.announced[e.stop] || {})[e.id] = true;   /* said, not merely planned */
      }
    }
    /* (re)plan what the running stop will say, from where the clock is now */
    function beginVoice() {
      resetPlan();
      if (!(state.mode === "timed" && state.playing && state.countIn <= 0) || !voiceOn()) return;
      var plan = planStop(state.i);
      state.vt = { kind: "stop", events: plan.events, ptr: 0, total: plan.total, spokenCounts: plan.spokenCounts };
      seekVoice(state.vt);
    }
    function replanVoice() {
      if (state.playing && !state.waiting && state.countIn <= 0) beginVoice();
      else if (!voiceOn()) silence();
    }
    /* the lead-in of stop j: its introduction, then "three, two, one" */
    function beginLeadIn(j, minLength) {
      resetPlan();
      if (!voiceOn()) { state.countIn = minLength; state.leadTotal = minLength; return; }
      var items = introItems(j);
      var plan = V.planLeadIn({ clips: have(), items: items, counts: prefs.counts, minLength: minLength });
      state.countIn = plan.countIn; state.leadTotal = plan.countIn;
      state.vt = { kind: "lead", events: plan.events, ptr: 0, total: plan.countIn, spokenCounts: plan.events.some(function (e) { return e.layer === "counts"; }) };
    }
    /* manual mode: stepping to a step says its name and cues, one after another */
    var speakToken = 0;
    function speakManual(i) {
      silence(); var token = ++speakToken;
      if (!voiceOn() || !audio) return;
      var s = stops[i], r = headedRound(s), ids = [];
      if (prefs.names) { if (r) ids.push([V.roundId(r.round, r.of), "names"]); ids.push([V.nameId(s.step), "names"]); }
      if (prefs.cues) cueItems(s).forEach(function (c) { ids.push([V.cueId(c.cue), "cues"]); });
      (function nextOne(k) {
        if (k >= ids.length || state.i !== i || state.mode !== "manual" || token !== speakToken) return;
        say(ids[k][0], ids[k][1], null, function () { setTimeout(function () { nextOne(k + 1); }, V.VOICE.cueGap * 1000); });
      })(0);
    }

    var wake = null;
    function syncWakeLock() {
      var want = state.keepAwake === "open" || (state.keepAwake === "playing" && state.playing);
      if (!navigator.wakeLock) return;
      if (want && !wake) {
        navigator.wakeLock.request("screen").then(function (l) { wake = l; l.addEventListener("release", function () { wake = null; }); }, function () { /* refused */ });
      } else if (!want && wake) { wake.release(); wake = null; }
    }
    var hiddenWhilePlaying = false;
    document.addEventListener("visibilitychange", function () {
      if (document.hidden && state.playing) { stopPlaying(); status.textContent = S.pausedHidden; hiddenWhilePlaying = true; }
      else if (!document.hidden && hiddenWhilePlaying) {     /* back from a locked screen: say where it stopped */
        hiddenWhilePlaying = false; syncWakeLock();
        if (voiceOn() && prefs.names) { ensureAudio(); loadVoice().then(function () { say(V.nameId(stops[state.i].step), "names"); }); }
      }
      else if (!document.hidden) syncWakeLock();
    });

    /* ── timed mode ───────────────────────────────────────────── */
    /* Progress through a stop is a fraction (0..1), advanced by elapsed time
     * over the stop's CURRENT length: so a tempo change mid-step keeps the
     * position, and the overrun at a boundary is carried into the next stop
     * (the count does not drift from the music). */
    var raf = 0, last = 0;
    function paint() {
      var s = stops[state.i], bigNode = stage.querySelector("[data-big]");
      if (bigNode) {
        var b = state.countIn > 0 ? null : bigCount(s);
        var numNode = bigNode.querySelector(".bignum");
        numNode.textContent = state.countIn > 0 ? String(Math.ceil(state.countIn)) : b.text;
        bigNode.classList.toggle("long", numNode.textContent.length > 2);
      }
      var fill = stage.querySelector(".fillbar i"); if (fill) fill.style.transform = "scaleX(" + state.progress + ")";
      paintReps();
      var cell = cells[state.i]; if (cell) cell.style.setProperty("--p", String(state.waiting ? 1 : state.progress));
    }
    function tick(now) {
      if (!state.playing) return;
      var dt = (now - last) / 1000; last = now;
      state.totalSeconds += dt;
      if (state.countIn > 0) {
        var before = Math.ceil(state.countIn);
        state.countIn = Math.max(0, state.countIn - dt);
        if (Math.ceil(state.countIn) !== before && state.countIn > 0 && !(state.vt && state.vt.spokenCounts)) pip();
        fireVoice();
        if (state.countIn === 0) { state.vt = null; state.said = {}; changeTone(); render(); beginVoice(); fireVoice(); } else paint();
        raf = requestAnimationFrame(tick); return;
      }
      var stop = stops[state.i];
      var total = C.stopSeconds(doc, stop, cfg());
      if (total === null) {                 /* learner-led: wait for the viewer, count up */
        if (!state.waiting) { state.waiting = true; state.waited = 0; render(); }   /* the button becomes "Ready" */
        else state.waited += dt;
        paint(); raf = requestAnimationFrame(tick); return;
      }
      state.progress += dt / total;
      if (phaseAt !== null) applyPhase(stop);
      var overrun = 0;
      if (state.progress >= 1) { overrun = (state.progress - 1) * total; state.progress = 1; }
      if (!state.vt) beginVoice();                     /* after a resume, or a tempo or switch change */
      fireVoice();
      syncClip();
      var spoken = !!(state.vt && state.vt.spokenCounts);
      var nBeats = C.beatsIn(doc, stop);
      if (nBeats) {
        var beat = Math.min(nBeats - 1, Math.floor(state.progress * nBeats));
        if (beat !== state.lastBeat) {
          state.lastBeat = beat; clickSound(beat % (grid.subdivisions || 1) === 0);
          drawBeats(beat % (grid.subdivisions || 1));
          if (beat % (grid.subdivisions || 1) === 0) resyncClip();
        }
      } else {
        var remaining = total * (1 - state.progress), whole = Math.ceil(remaining);
        var m = stop.step.duration, byReps = m.unit !== "second" && m.unit !== "minute" && state.settings.pace !== "step";
        if (byReps) {
          var r = Math.min(Number(m.value) - 1, Math.floor(state.progress * Number(m.value)));
          if (r > state.lastRep) {                  /* a repetition begins (never twice: a phase nudge may step back) */
            state.lastRep = r; if (r > 0 && !spoken) rep(); resyncClip();
            emit("count", { k: r + 1, of: Number(m.value), step: stop.step.id, unitSeconds: C.unitSeconds(doc, stop, cfg()) });
          }
        } else if (whole !== state.lastWhole) {
          state.lastWhole = whole; if (whole >= 1 && whole <= 3 && !spoken) pip();
        }
      }
      paint();
      if (state.progress >= 1) {
        if (!go(state.i + 1, false, false, true)) { complete(); return; }
        changeTone();
        state.progress = Math.min(0.999, overrun / (C.stopSeconds(doc, stops[state.i], cfg()) || 1));
        fireVoice();
      }
      raf = requestAnimationFrame(tick);
    }
    function complete() {
      silence();
      state.finished = true; state.playing = false; state.waiting = false; cancelAnimationFrame(raf);
      state.view = "done"; finishTone(); syncWakeLock(); render(); emit("play", { running: false, finished: true });
    }
    var startGen = 0;                          /* a pause bumps it, so a start still loading does not run */
    function beginTimed() {
      if (state.starting || state.playing) return;
      state.starting = true; var startToken = ++startGen;
      emit("starting", {});                  /* inside the press: a script may unlock its audio now */
      state.mode = "timed"; state.totalSeconds = 0;
      go(0, false, true); state.view = "step";
      ensureAudio();
      var begin = function () { if (startToken !== startGen) return; state.starting = false; if (state.playing) return; beginLeadIn(state.i, COUNT_IN_SECONDS); startPlaying(true); };
      if (voiceOn()) {                       /* the clips are decoded inside this press's audio context */
        status.textContent = S.voiceLoading;
        withTimeout(loadVoice(), 6000).then(function () { if (startToken === startGen) status.textContent = ""; begin(); });
      } else begin();
    }
    function startPlaying(keepCountIn) {
      ensureAudio();                       /* inside the press: iOS needs a gesture */
      if (state.view !== "step") { state.view = "step"; }
      if (state.finished) { state.finished = false; go(0); }
      if (!keepCountIn) state.countIn = 0;
      state.playing = true; state.paused = false; last = performance.now(); syncWakeLock(); render(); applyMotion(true); emit("play", { running: true }); raf = requestAnimationFrame(tick);
    }
    function stopPlaying() {
      silence();
      state.playing = false; state.waiting = false; cancelAnimationFrame(raf); state.countIn = 0; syncWakeLock();
      state.paused = state.mode === "timed" && !state.finished; render(); applyMotion(false); emit("play", { running: false });
    }
    function togglePlay() {
      if (state.starting) return;                    /* the voice is loading: a press now would skip the count-in */
      if (state.stillHeld) { state.stillHeld = false; emit("still", { still: false }); }   /* the viewer's own press wins over a held stillness, and says so */
      if (state.playing && state.waiting) {          /* "Ready": move on, keep running */
        state.waiting = false; state.waited = 0;
        if (!go(state.i + 1, false, true)) { complete(); return; }
        if (voiceOn()) beginLeadIn(state.i, V.VOICE.readyCountIn); else changeTone();
        render(); last = performance.now(); raf = requestAnimationFrame(tick); return;
      }
      state.playing ? stopPlaying() : startPlaying();
    }
    function toggleMode() {
      if (state.playing) stopPlaying();
      state.mode = state.mode === "timed" ? "manual" : "timed";
      state.paused = false;
      if (state.view === "overview") state.view = "step";
      render(); applyMotion(false);
    }

    /* ── keys and swipe ───────────────────────────────────────── */
    document.addEventListener("keydown", function (e) {
      if (/^(INPUT|SELECT|TEXTAREA)$/.test((e.target || {}).tagName)) return;
      if (e.key === "Escape" && state.sheet) { closeSheet(); return; }
      if (state.view !== "step") return;
      if (e.key === "ArrowRight" || e.key === "ArrowDown") { advance(1, true); e.preventDefault(); }
      else if (e.key === "ArrowLeft" || e.key === "ArrowUp") { pressPrevious(); e.preventDefault(); }
      else if (e.key === " " && state.mode === "timed" && !/^(BUTTON|A|SUMMARY)$/.test((e.target || {}).tagName)) { togglePlay(); e.preventDefault(); }
      else if (e.key === "t") toggleMode();
    });
    var x0 = null, y0 = null;
    stage.addEventListener("touchstart", function (e) { x0 = e.touches[0].clientX; y0 = e.touches[0].clientY; }, { passive: true });
    stage.addEventListener("touchend", function (e) {
      /* a sweaty thumb in a pocket must not skip a step mid-set: no swipes while the clock runs */
      if (x0 === null || state.view !== "step" || (state.mode === "timed" && state.playing)) return;
      var dx = e.changedTouches[0].clientX - x0, dy = e.changedTouches[0].clientY - y0; x0 = null;
      if (Math.abs(dx) > 50 && Math.abs(dx) > Math.abs(dy) * 1.5) advance(dx < 0 ? 1 : -1, true);
    }, { passive: true });

    /* ── a pace from outside ─────────────────────────────────── */
    function switchRow(label, checked, onchange) {
      var box = el("input", { type: "checkbox", role: "switch" });
      box.checked = !!checked;
      box.addEventListener("change", function () { onchange(box.checked); });
      return { row: el("label", { class: "field" }, [el("span", { text: label }), box]), box: box };
    }
    var paceHeld = null, paceLatest = null, phaseAt = null, followRow = null;
    function followOn() { return registered.length > 0 && !!prefs.followSource; }
    function cfg() { return C.effectiveSettings(state.settings, followOn() ? paceHeld : null, true); }
    var phaseDone = null, phaseTime = 0;
    function applyPhase(stop) {
      var at = phaseAt; phaseAt = null;
      if (at === phaseDone || !followOn() || !C.paceApplies(doc, stop, state.settings) || !state.playing || state.waiting || state.countIn > 0) return;
      var unit = C.unitSeconds(doc, stop, cfg()), n = Number(stop.step.duration.value), now = performance.now();
      if (!unit || now - phaseTime < unit * 1000 || at > now) return;        /* once per repetition, one sample once, never from the future */
      var d = C.phaseShift(state.progress, n, unit, (now - at) / 1000);
      phaseDone = at; phaseTime = now;
      if (!d) return;
      var floor = Math.floor(state.progress * n) / n;                       /* never back across a repetition already counted */
      state.progress = Math.max(floor, Math.min(0.999, state.progress + d));
    }
    function repaceNow() { syncClip(); if (state.playing && !state.waiting && state.countIn <= 0) beginVoice(); }
    function snapshot() {
      var s = stops[state.i], v = mainVideo();
      var media = s ? C.listMedia(s.step)[0] : null;
      var kind = s ? C.stepKind(s) : null;
      return { ready: true, commands: COMMANDS.slice(), view: state.view, mode: state.mode, running: state.playing && state.countIn <= 0 && !state.waiting, playing: state.playing, still: !!state.stillHeld,
        step: s ? { id: s.step.id, title: s.step.name, kind: kind, reps: kind === "reps" ? Number(s.step.duration.value) : null, index: state.i, of: stops.length } : null,
        demoSecondsPerRep: (v && v._cycle) || (media && media.cycle) || null,
        unitSeconds: s ? C.unitSeconds(doc, s, cfg()) : null,
        sources: registered.length, follow: followOn(), pace: paceHeld ? { secondsPerRep: paceHeld.secondsPerRep, confidence: paceHeld.confidence } : null };
    }
    /* the host's transport verbs: each calls what the matching button or key calls */
    function command(name, arg) {
      if (name === "play") {
        if (state.starting || state.playing) return false;     /* a second "play" while the voice loads must not skip the count-in, and did nothing */
        if (state.view === "overview" || state.view === "done") { beginTimed(); return true; }
        if (state.mode !== "timed") return false;
        togglePlay(); return true;
      }
      if (name === "pause") {
        if (state.starting) {                  /* cancel a start that is loading its voice: back to where Start is */
          startGen++; state.starting = false; if (state.playing) stopPlaying();
          state.view = "overview"; status.textContent = ""; render(); emit("play", { running: false, cancelled: true }); return true;
        }
        var held = state.stillHeld;
        if (held) { state.stillHeld = false; emit("still", { still: false }); }   /* the host's pause wins over a held stillness */
        if (state.playing) { stopPlaying(); return true; }
        return !!held;
      }
      if (state.view !== "step") return false;
      if (name === "next") {
        if (state.playing && state.waiting && state.i >= stops.length - 1) { togglePlay(); return true; }   /* "Ready" on the last step: what its button does, so a host can finish the routine */
        return advance(1, true) !== false;   /* false at the last step */
      }
      if (name === "prev") { pressPrevious(); return true; }
      if (name === "goto") {
        var i = typeof arg === "number" ? arg : (typeof arg === "string" && /^[0-9]+$/.test(arg) ? Number(arg) : NaN);
        if (!isFinite(i) || i % 1 !== 0 || i < 0 || i >= stops.length) return false;
        go(i, true); return true;
      }
      return false;
    }
    var stillBy = {};
    function applyStill() {
      var want = followOn() && Object.keys(stillBy).length > 0;
      if (want && !state.stillHeld && state.mode === "timed" && state.playing && !state.waiting && state.countIn <= 0) {
        state.stillHeld = true; stopPlaying(); emit("still", { still: true });
      } else if (!want && state.stillHeld) {
        state.stillHeld = false; startPlaying(); emit("still", { still: false });
      }
    }
    function setFollow(on) { prefs.followSource = on; savePrefs(); if (followRow) followRow.box.checked = on; applyStill(); repaceNow(); emit("follow", { follow: followOn() }); }
    impl = {
      state: snapshot,
      command: command,
      home: setHome,
      slot: function (group) { return group === "pace" ? paceSlot : soundSlot; },
      mount: function (h) {
        if (!followRow) {
          followRow = switchRow(h.label || S.followSource, prefs.followSource, setFollow);
          paceSlot.appendChild(followRow.row);
        }
        h.queue.splice(0).forEach(function (q) {
          if (q.proxy.gone) return;
          q.proxy.real = impl.addSwitch(h, q.spec); q.proxy.real.set(q.proxy.want);
        });
        if (h.pending) { var p = h.pending; h.pending = null; impl.pace(h, p); }
        if (h.pendingStill !== undefined) { var st = h.pendingStill; h.pendingStill = undefined; impl.still(h, st); }
        repaceNow();
        emit("source", { id: h.id, registered: true });
      },
      still: function (h, on) { if (on) stillBy[h.id] = true; else delete stillBy[h.id]; applyStill(); },
      unmount: function (h) {
        h.rows.splice(0).forEach(function (r) { r.remove(); });
        delete stillBy[h.id]; applyStill();
        if (!registered.length) {
          if (followRow) { followRow.row.remove(); followRow = null; }
          paceHeld = paceLatest = null; phaseAt = null;       /* no source left: the viewer's own tempo */
          repaceNow(); emit("follow", { follow: false });
        }
        emit("source", { id: h.id, registered: false });
      },
      addSwitch: function (h, spec) {
        var sp = spec || {}, key = sp.id ? "x:" + h.id + ":" + sp.id : null;
        var on = key && prefs[key] !== undefined ? !!prefs[key] : sp.checked !== false;
        var r = switchRow(sp.label || "", on, function (v) { if (key) { prefs[key] = v; savePrefs(); } if (sp.onchange) sp.onchange(v); });
        (sp.group === "pace" ? paceSlot : soundSlot).appendChild(r.row);
        var handleOut = { set: function (v) { r.box.checked = !!v; }, get: function () { return r.box.checked; }, remove: function () { r.row.remove(); } };
        h.rows.push(handleOut); return handleOut;
      },
      pace: function (h, sample) {
        var held = C.acceptPace(paceLatest, sample);
        if (held === paceLatest) return;                 /* silent, unsure or out of range: the last pace holds */
        paceLatest = held;
        if (followOn() && held.at !== null) phaseAt = held.at;
        if (!paceHeld || C.paceDiffers(held, paceHeld)) {
          paceHeld = held;
          if (followOn()) repaceNow();
          emit("pace", { secondsPerRep: held.secondsPerRep, confidence: held.confidence, applied: followOn() });
        }
      }
    };
    registered.slice().forEach(function (h) { impl.mount(h); });
    setHome(homeSpec);

    window.player = { advance: advance, go: go, state: state, stops: stops, spoken: spoken, prefs: prefs };
    render();
    commandQueue.splice(0).forEach(function (c) {      /* in order, before "ready", each on its own: one that throws stops nothing */
      try { command(c[0], c[1]); } catch (e) { if (window.console) console.error(e); }
    });
    emit("ready", snapshot());
  }
})();
