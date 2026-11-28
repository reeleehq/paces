/* Reference pace source for the flow player: tap a key (r) or the big count on
 * every repetition, and the count, the voice and the clip follow your pace.
 * Also the smallest example of a companion script (see HOSTS.md). */
(function () {
  var flow = window.pacesFlow;
  if (!flow) return;
  var source = flow.registerSource({ id: "tap", label: "Follow my taps" });
  var taps = [];
  function tap() {
    var now = performance.now();
    if (taps.length && now - taps[taps.length - 1] > 4000) taps = [];   /* a long pause starts over */
    taps.push(now);
    taps = taps.slice(-6);
    if (taps.length < 3) return;                                        /* two gaps before a pace */
    var gaps = [];
    for (var i = 1; i < taps.length; i++) gaps.push((taps[i] - taps[i - 1]) / 1000);
    var mean = gaps.reduce(function (a, b) { return a + b; }, 0) / gaps.length;
    var spread = Math.sqrt(gaps.reduce(function (a, g) { return a + (g - mean) * (g - mean); }, 0) / gaps.length);
    source.pace({ secondsPerRep: mean, at: now, confidence: Math.max(0, 1 - 2 * spread / mean) });
  }
  document.addEventListener("keydown", function (e) {
    if (e.key === "r" && !/^(INPUT|SELECT|TEXTAREA)$/.test((e.target || {}).tagName)) tap();
  });
  document.addEventListener("pointerdown", function (e) {
    if (e.target.closest && e.target.closest("[data-big]")) tap();
  });
})();
