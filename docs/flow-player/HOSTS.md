# Driving the flow player from a script

The flow player publishes its state to scripts on the page and accepts a pace from outside, so a tap, a wearable or any sensor can set how fast the count, the spoken numbers and the demonstration clip run. With no script registered the player is exactly what it was.

## Adding a script

Render with `companions=["my-source.js"]` (Python: `render_flow(doc, out, companions=[...])`), or add the file yourself: put a `companions.json` beside `index.html` containing `{"scripts": ["my-source.js"]}` and add `"companions": "companions.json"` to `strings.json`. The page loads the listed scripts, in order, after the player has started. A folder without that entry requests nothing extra. A script may also be inlined in the page by any other means: `window.pacesFlow` exists before the player starts, and calls made before it is ready are kept and applied when it is.

The smallest working example, a tap tempo, is [`tap-source.js`](tap-source.js): press `r` (or tap the big count) on each repetition.

## `window.pacesFlow`

| | |
|---|---|
| `state()` | `{ready, view, mode, running, playing, step, demoSecondsPerRep, unitSeconds, sources, follow, pace}`. `step` is `{id, title, kind, reps, index, of}` with `kind` one of `reps`, `timed`, `learner-led`. `demoSecondsPerRep` is the length of one cycle of the demonstration clip (null when there is none); `unitSeconds` the seconds one repetition lasts at the moment (null for a timed or learner-led step); `pace` the pace being held, or null. |
| `on(name, cb)` / `off(name, cb)` | Events below. `on` returns an unsubscribe function. |
| `registerSource({id, label})` | Returns a handle. `label` names the switch (default "Follow me"). |

Events: `starting` (synchronously inside the press that starts a run: unlock audio here), `ready` (state), `step` (state, on every step change), `play` (`{running}`), `count` (`{k, of, step, unitSeconds}` when repetition `k` of `of` begins), `pace` (`{secondsPerRep, confidence, applied}`), `follow` (`{follow}`), `source` (`{id, registered}`).

## A pace source

`handle.pace({secondsPerRep, at, confidence})`, as often as you like:

- `secondsPerRep`: seconds one repetition takes, between 0.3 and 60.
- `at` (optional): `performance.now()` of the last repetition. When given, the count nudges toward your repetitions (at most a quarter of a repetition at a time, so a wrong phase never skips a count).
- `confidence` (optional, 0 to 1, default 1): below 0.5 a sample is ignored.

The player runs the count, the voice plan and the clip at that pace, inside the limits it already has (the clip's rate stays between 0.5 and 2). Until a usable sample arrives it runs at the viewer's own tempo; a source that goes quiet changes nothing, the last pace holds; a step on the beat grid, a timed step, and every step while the viewer's "Pace by" is set to step length ignore it.

A registered source adds one switch, **Follow me**, to the Pace group, on by default and remembered for the viewer, per routine. Turning it off returns the viewer's own tempo at once.

## Standing still

`handle.still(true)` tells the player the followed person has stopped; `handle.still(false)`, that they move again. While still, the count, the voice and the clip wait exactly as for a pause, and on `still(false)` they resume in step. It acts only while **Follow me** is on and a timed run is counting (not the count-in, not a learner-led wait), and a pause or play the viewer presses wins: it clears the hold. Several sources hold while any of them is still; a source that unregisters lets go. `pacesFlow.state().still` and the `still` event (`{still}`) report it. A host that wants to know whether the page offers it checks `typeof handle.still === "function"`. The interface `version` stays 1: this only adds a method.

## Transport: play, pause, next, prev

A host that drives the player from another input (voice, a gesture, a pedal, a remote) calls `pacesFlow.play()`, `pause()`, `next()`, `prev()` and `goto(index)` (a whole number from 0), or the one entry point `pacesFlow.command(name, arg)`. They call what the player's own buttons and keys call, so a command emits the same `play` and `step` events (`pacesFlow.state().commands` lists the names, for a generic input mapper). Each returns whether it did something:

- `play`: the Start button on the overview or the done view (with its count-in), the Play button on a step; false in manual mode (there is no timed run to start) and while a learner-led step waits for "Ready" (use `next`); a second `play` while the voice is still loading, or on a run that is going, returns false: it did nothing. A `play` that releases a held stillness emits `still` with `{still: false}`, as `pause` does.
- `pause`: stops a run, cancels a start that is loading its voice (back to the overview, with a `play` event `{running: false, cancelled: true}`; a viewer's own Play press during that load is ignored), and clears a held stillness (the host's pause wins, as the viewer's press does); false when nothing was running.
- `next`, `prev`, `goto`: only on a step view (`next` on the last learner-led step while it waits for "Ready" does what the Ready button does and finishes the routine), and `goto` only for an index in range; `next` on the last step is false (the Next button finishes the routine). `prev` is the player's own "start of this step, then the one before".

Calls made before the player is ready are kept and applied, in order, just before `ready` is emitted (each on its own: one that throws is logged and the rest still run); they return true for "kept", not for the outcome. Some browsers only let sound start after a viewer gesture, so a `play` that no press led to may run the count without sound until the viewer has pressed Start or Play once. The interface `version` stays 1: this only adds methods and a `commands` field, as `still` did. A host checks `typeof pacesFlow.next === "function"`.

```js
// a keyboard layer, a foot pedal, or acture-live keywords all reduce to this
pacesFlow.on("ready", () => spoken.on("next", () => pacesFlow.next()));
```

## Extra switches

`pacesFlow.home({href, label})` names where "back" goes (the list a host shows its routines in): the player puts a back link at the left of its top row, opened in the top window. Without it there is none. Call it any time; before the player is ready it is kept.

`handle.addSwitch({id, label, checked, group, onchange})` adds a row to the Sound group (`group: "pace"` for the Pace group), with the player's own switch and row height. The value is remembered for the viewer, per routine, when `id` is given. It returns `{set(v), get(), remove()}`. `handle.slot("sound" | "pace")` returns the container, for a control that is not a switch (null before `ready`: use `on("ready")`). `handle.unregister()` removes the source's switches and, when no source is left, the pace: the viewer's own tempo returns.

## Limits of the contract

One held pace, shared by all sources (the last sample wins) and one "Follow me" switch. Companions are loaded from the same origin only. The pace steers repetition steps; beat-grid tempo, a stage slot and voice events are not part of version 1.


Version 1. The names above are the interface; new fields may be added to `state()` and events, none removed without a version bump (`pacesFlow.version`).
