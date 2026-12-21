/* paces flow player: the voice schedule (pure, no DOM, no audio). Given what
 * a stop looks like (its length, its counted units) and the lengths of the
 * pre-generated clips, it says WHEN each clip starts, so that voices never
 * overlap: the only overlap allowed is one cue over one count. The player
 * plays what this returns; node tests run it.
 *
 * Layers: counts (numbers), names (steps, rounds), cues (how to do it well).
 * Clip ids are shared with paces/voice.py: n:<k>, name:<step id>,
 * round:<r>:<of>, cue:<cue id>. */
(function (root) {
  "use strict";

  /* Every number the schedule uses, in seconds (or a ratio), in one place. */
  var VOICE = {
    gap: 0.2,            /* between a count and the next clip */
    cueGap: 0.6,         /* between two cues: the voice breathes */
    endMargin: 0.3,      /* an announcement ends this long before the next stop */
    minCountUnit: 0.9,   /* below this a unit is too short to say every number */
    sparseEvery: 5,      /* ... so say every Nth, and the last three */
    countFrom: 3,        /* "three, two, one" before a count-in or a timed end */
    firstCountIn: 5, readyCountIn: 3, maxCountIn: 9,
    maxCues: 3,          /* in-step cues per stop: the voice is not a chatterbox */
    duck: 0.35,          /* gain of a cue while a count is spoken over it */
    duckIn: 0.02,        /* time constant of the dip: quick, so the count is heard at once */
    duckOut: 0.05,       /* time constant of the return: a little slower, so it is not a pop */
    duckForDefault: 0.5, /* how long a cue that starts under a count stays low if the plan does not say */
    countPad: 0.15,      /* a unit must hold the longest count clip plus this to say every number */
    leadTail: 0.4        /* silence kept after "three, two, one" in a lead-in */
  };

  function countId(k) { return "n:" + k; }
  function nameId(step) { return "name:" + step.id; }
  function roundId(r, of) { return "round:" + r + ":" + of; }
  function cueId(cue) { return "cue:" + cue.id; }

  function dur(clips, id) { var c = clips[id]; return c && c.dur > 0 ? c.dur : 0; }

  /* Which cues are spoken on pass `round` (1-based). Cautions every pass; the
   * set-up cues (kinds in strings.kindFirst) and the others in full on the first
   * pass; later passes add ONE other cue in turn, faults and breath first,
   * because that is where form breaks down. Notices are never spoken.
   * Returns [{cue, early}] in speaking order; `early` ones belong before rep 1. */
  function pickCues(cues, strings, round) {
    var notice = strings.noticeKinds || [], caution = strings.cautionKinds || [], first = strings.kindFirst || [];
    var spoken = cues.filter(function (c) { return notice.indexOf(c.kind) < 0; });
    var cautions = spoken.filter(function (c) { return caution.indexOf(c.kind) >= 0; });
    var setups = spoken.filter(function (c) { return first.indexOf(c.kind) >= 0 && caution.indexOf(c.kind) < 0; });
    var others = spoken.filter(function (c) { return cautions.indexOf(c) < 0 && setups.indexOf(c) < 0; });
    var chosen;
    if (!round || round <= 1) chosen = setups.concat(others);
    else if (!others.length) chosen = [];
    else {
      var lead = others.filter(function (c) { return c.kind === "fault" || c.kind === "breath"; });
      var order = lead.concat(others.filter(function (c) { return lead.indexOf(c) < 0; }));
      chosen = [order[(round - 2) % order.length]];
    }
    return cautions.map(function (c) { return { cue: c, early: true }; })
      .concat(chosen.map(function (c) { return { cue: c, early: setups.indexOf(c) >= 0 }; }));
  }

  /* The counts of a stop, as [{t, id}] in stop time (seconds from its start). */
  function countEvents(o) {
    var out = [], n = o.n, unit = o.unit;
    if (!o.counts) return out;
    if (unit) {
      var longest = 0;
      for (var q = 1; q <= n; q++) longest = Math.max(longest, dur(o.clips || {}, countId(q)));
      var roomy = unit >= Math.max(VOICE.minCountUnit, longest + VOICE.countPad);
      for (var k = 0; k < n; k++) {
        if (roomy || (k + 1) % VOICE.sparseEvery === 0 || k >= n - VOICE.countFrom)
          out.push({ t: k * unit, id: countId(k + 1) });
      }
    } else if (o.total && o.total >= 2 * VOICE.countFrom) {
      for (var j = VOICE.countFrom; j >= 1; j--) out.push({ t: o.total - j, id: countId(j) });
    }
    return out;
  }

  /* Plan one stop. Input:
   *   total, unit, n      the stop's length, seconds per counted unit (or null), units
   *   counts, cues        switches for the layers (names are about `ahead`)
   *   clips               {id: {dur}} from the manifest
   *   cueList             [{id, early}] from pickCues, ids already as clip ids
   *   ahead               [{id, layer}] announced at the end: the next stop's name, ...
   * Returns {events: [{t, id, layer, dur, duck}], dropped: [{id, why}]}. */
  function planStop(o) {
    var clips = o.clips || {}, events = [], dropped = [];
    var counts = countEvents(o).filter(function (c) {
      if (dur(clips, c.id)) return true;
      dropped.push({ id: c.id, why: "no clip" }); return false;
    }).map(function (c) { return { t: c.t, id: c.id, d: dur(clips, c.id) }; });
    counts.forEach(function (c) { events.push({ t: c.t, id: c.id, layer: "counts", dur: c.d }); });

    /* the announcement of what comes next: after the last count, ending before the boundary */
    var lastEnd = counts.reduce(function (m, c) { return Math.max(m, c.t + c.d); }, 0);
    var announceAt = o.total;
    var items = (o.ahead || []).filter(function (a) {
      if (dur(clips, a.id)) return true;
      dropped.push({ id: a.id, why: "no clip" }); return false;
    });
    if (o.total && items.length) {
      var need = function (list) { return list.reduce(function (sum, a) { return sum + dur(clips, a.id); }, 0) + Math.max(0, list.length - 1) * VOICE.gap; };
      /* free gaps: after each count, before the next one; the last runs to the boundary */
      var sorted = counts.slice().sort(function (x, y) { return x.t - y.t; });
      var gaps = [];
      sorted.forEach(function (c, i) {
        var from = c.t + c.d + VOICE.gap, to = i + 1 < sorted.length ? sorted[i + 1].t - VOICE.gap : o.total - VOICE.endMargin;
        gaps.push([from, to]);
      });
      if (!sorted.length) gaps.push([0, o.total - VOICE.endMargin]);
      else if (sorted[0].t > VOICE.gap) gaps.unshift([0, sorted[0].t - VOICE.gap]);
      /* what to give up first when it does not fit: cues, then the round, last the name */
      var weight = function (a) { return a.layer === "cues" ? 0 : /^round:/.test(a.id) ? 1 : 2; };
      var placed = null;
      while (items.length && !placed) {
        for (var gi = gaps.length - 1; gi >= 0 && !placed; gi--) {
          var room = gaps[gi][1] - gaps[gi][0], n2 = need(items);
          if (room >= n2) placed = { at: gaps[gi][1] - n2, list: items.slice() };
        }
        if (!placed) {
          var worst = items.reduce(function (w, a) { return weight(a) < weight(w) || (weight(a) === weight(w) && items.indexOf(a) > items.indexOf(w)) ? a : w; }, items[0]);
          items.splice(items.indexOf(worst), 1);
          dropped.push({ id: worst.id, why: "no gap" });
        }
      }
      if (placed) {
        var t = placed.at;
        announceAt = t;
        placed.list.forEach(function (a) {
          events.push({ t: t, id: a.id, layer: a.layer, dur: dur(clips, a.id), stop: a.stop });
          t += dur(clips, a.id) + VOICE.gap;
        });
      }
    }

    /* cues: in order, from just after the first count, in free gaps; at most one count under a cue */
    if (o.cues && o.total) {
      var limit = announceAt - VOICE.gap;
      var cur = counts.length && counts[0].t === 0 ? counts[0].d + VOICE.gap : 0;
      var placed = 0;
      (o.cueList || []).forEach(function (c) {
        var d = dur(clips, c.id);
        if (!d) { dropped.push({ id: c.id, why: "no clip" }); return; }
        if (placed >= VOICE.maxCues) { dropped.push({ id: c.id, why: "enough said" }); return; }
        var starts = [cur].concat(counts.map(function (k) { return k.t + k.d + VOICE.gap; }))
          .filter(function (s) { return s >= cur; }).sort(function (a, b) { return a - b; });
        var at = null, over = 0;
        for (var i = 0; i < starts.length && at === null; i++) {
          var s = starts[i], e = s + d;
          var underC = counts.filter(function (k) { return k.t < e && k.t + k.d > s; });
          if (e <= limit && underC.length <= 1) { at = s; over = underC; }
        }
        if (at === null) { dropped.push({ id: c.id, why: "does not fit" }); return; }
        /* a count already sounding when the cue starts: start low and come up; one that starts
         * during the cue is ducked by the player when it plays */
        var sounding = over.filter(function (k) { return k.t <= at; })[0];
        events.push({ t: at, id: c.id, layer: "cues", dur: d, duck: !!sounding, duckFor: sounding ? sounding.t + sounding.d - at : 0 });
        placed += 1;
        /* one cue per gap between counts: the next waits until a count has been said */
        var after = counts.filter(function (k) { return k.t >= at + d; })[0];
        cur = Math.max(at + d + VOICE.cueGap, after ? after.t + after.d + VOICE.gap : 0);
      });
    }
    events.sort(function (a, b) { return a.t - b.t; });
    return { events: events, dropped: dropped };
  }

  /* Ducking as DATA (paces#93): the gain automation that keeps a count audible over a
   * cue, so a player only applies it to an AudioParam and node tests can run it.
   *   duckSteps({now, seconds, running})
   *     running  true: the clip is already sounding, so cancel what was scheduled and dip
   *              (`target`, `tau` = the exponential approach of setTargetAtTime);
   *     running  false: the clip is about to start under a count, so it starts low (`set`)
   *     seconds  how long the count sounds; then the gain comes back to 1. Missing, zero or
   *              negative: VOICE.duckForDefault (a dip that ended at once would be no dip).
   * Returns [{at, set}] and [{at, target, tau}] in order, `at` on the clock `now` is on;
   * the first step of a running clip carries `cancel: true`. */
  function duckSteps(o) {
    var now = o.now || 0, seconds = o.seconds > 0 ? o.seconds : VOICE.duckForDefault, steps = [];
    if (o.running) steps.push({ at: now, target: VOICE.duck, tau: VOICE.duckIn, cancel: true });
    else steps.push({ at: now, set: VOICE.duck });
    steps.push({ at: now + seconds, target: 1, tau: VOICE.duckOut });
    return steps;
  }

  /* Apply duckSteps to anything shaped like an AudioParam (cancelScheduledValues,
   * setValueAtTime, setTargetAtTime). */
  function applyDuck(param, steps) {
    steps.forEach(function (s) {
      if (s.cancel) param.cancelScheduledValues(s.at);
      if (s.set !== undefined) param.setValueAtTime(s.set, s.at);
      else param.setTargetAtTime(s.target, s.at, s.tau);
    });
  }

  /* The lead-in of a stop that has no stop before it to announce it (the first
   * one, or the one after a rest the learner ends): announcement items one after
   * another, then "three, two, one". Returns {countIn, events, dropped}; the count-in
   * is as long as the words need, at least `minLength`, at most VOICE.maxCountIn. */
  function planLeadIn(o) {
    var clips = o.clips || {}, events = [], dropped = [], t = VOICE.gap;
    var tail = VOICE.countFrom + VOICE.leadTail;
    (o.items || []).forEach(function (a) {
      var d = dur(clips, a.id);
      if (!d) { dropped.push({ id: a.id, why: "no clip" }); return; }
      if (t + d + tail > VOICE.maxCountIn) { dropped.push({ id: a.id, why: "count-in would be too long" }); return; }
      events.push({ t: t, id: a.id, layer: a.layer, dur: d, stop: a.stop }); t += d + VOICE.gap;
    });
    var length = Math.max(o.minLength || VOICE.firstCountIn, t + tail - VOICE.gap);
    if (o.counts) {
      for (var j = VOICE.countFrom; j >= 1; j--) {
        var d2 = dur(clips, countId(j));
        if (d2) events.push({ t: length - j, id: countId(j), layer: "counts", dur: d2 });
      }
    }
    events.sort(function (a, b) { return a.t - b.t; });
    return { countIn: length, events: events, dropped: dropped };
  }

  var api = { VOICE: VOICE, countId: countId, nameId: nameId, roundId: roundId, cueId: cueId,
    pickCues: pickCues, planStop: planStop, planLeadIn: planLeadIn, countEvents: countEvents,
    duckSteps: duckSteps, applyDuck: applyDuck };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.PacesFlowVoice = api;
})(typeof self !== "undefined" ? self : this);
