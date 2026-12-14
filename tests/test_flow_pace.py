"""A pace that comes from outside the flow player.

- ``flow-core.js`` under node: the rules for what the player does with a pace
  (accept, hold, ignore, the count's settings, the phase nudge). The property
  that matters: with no pace, the settings are exactly the viewer's own.
- The page (playwright, skipped where there is no browser): the reference tap
  source registers, adds one switch, the count follows it, the switch turns it
  off again, and a folder with no companions is exactly as before and asks for
  nothing extra.
"""

from __future__ import annotations

import functools
import http.server
import json
import shutil
import subprocess
import threading
import warnings
from pathlib import Path

import pytest

from paces.model import Cue, Anchor, Measure, Step, StepDocument
from paces.render_flow import render_flow

FLOW = Path(__file__).resolve().parents[1] / "paces" / "data" / "flow"
TAP = Path(__file__).resolve().parents[1] / "docs" / "flow-player" / "tap-source.js"
node = shutil.which("node")
needs_node = pytest.mark.skipif(node is None, reason="node is not installed")


def _js(expression: str):
    script = (
        f"const C = require({json.dumps(str(FLOW / 'flow-core.js'))});"
        f"console.log(JSON.stringify({expression}));"
    )
    out = subprocess.run([node, "-e", script], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


@needs_node
def test_a_usable_sample_is_held_and_an_unusable_one_leaves_the_held_pace():
    held = _js("C.acceptPace(null, {secondsPerRep: 2, confidence: 0.9, at: 5})")
    assert held == {"secondsPerRep": 2, "confidence": 0.9, "at": 5}
    for bad in (
        "{secondsPerRep: 2, confidence: 0.2}",  # unsure
        "{secondsPerRep: 0.01}",  # impossible
        "{secondsPerRep: 900}",
        "{secondsPerRep: 'x'}",
        "null",
    ):
        assert _js(f"C.acceptPace({{secondsPerRep: 3, confidence: 1, at: null}}, {bad})")[
            "secondsPerRep"
        ] == 3
    assert _js("C.acceptPace(null, {secondsPerRep: 'x'})") is None  # nothing held yet


@needs_node
def test_with_no_pace_or_not_following_the_settings_are_the_viewers_own():
    own = {"secondsPerRep": 3, "pace": "rep", "bpm": 0}
    assert _js(f"C.effectiveSettings({json.dumps(own)}, null, true)") == own
    pace = "{secondsPerRep: 1.5}"
    assert _js(f"C.effectiveSettings({json.dumps(own)}, {pace}, false)") == own
    followed = _js(f"C.effectiveSettings({json.dumps(own)}, {pace}, true)")
    assert followed == {**own, "secondsPerRep": 1.5}
    by_step = {**own, "pace": "step"}  # a step paced by its length ignores a rep pace
    assert _js(f"C.effectiveSettings({json.dumps(by_step)}, {pace}, true)") == by_step


@needs_node
def test_a_small_change_is_not_a_new_pace():
    assert _js("C.paceDiffers({secondsPerRep: 2.05}, {secondsPerRep: 2})") is False
    assert _js("C.paceDiffers({secondsPerRep: 2.5}, {secondsPerRep: 2})") is True
    assert _js("C.paceDiffers({secondsPerRep: 2}, null)") is True


@needs_node
def test_the_phase_nudge_is_partial_bounded_and_zero_when_in_step():
    assert _js("C.phaseShift(0.5, 10, 3, 0)") == 0  # a rep starts exactly now: aligned
    # the source's rep began a fifth of a rep ago while the count is on a boundary:
    nudge = _js("C.phaseShift(0.5, 10, 3, 0.6)")
    assert 0 < nudge < 0.2 / 10
    # never more than a quarter rep, whatever the source says
    assert abs(_js("C.phaseShift(0.5, 10, 3, 1.2)")) <= 0.25 / 10 + 1e-9
    assert _js("C.phaseShift(0.5, 0, 3, 1)") == 0  # not counted in reps


@needs_node
def test_a_step_kind_names_what_a_script_can_expect():
    def kind(value, unit, tags):
        step = {"duration": {"value": value, "unit": unit}, "tags": tags}
        return _js(f"C.stepKind({json.dumps({'step': step})})")

    assert kind("5", "rep", []) == "reps"
    assert kind("30", "second", []) == "timed"
    assert kind("1", "rep", ["learner-led"]) == "learner-led"


# ── the page ─────────────────────────────────────────────────────────────────

def _doc() -> StepDocument:
    return StepDocument(
        id="r",
        title="A circuit",
        steps=[
            Step(id="squat", name="Squat", duration=Measure(value="6", unit="rep")),
            Step(id="lunge", name="Lunge", duration=Measure(value="4", unit="rep")),
        ],
        cues=[Cue(id="c", kind="setup", text="Feet apart.", anchor=Anchor(step="squat"))],
    )


def _ready_doc() -> StepDocument:
    return StepDocument(
        id="r",
        title="A circuit",
        steps=[
            Step(id="squat", name="Squat", duration=Measure(value="6", unit="rep")),
            Step(id="rest", name="Rest", duration=Measure(value="1", unit="rep"), tags=["learner-led"]),
        ],
    )


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    root = tmp_path_factory.mktemp("pace")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        render_flow(_doc(), root / "tap", companions=["tap-source.js"])
        render_flow(_doc(), root / "plain")
        render_flow(_ready_doc(), root / "ready")
    shutil.copy(TAP, root / "tap" / "tap-source.js")
    handler = functools.partial(
        http.server.SimpleHTTPRequestHandler, directory=str(root)
    )
    handler.log_message = lambda *a, **k: None
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}/"
    server.shutdown()


@pytest.fixture()
def page():
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as error:  # no browser build installed
            pytest.skip(f"chromium is not available: {error}")
        page = browser.new_context(viewport={"width": 390, "height": 844}).new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        yield page
        browser.close()
    assert not errors, errors


def _open_panel(page):
    page.get_by_role("button", name="Pace").click()


def test_a_folder_with_no_companions_is_as_before_and_asks_for_nothing_extra(site, page):
    requested = []
    page.on("request", lambda r: requested.append(r.url))
    page.goto(site + "plain/")
    page.wait_for_selector(".card")
    _open_panel(page)
    assert not any("companions" in u or "tap-source" in u for u in requested)
    assert page.get_by_role("switch", name="Follow me").count() == 0
    assert page.evaluate("pacesFlow.state().sources") == 0
    assert page.evaluate("pacesFlow.state().step.kind") == "reps"


def test_the_tap_source_adds_one_switch_and_the_count_follows_the_taps(site, page):
    page.goto(site + "tap/")
    page.wait_for_selector(".card")
    page.wait_for_function("pacesFlow.state().sources === 1")
    _open_panel(page)
    switch = page.get_by_role("switch", name="Follow my taps")
    assert switch.count() == 1 and switch.is_checked()  # on by default
    assert page.evaluate("pacesFlow.state().unitSeconds") == 3  # the viewer's own
    for _ in range(4):  # four taps, 0.8 s apart: a steady pace of 0.8 s
        page.keyboard.press("r")
        page.wait_for_timeout(800)
    state = page.evaluate("pacesFlow.state()")
    assert abs(state["pace"]["secondsPerRep"] - 0.8) < 0.1
    assert abs(state["unitSeconds"] - state["pace"]["secondsPerRep"]) < 0.01
    switch.uncheck()  # off: the viewer's own tempo again, and it is remembered
    assert page.evaluate("pacesFlow.state().unitSeconds") == 3
    page.reload()
    page.wait_for_function("pacesFlow.state().sources === 1")
    assert page.evaluate("pacesFlow.state().follow") is False


def test_a_source_that_goes_quiet_leaves_the_last_pace_and_events_are_published(site, page):
    page.goto(site + "tap/")
    page.wait_for_selector(".card")
    page.wait_for_function("pacesFlow.state().sources === 1")
    page.evaluate(
        "window.seen = []; ['step','count','pace','play'].forEach(n => pacesFlow.on(n, d => seen.push([n, d])));"
        "player.state.settings.secondsPerRep = 1"
    )
    page.get_by_role("button", name="Start").first.click()
    page.wait_for_function("player.state.countIn <= 0 && player.state.playing", timeout=15000)
    page.wait_for_timeout(2600)
    names = page.evaluate("seen.map(e => e[0])")
    assert "play" in names and names.count("count") >= 2
    counts = [e[1] for e in page.evaluate("seen") if e[0] == "count"]
    assert [c["k"] for c in counts[:2]] == [1, 2]
    assert counts[0]["of"] == 6 and counts[0]["step"] == "squat"
    held = page.evaluate("pacesFlow.state().pace")
    page.evaluate("window.src = pacesFlow.registerSource({id: 'x'}); src.pace({secondsPerRep: 2, confidence: 0.1})")
    assert page.evaluate("pacesFlow.state().pace") == held  # an unsure sample is ignored


@needs_node
def test_an_absent_phase_is_not_zero_and_a_pace_applies_only_to_counted_reps():
    assert _js("C.acceptPace(null, {secondsPerRep: 2, at: null})")["at"] is None
    assert _js("C.acceptPace(null, {secondsPerRep: 2, at: ''})")["at"] is None
    reps = '{step: {duration: {value: "5", unit: "rep"}, tags: []}}'
    secs = '{step: {duration: {value: "30", unit: "second"}, tags: []}}'
    doc = '{metric: {tempoBpm: "60", unit: "beat"}}'
    assert _js(f"C.paceApplies({{}}, {reps}, {{pace: 'rep'}})") is True
    assert _js(f"C.paceApplies({{}}, {reps}, {{pace: 'step'}})") is False
    assert _js(f"C.paceApplies({{}}, {secs}, {{pace: 'rep'}})") is False
    assert _js(f"C.paceApplies({doc}, {{step: {{duration: {{value: '8', unit: 'beat'}}, tags: []}}}}, {{pace: 'rep'}})") is False


def test_a_source_that_leaves_restores_the_viewers_tempo_and_takes_its_switches(site, page):
    page.goto(site + "plain/")
    page.wait_for_selector(".card")
    page.evaluate(
        "window.h = pacesFlow.registerSource({id: 'x', label: 'Follow x'});"
        "h.addSwitch({id: 'm', label: 'Music', group: 'sound'}); h.pace({secondsPerRep: 1.5, confidence: 1});"
    )
    _open_panel(page)
    assert page.get_by_role("switch", name="Follow x").count() == 1
    assert page.get_by_role("switch", name="Music").count() == 1
    assert page.evaluate("pacesFlow.state().unitSeconds") == 1.5
    page.evaluate("h.unregister(); h.unregister()")
    assert page.get_by_role("switch", name="Follow x").count() == 0
    assert page.get_by_role("switch", name="Music").count() == 0
    assert page.evaluate("pacesFlow.state().unitSeconds") == 3
    page.evaluate("h.pace({secondsPerRep: 1})")  # a removed handle is inert
    assert page.evaluate("pacesFlow.state().pace") is None


def test_still_holds_the_count_and_movement_resumes_it(site, page):
    page.goto(site + "plain/")
    page.wait_for_selector(".card, .overview")
    page.evaluate("window.h = pacesFlow.registerSource({id: 'x'}); ")
    assert page.evaluate("typeof h.still") == "function"
    page.get_by_role("button", name="Start").first.click()
    page.wait_for_function("player.state.countIn <= 0 && player.state.playing", timeout=15000)
    page.evaluate("window.stills = []; pacesFlow.on('still', function (e) { stills.push(e.still); }); h.still(true)")
    assert page.evaluate("pacesFlow.state().still") is True and page.evaluate("player.state.playing") is False
    before = page.evaluate("player.state.progress")
    page.wait_for_timeout(400)
    assert page.evaluate("player.state.progress") == before  # the count waits
    page.evaluate("h.still(false)")
    assert page.evaluate("player.state.playing") is True and page.evaluate("pacesFlow.state().still") is False
    page.wait_for_function(f"player.state.progress > {before}", timeout=5000)
    # a pause the viewer pressed is not undone by movement
    page.keyboard.press(" ")
    assert page.evaluate("player.state.playing") is False
    page.evaluate("h.still(true); h.still(false)")
    assert page.evaluate("player.state.playing") is False
    assert page.evaluate("stills") == [True, False]


def test_still_is_ignored_when_follow_is_off_and_released_when_a_source_leaves(site, page):
    page.goto(site + "plain/")
    page.wait_for_selector(".card, .overview")
    page.evaluate("window.h = pacesFlow.registerSource({id: 'x'})")
    page.get_by_role("button", name="Start").first.click()
    page.wait_for_function("player.state.countIn <= 0 && player.state.playing", timeout=15000)
    page.evaluate("player.prefs.followSource = false; h.still(true)")
    assert page.evaluate("player.state.playing") is True  # follow is off: no hold
    page.evaluate("h.still(false); player.prefs.followSource = true; h.still(true)")
    assert page.evaluate("player.state.playing") is False
    page.evaluate("h.unregister()")
    assert page.evaluate("player.state.playing") is True  # a source that leaves lets go


def test_the_host_can_drive_the_transport_through_the_same_handlers_as_the_buttons(site, page):
    page.goto(site + "plain/")
    page.wait_for_selector(".card")
    page.wait_for_function("pacesFlow.state().ready")
    state = page.evaluate("pacesFlow.state()")
    assert state["commands"] == ["play", "pause", "next", "prev", "goto"]
    assert page.evaluate("pacesFlow.next()") is False  # the overview has no step to move to
    assert page.evaluate("pacesFlow.command('nope')") is False
    page.evaluate("window.seen = []; ['play','step'].forEach(n => pacesFlow.on(n, d => seen.push(n)))")
    assert page.evaluate("pacesFlow.play()") is True  # the Start button
    page.wait_for_function("pacesFlow.state().playing", timeout=15000)
    assert page.evaluate("pacesFlow.pause()") is True
    assert page.evaluate("pacesFlow.state().playing") is False
    assert page.evaluate("pacesFlow.next()") is True
    assert page.evaluate("pacesFlow.state().step.index") == 1
    assert page.evaluate("pacesFlow.prev()") is True
    assert page.evaluate("pacesFlow.state().step.index") == 0
    assert page.evaluate("pacesFlow.goto(99)") is False
    assert page.evaluate("pacesFlow.command('goto', 1)") is True
    assert page.evaluate("pacesFlow.state().step.index") == 1
    names = page.evaluate("seen")
    assert "play" in names and "step" in names  # the events a button press emits


def test_pause_clears_a_held_stillness_and_bad_arguments_are_refused(site, page):
    page.goto(site + "tap/")
    page.wait_for_selector(".card")
    page.wait_for_function("pacesFlow.state().sources === 1")
    assert page.evaluate("pacesFlow.pause()") is False  # nothing is running
    for bad in ("''", "null", "' '", "[]", "-1", "1.5", "'0x1'", "99"):
        assert page.evaluate(f"pacesFlow.goto({bad})") is False  # on the overview, and by value
    page.evaluate("pacesFlow.play()")
    page.wait_for_function("player.state.countIn <= 0 && player.state.playing", timeout=15000)
    page.evaluate("pacesFlow.registerSource({id: 't'}).still(true)")
    page.wait_for_function("pacesFlow.state().still === true")
    assert page.evaluate("pacesFlow.pause()") is True
    assert page.evaluate("pacesFlow.state().still") is False  # the hold is gone: a move does not resume it
    assert page.evaluate("pacesFlow.goto('1')") is True and page.evaluate("pacesFlow.state().step.index") == 1
    assert page.evaluate("pacesFlow.goto(1.5)") is False and page.evaluate("pacesFlow.goto('')") is False


def test_commands_sent_before_the_player_is_ready_run_in_order_and_one_that_throws_stops_nothing(site, page):
    page.add_init_script(
        """
        let hook, thrown = false;
        const now = performance.now.bind(performance);
        performance.now = () => { if (window.armed && !thrown) { thrown = true; throw new Error('boom'); } return now(); };
        Object.defineProperty(window, 'pacesFlow', {
          configurable: true,
          get() { return hook; },
          set(v) {
            hook = v;
            window.heard = [];
            ['play', 'ready'].forEach(n => v.on(n, () => window.heard.push(n)));
            window.armed = true;                      // the first performance.now() after this throws
            window.queued = [v.play(), v.pause(), v.goto(1)];
          }
        });
        """
    )
    errors = []
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    page.goto(site + "plain/")
    page.wait_for_selector(".card")
    page.wait_for_function("window.heard && window.heard.includes('ready')")
    assert page.evaluate("window.queued") == [True, True, True]  # kept, not outcomes
    assert any("boom" in e for e in errors)  # the throw was logged, not swallowed silently
    assert "Could not show" not in page.evaluate("document.body.innerText")  # and the player survived it
    assert page.evaluate("pacesFlow.state().ready") is True and page.evaluate("pacesFlow.state().playing") is False


def test_next_on_the_last_ready_wait_finishes_the_routine_and_a_second_play_did_nothing(site, page):
    page.goto(site + "ready/")
    page.wait_for_selector(".card")
    page.wait_for_function("pacesFlow.state().ready")
    assert page.evaluate("pacesFlow.play()") is True
    page.wait_for_function("player.state.countIn <= 0 && player.state.playing", timeout=15000)
    assert page.evaluate("pacesFlow.play()") is False  # already running: it did nothing
    page.evaluate("player.go(1, true)")
    page.wait_for_function("player.state.waiting", timeout=15000)
    assert page.evaluate("pacesFlow.play()") is False  # the Ready wait is the Ready button's
    assert page.evaluate("pacesFlow.next()") is True  # what the Ready button does
    assert page.evaluate("player.state.view") == "done"
    assert page.evaluate("player.state.finished") is True


def test_play_during_a_held_stillness_says_the_hold_is_gone(site, page):
    page.goto(site + "tap/")
    page.wait_for_selector(".card")
    page.wait_for_function("pacesFlow.state().sources === 1")
    page.evaluate("pacesFlow.play()")
    page.wait_for_function("player.state.countIn <= 0 && player.state.playing", timeout=15000)
    page.evaluate("pacesFlow.registerSource({id: 't'}).still(true)")
    page.wait_for_function("pacesFlow.state().still === true")
    page.evaluate("window.seen = []; ['still','play'].forEach(n => pacesFlow.on(n, d => seen.push([n, d])))")
    got = page.evaluate("pacesFlow.play()")  # the viewer's press, through the host
    assert page.evaluate("pacesFlow.state().still") is False
    assert got is True
    assert [e for e in page.evaluate("seen") if e[0] == "still"] == [["still", {"still": False}]]  # once
