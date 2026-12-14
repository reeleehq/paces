/* paces flow player: the pure part (no DOM). Loaded by index.html and by the
 * node tests. Everything here is a function of the document and the settings. */
(function (root) {
  "use strict";

  /* A decimal string ("7", "129.2") as a number. */
  function num(text) { return Number(text); }

  /* Expand the document into the ordered "stops" the player walks through.
   * A step with children cycles them `repeat` times (round r of n); a step
   * with no children and repeat > 1 is itself repeated. Each stop remembers
   * its top-level group (for the ribbon) and the chain of ancestors. */
  function buildStops(doc) {
    var stops = [];
    /* `heads`: the ancestors for which this stop is the first of a round, so
     * their own description and media are shown once per round, on that stop. */
    function walk(step, ctx, first) {
      var rounds = Math.max(1, step.repeat || 1);
      if (step.steps && step.steps.length) {
        for (var r = 1; r <= rounds; r++) {
          /* a rest BETWEEN the passes is not after the last one */
          var shown = step.steps.filter(function (child) {
            return !(r === rounds && hasTag(child, "between-passes"));
          });
          /* a learner counts stations: rests are not numbered */
          var stations = shown.filter(function (child) { return !isRest(child); });
          var seen = 0;
          shown.forEach(function (child, i) {
            var rest = isRest(child);
            if (!rest) seen += 1;
            var inner = { group: ctx.group, parents: ctx.parents.concat([step]),
              rounds: ctx.rounds.concat(rounds > 1 ? [{ step: step, round: r, of: rounds }] : []),
              pos: rest ? null : { n: seen, of: stations.length } };
            walk(child, inner, i === 0 ? (r === 1 ? first : []).concat([step]) : []);
          });
        }
      } else {
        for (var k = 1; k <= rounds; k++) {
          stops.push({
            step: step, group: ctx.group, parents: ctx.parents, heads: k === 1 ? first : [],
            pos: ctx.pos || null,
            rounds: ctx.rounds.concat(rounds > 1 ? [{ step: step, round: k, of: rounds }] : []),
            index: stops.length
          });
        }
      }
    }
    (doc.steps || []).forEach(function (step, g) {
      walk(step, { group: g, parents: [], rounds: [] }, []);
    });
    return stops;
  }

  /* A rest: led by the learner, or between the passes of a repeat, or tagged rest. */
  function isRest(step) {
    return hasTag(step, "learner-led") || hasTag(step, "between-passes") || hasTag(step, "rest");
  }

  function hasTag(step, tag) { return (step.tags || []).indexOf(tag) >= 0; }

  /* A step the learner leads has no fixed length: its duration is a
   * placeholder the clock ignores and counts do not show. */
  function isLearnerLed(step) { return hasTag(step, "learner-led"); }

  /* The grid applies to a measure when the document has a tempo and the
   * measure is in the grid's own unit. */
  function gridApplies(doc, measure) {
    var g = doc.metric;
    return !!(g && g.tempoBpm && g.unit === measure.unit);
  }

  /* THE CLOCK. Seconds a stop lasts, from the document and the viewer's
   * settings: {bpm, secondsPerRep, secondsPerStep, pace}. The document stores
   * no seconds, so:
   *   - a measure in the grid's unit lasts value x subdivisions beats at bpm;
   *   - a measure in seconds lasts that long;
   *   - anything else (reps, ...) lasts value x secondsPerRep, or, when the
   *     viewer chose to pace by step, secondsPerStep.
   * Timed mode and its count-along are the only callers. A third mode that
   * advances on an external event does not call this at all: it calls
   * player.advance() when its event fires. */
  function stopSeconds(doc, stop, settings) {
    if (isLearnerLed(stop.step)) return null;     /* waits for the viewer */
    var m = stop.step.duration, value = num(m.value);
    if (gridApplies(doc, m)) {
      var bpm = settings.bpm || num(doc.metric.tempoBpm);
      return value * (doc.metric.subdivisions || 1) * 60 / bpm;
    }
    if (m.unit === "second") return value;
    if (m.unit === "minute") return value * 60;
    return settings.pace === "step" ? settings.secondsPerStep : value * settings.secondsPerRep;
  }

  /* "7 reps", "4 eights", "1 rep": the unit in the document's own words,
   * pluralised from the strings table. */
  function formatCount(step, strings) {
    return isLearnerLed(step) ? strings.learnerLed : formatMeasure(step.duration, strings);
  }

  function formatMeasure(m, strings) {
    var forms = (strings.units || {})[m.unit];
    var one = num(m.value) === 1;
    var word = forms ? (one ? forms[0] : forms[1]) : m.unit;
    return m.value + " " + word;
  }

  /* "round 2 of 3" from the strings template. */
  function formatRound(r, strings) {
    return strings.round.replace("{round}", r.round).replace("{of}", r.of);
  }

  /* Deep link into a source at a time, or null. */
  function deepLink(source, startSeconds) {
    if (!source) return null;
    var url;
    try { url = new URL(source.uri); } catch (e) { return null; }
    if (url.protocol !== "http:" && url.protocol !== "https:") return null;
    var host = url.hostname.replace(/^www\./, "");
    if (host === "youtu.be" || host === "youtube.com" || host === "m.youtube.com" || host === "music.youtube.com") {
      url.searchParams.set("t", String(Math.floor(startSeconds)));
    } else if (/\.(mp4|webm|mov|m4v|mp3|wav|ogg)$/i.test(url.pathname)) {
      url.hash = "t=" + Math.floor(startSeconds);   /* media fragment */
    }
    return url.toString();
  }

  /* Beats in a stop under the grid (value x subdivisions), or 0 without one. */
  function beatsIn(doc, stop) {
    var m = stop.step.duration;
    return gridApplies(doc, m) ? num(m.value) * (doc.metric.subdivisions || 1) : 0;
  }

  /* Cues that belong on a stop: anchored to the step or to an ancestor. */
  function cuesFor(doc, stop) {
    var ids = {};
    ids[stop.step.id] = true;
    stop.parents.forEach(function (p) { ids[p.id] = true; });
    return (doc.cues || []).filter(function (c) { return ids[c.anchor.step]; });
  }

  /* The artifact roles the player can show. The renderers document the same
   * three; a step with artifacts but none of these is reported at render time. */
  var SHOWN_ROLES = ["clip", "gif", "poster"];

  /* width / height of an artifact when the document says them, else null */
  function ratioOf(a) { return a.width && a.height ? a.width / a.height : null; }

  function stemOf(uri) { return uri.replace(/\.[^./]+$/, ""); }

  /* The poster of a clip: same file name, else same variant (start position
   * first, then document order), else none. */
  function posterFor(clip, posters) {
    var byName = posters.filter(function (q) { return stemOf(q.uri) === stemOf(clip.uri); })[0];
    if (byName) return byName;
    var variant = clip.attrs && clip.attrs.variant;
    if (!variant) return null;
    var same = posters.filter(function (q) { return q.attrs && q.attrs.variant === variant; });
    return same.filter(function (q) { return q.attrs.position === "start"; })[0] || same[0] || null;
  }

  /* Everything a step can show, main first. Each option is a looping clip with
   * its poster, or a gif, or a still. A clip's poster is the one with its file
   * name (a.mp4, a.jpg); else the poster of its attrs.variant, the start position
   * first (loop_video.mp4 and poster_start_video.jpg share only the variant).
   * Order: options
   * marked attrs.main, then document order. `label` is attrs.label, else the
   * source role the artifact came from, else null (the caller names it). */
  function listMedia(step) {
    var arts = (step.artifacts || []).filter(function (a) { return SHOWN_ROLES.indexOf(a.role) >= 0; });
    var posters = arts.filter(function (a) { return a.role === "poster"; });
    var used = {};
    var options = [];
    function label(a) { return (a.attrs && a.attrs.label) || a.derivedFrom || null; }
    arts.forEach(function (a) {
      if (a.role !== "clip") return;
      var p = posterFor(a, posters);
      if (p) used[p.uri] = true;
      /* one loop = one repetition unless attrs.cycles says the clip holds more */
      var cyc = Number(a.durationS) / (Number(a.attrs && a.attrs.cycles) || 1);
      options.push({ kind: "video", src: a.uri, mime: a.mime || "video/mp4", poster: p && p.uri, ratio: ratioOf(a),
        cycle: cyc > 0 ? cyc : null,
        label: label(a), main: !!(a.attrs && a.attrs.main), variant: a.attrs && a.attrs.variant });
    });
    arts.forEach(function (a) {
      if (a.role === "gif") options.push({ kind: "image", src: a.uri, ratio: ratioOf(a), label: label(a), main: !!(a.attrs && a.attrs.main), variant: a.attrs && a.attrs.variant });
    });
    arts.forEach(function (a) {
      if (a.role === "poster" && !used[a.uri]) options.push({ kind: "image", still: true, src: a.uri, label: label(a), main: !!(a.attrs && a.attrs.main) });
    });
    var mains = options.filter(function (o) { return o.main; });
    var rest = options.filter(function (o) { return !o.main; });
    return mains.concat(rest);
  }

  /* The versions a viewer can choose between: the loops (video, gif). Stills
   * are not choices; they are shown only when there is nothing that moves. */
  function choices(options) {
    var loops = options.filter(function (o) { return !o.still; });
    if (!loops.length) return options.slice(0, 1);
    /* one choice per variant: an mp4 and a gif of one variant are one choice,
     * and the player takes the video (the first loop of the variant) */
    var seen = {}, out = [];
    loops.forEach(function (o, i) {
      var key = o.variant || ("#" + i);
      if (seen[key] === undefined) { seen[key] = out.length; out.push(o); }
      else if (o.kind === "video" && out[seen[key]].kind !== "video") out[seen[key]] = o;
    });
    return out;
  }

  /* The routine's one colour (its mark), from a table of load colours: the load the steps
   * carry most often (attrs.load "16 kg") is snapped to the nearest load the table names in
   * the same unit, and its [fill, text-on-fill] pair returned; null when no step carries a
   * load the table can colour. The table is data (strings.loadColours), never the player's. */
  function parseLoad(text) {
    var m = /(\d+(?:\.\d+)?)\s*([a-z]+)\b/i.exec(String(text || ""));
    return m ? { n: Number(m[1]), unit: m[2].toLowerCase() } : null;
  }
  function markOf(doc, table) {
    var tally = {}, best = null;
    (function walk(steps) {
      (steps || []).forEach(function (st) {
        var l = parseLoad((st.attrs || {}).load);
        if (l) { var k = l.n + " " + l.unit; tally[k] = (tally[k] || 0) + 1; }
        walk(st.steps);
      });
    })(doc.steps);
    Object.keys(tally).forEach(function (k) { if (best === null || tally[k] > tally[best]) best = k; });
    if (best === null || !table) return null;
    var load = parseLoad(best), pick = null, gap = Infinity;
    Object.keys(table).forEach(function (key) {
      var l = parseLoad(key);
      if (!l || l.unit !== load.unit || !Array.isArray(table[key])) return;
      var d = Math.abs(l.n - load.n);
      if (d < gap) { gap = d; pick = table[key]; }
    });
    return pick;
  }

  /* A step's name as the step shows it, at glance size: without the first word of the
   * routine's title when the name repeats it ("Barbell squat" in "Barbell day" reads
   * "Squat"); unchanged otherwise. The outline and the voice keep the full name. */
  function shortName(name, title) {
    var lead = String(title || "").split(/\s+/)[0];
    var words = String(name || "").split(/\s+/);
    if (!lead || words.length < 2 || words[0].toLowerCase() !== lead.toLowerCase()) return name;
    var rest = words.slice(1).join(" ");
    return rest.charAt(0).toUpperCase() + rest.slice(1);
  }

  /* The dosage a step carries (attrs.load, attrs.effort), as one short line. */
  function dosage(step) {
    var a = step.attrs || {};
    return [a.load, a.effort].filter(Boolean).join(" · ");
  }

  /* The main medium of a step, or null. */
  function pickMedia(step) {
    var list = listMedia(step);
    return list.length ? list[0] : null;
  }

  /* Cues grouped by kind in reading order: kinds in strings.kindFirst (set-up),
   * then cautions (strings.cautionKinds), then the rest in first-seen order.
   * Returns [{kind, label, caution, cues}]; an unknown kind is labelled with
   * its own name. */
  function groupCues(cues, strings) {
    var noticeKinds = strings.noticeKinds || [];
    cues = cues.filter(function (c) { return noticeKinds.indexOf(c.kind) < 0; });
    var kinds = [];
    cues.forEach(function (c) { if (kinds.indexOf(c.kind) < 0) kinds.push(c.kind); });
    var cautions = strings.cautionKinds || [], first = strings.kindFirst || [];
    function rank(k) { return first.indexOf(k) >= 0 ? 0 : cautions.indexOf(k) >= 0 ? 1 : 2; }
    var order = kinds.map(function (k, i) { return { k: k, i: i }; })
      .sort(function (x, y) { return rank(x.k) - rank(y.k) || x.i - y.i; });
    return order.map(function (o) {
      return { kind: o.k, label: (strings.cueKinds || {})[o.k] || o.k, caution: cautions.indexOf(o.k) >= 0,
        cues: cues.filter(function (c) { return c.kind === o.k; }) };
    });
  }

  /* Notices (kinds in strings.noticeKinds) are information, not instructions:
   * shown apart from the cues. */
  function notices(cues, strings) {
    var kinds = strings.noticeKinds || [];
    return cues.filter(function (c) { return kinds.indexOf(c.kind) >= 0; });
  }

  /* What a learner counts about the routine: its rounds, its steps (rests are
   * not steps) and, when every step counts in one unit, the total of that unit. */
  function learnerCounts(doc, stops) {
    var rounds = 0, perRound = 0, steps = 0, units = {}, total = 0;
    stops.forEach(function (s) {
      s.rounds.forEach(function (r) { rounds = Math.max(rounds, r.of); });
      if (isRest(s.step)) return;
      steps += 1;
      units[s.step.duration.unit] = true; total += num(s.step.duration.value);
      if (s.pos && s.pos.n === s.pos.of && s.rounds.length && perRound === 0) perRound = s.pos.of;
    });
    var unitNames = Object.keys(units);
    return { rounds: rounds, steps: rounds > 1 && perRound ? perRound : steps,
      total: unitNames.length === 1 ? total : null, unit: unitNames.length === 1 ? unitNames[0] : null };
  }

  /* At most `max` cues to show up front: every caution first, then the rest in
   * reading order; the remainder is for a disclosure. */
  function headCues(groups, max) {
    var flat = [];
    groups.forEach(function (g) { g.cues.forEach(function (c) { flat.push({ cue: c, group: g }); }); });
    var cautions = flat.filter(function (x) { return x.group.caution; });
    var shown = cautions.length >= max ? cautions : cautions.concat(
      flat.filter(function (x) { return !x.group.caution; }).slice(0, max - cautions.length));
    var set = shown.map(function (x) { return x.cue; });
    return { shown: set, hidden: flat.length - shown.length };
  }

  /* Ribbon colour for group g of n: a ramp between two colours. */
  function groupColour(g, n, from, to) {
    var t = n <= 1 ? 0 : g / (n - 1), out = [];
    for (var i = 0; i < 3; i++) out.push(Math.round(from[i] + (to[i] - from[i]) * t));
    return "rgb(" + out.join(",") + ")";
  }

  /* ── the clip follows the count ───────────────────────────────── */

  /* Playback rates a browser plays well; outside them the clip keeps the
   * nearest rate and is re-started on the beat instead of drifting. */
  var RATE_LIMITS = [0.5, 2];

  /* Seconds one counted unit (a rep, a beat group) lasts, or null when the
   * stop is not counted in units (a step in seconds, a learner-led step). */
  function unitSeconds(doc, stop, settings) {
    var total = stopSeconds(doc, stop, settings), m = stop.step.duration;
    if (total === null || m.unit === "second" || m.unit === "minute") return null;
    var n = num(m.value);
    return n > 0 ? total / n : null;
  }

  /* playbackRate that makes one clip cycle span one unit: cycle / unit, clamped. */
  function clipRate(cycleSeconds, unitSecs, limits) {
    if (!(cycleSeconds > 0) || !(unitSecs > 0)) return 1;
    var lim = limits || RATE_LIMITS;
    return Math.min(lim[1], Math.max(lim[0], cycleSeconds / unitSecs));
  }

  /* Signed distance (seconds of clip time) of the clip's position from the
   * start of its cycle: 0 when a cycle begins exactly now. */
  function cycleOffset(currentTime, cycleSeconds) {
    if (!(cycleSeconds > 0)) return 0;
    var e = currentTime % cycleSeconds;
    return e > cycleSeconds / 2 ? e - cycleSeconds : e;
  }

  /* At a unit boundary: re-start the clip when its cycle is off the beat by
   * more than a tolerance (always the case when the rate was clamped). */
  function needsResync(currentTime, cycleSeconds) {
    return Math.abs(cycleOffset(currentTime, cycleSeconds)) > Math.max(0.12, 0.08 * cycleSeconds);
  }


  /* ── previous, like a media player ────────────────────────────────────────
   * Previous goes to the start of the current segment; when the segment has only
   * just started, or this is a second tap within windowSeconds of the last one,
   * it goes to the start of the previous segment. Next is always the next. */
  var PREVIOUS_WINDOW_SECONDS = 3;
  function previousTarget(index, elapsedSeconds, sinceLastTapSeconds, windowSeconds) {
    var w = windowSeconds === undefined ? PREVIOUS_WINDOW_SECONDS : windowSeconds;
    var recent = (elapsedSeconds >= 0 && elapsedSeconds < w) || (sinceLastTapSeconds >= 0 && sinceLastTapSeconds < w);
    return recent ? Math.max(0, index - 1) : index;
  }

  /* where in its cycle a clip is, when the count has run elapsed seconds into a
   * segment whose unit lasts unitSecs: a resume lands the loop in step with it */
  function clipPhase(elapsedSeconds, unitSecs, cycleSeconds) {
    if (!(unitSecs > 0) || !(cycleSeconds > 0) || !(elapsedSeconds >= 0)) return 0;
    return ((elapsedSeconds % unitSecs) / unitSecs) * cycleSeconds;
  }

  /* ── a pace that comes from outside ───────────────────────────────────────
   * A pace source (a tap, a wearable, anything a host script wires up) sends
   * seconds per repetition. These functions are the whole rule for what the
   * player does with it; with no pace they change nothing. */
  var PACE_LIMITS = [0.3, 60];       /* seconds per repetition a source may send */
  var PACE_MIN_CONFIDENCE = 0.5;     /* below this a sample is ignored (the last pace holds) */
  var PACE_TOLERANCE = 0.04;         /* a change smaller than this (relative) is not worth a replan */
  var PHASE_GAIN = 0.5, PHASE_MAX = 0.25;   /* a phase nudges the count by at most a quarter rep, half the gap */

  /* The pace to hold after a sample: the sample when it is usable, else the
   * pace held before (null before any usable sample). */
  function acceptPace(held, sample, opts) {
    var o = opts || {}, lim = o.limits || PACE_LIMITS, min = o.minConfidence === undefined ? PACE_MIN_CONFIDENCE : o.minConfidence;
    if (!sample) return held || null;
    var secs = Number(sample.secondsPerRep);
    var conf = sample.confidence === undefined || sample.confidence === null ? 1 : Number(sample.confidence);
    if (!(secs >= lim[0] && secs <= lim[1]) || !(conf >= min)) return held || null;
    var at = sample.at === null || sample.at === undefined || sample.at === "" ? NaN : Number(sample.at);
    return { secondsPerRep: secs, confidence: Math.min(1, conf), at: isFinite(at) ? at : null };
  }

  /* Has the pace moved enough to re-time the count? */
  function paceDiffers(a, b, tolerance) {
    if (!a || !b) return !!a !== !!b;
    var tol = tolerance === undefined ? PACE_TOLERANCE : tolerance;
    return Math.abs(a.secondsPerRep - b.secondsPerRep) / b.secondsPerRep >= tol;
  }

  /* The settings the count runs on: the viewer's own, with the held pace in
   * place of seconds per rep when following a source and pacing by rep. */
  function effectiveSettings(settings, pace, follow) {
    if (!pace || !follow || settings.pace === "step") return settings;
    return Object.assign({}, settings, { secondsPerRep: pace.secondsPerRep });
  }

  /* How far (as a fraction of the whole step) to move the count so that its
   * repetition boundaries line up with a source's: `sinceRep` is the seconds
   * since the source's last repetition, `progress` and `n` the position in the
   * step and its repetitions, `unit` the seconds one repetition lasts. The
   * correction is partial and bounded, so a wrong phase cannot skip a count. */
  function phaseShift(progress, n, unit, sinceRep, opts) {
    if (!(n > 0) || !(unit > 0) || !(sinceRep >= 0)) return 0;
    var o = opts || {}, gain = o.gain === undefined ? PHASE_GAIN : o.gain, max = o.max === undefined ? PHASE_MAX : o.max;
    var mine = (progress * n) % 1, theirs = (sinceRep / unit) % 1;
    var d = theirs - mine; d -= Math.round(d);                  /* shortest way round, in repetitions */
    var move = Math.max(-max, Math.min(max, d * gain));
    return move / n;
  }

  /* Does an outside pace steer this stop? Only repetition steps counted by the
   * viewer's tempo: not a step on the beat grid, not a step paced by its length. */
  function paceApplies(doc, stop, settings) {
    return stepKind(stop) === "reps" && !gridApplies(doc, stop.step.duration) && settings.pace !== "step";
  }

  /* A note as the overview shows it: its words, the quote behind it, and the label that
   * says whose words they are ("" when nobody's: a plain string, or a speaker the strings
   * do not name). paces#112, #115. */
  function noteView(n, S) {
    if (typeof n === "string") return { who: "", text: n, quote: "" };
    var strings = S || {}, quote = n.quote || null;
    var who = n.authority === "drafted" ? (strings.noteDrafted || "")
      : (quote && quote.by && (strings.noteBy || {})[quote.by]) || "";
    if (who && n.authority === "applied") who = (strings.noteApplied || "{who}").split("{who}").join(who);
    return { who: who, text: n.text, quote: quote ? quote.text : "" };
  }

  /* What kind of step is this, for a script that watches the player. */
  function stepKind(stop) {
    if (isLearnerLed(stop.step)) return "learner-led";
    var u = stop.step.duration.unit;
    return u === "second" || u === "minute" ? "timed" : "reps";
  }

  var api = { buildStops: buildStops, stopSeconds: stopSeconds, gridApplies: gridApplies,
    formatMeasure: formatMeasure, formatCount: formatCount, isLearnerLed: isLearnerLed,
    listMedia: listMedia, markOf: markOf, shortName: shortName, notices: notices, learnerCounts: learnerCounts, choices: choices, dosage: dosage, isRest: isRest, groupCues: groupCues, headCues: headCues, SHOWN_ROLES: SHOWN_ROLES, formatRound: formatRound, deepLink: deepLink,
    cuesFor: cuesFor, beatsIn: beatsIn, unitSeconds: unitSeconds, clipRate: clipRate, cycleOffset: cycleOffset, needsResync: needsResync, previousTarget: previousTarget, clipPhase: clipPhase, PREVIOUS_WINDOW_SECONDS: PREVIOUS_WINDOW_SECONDS, RATE_LIMITS: RATE_LIMITS, pickMedia: pickMedia, groupColour: groupColour,
    acceptPace: acceptPace, paceDiffers: paceDiffers, effectiveSettings: effectiveSettings, phaseShift: phaseShift, paceApplies: paceApplies, stepKind: stepKind, noteView: noteView,
    PACE_LIMITS: PACE_LIMITS, PACE_MIN_CONFIDENCE: PACE_MIN_CONFIDENCE, PACE_TOLERANCE: PACE_TOLERANCE };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.PacesFlowCore = api;
})(typeof self !== "undefined" ? self : this);
