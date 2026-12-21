"""Eyes-free voice and clip pace for the flow player.

Three layers, none needing a speech engine or a browser:

- ``paces.voice``: the plan (what to say) and the synthesis (a fake writer
  stands in for the engine, so nothing audio is committed or downloaded);
- ``flow-voice.js`` under node: the schedule, whose one promise is that voices
  never overlap, except a cue over at most one count;
- ``flow-core.js`` under node: the clip rate that makes a loop follow the count.
"""

from __future__ import annotations

import json
import math
import shutil
import struct
import subprocess
import wave
from pathlib import Path

import pytest

from paces.model import Anchor, Cue, Measure, Step, StepDocument
from paces.render_flow import default_strings, render_flow
from paces.tools import render
from paces.voice import synthesize, voice_plan

FLOW = Path(__file__).parent.parent / "paces" / "data" / "flow"
node = shutil.which("node")
needs_node = pytest.mark.skipif(node is None, reason="node is not installed")


def _doc() -> StepDocument:
    return StepDocument(
        id="routine",
        title="A circuit",
        domain="workout",
        steps=[
            Step(
                id="round",
                name="Round",
                duration=Measure(value="7", unit="rep"),
                repeat=2,
                steps=[
                    Step(
                        id="squat",
                        name="Squat",
                        duration=Measure(value="7", unit="rep"),
                    ),
                    Step(
                        id="plank",
                        name="Plank",
                        duration=Measure(value="20", unit="second"),
                    ),
                ],
            )
        ],
        cues=[
            Cue(
                id="s1",
                kind="setup",
                text="Feet shoulder width.",
                anchor=Anchor(step="squat"),
            ),
            Cue(
                id="t1", kind="technique", text="Chest up.", anchor=Anchor(step="squat")
            ),
            Cue(id="x1", kind="notice", text="A note.", anchor=Anchor(step="squat")),
        ],
    )


def _fake_tts(text: str, path: Path) -> None:
    """A tone as long as the words are: 0.35 s plus 70 ms a character."""
    seconds = 0.35 + 0.07 * len(text)
    rate = 16000
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(
            b"".join(
                struct.pack("<h", int(9000 * math.sin(2 * math.pi * 440 * i / rate)))
                for i in range(int(seconds * rate))
            )
        )


# ── the plan and the audio ──────────────────────────────────────────────────


def test_the_plan_names_every_thing_the_player_may_say():
    plan = {u.id: u for u in voice_plan(_doc())}
    assert {"n:1", "n:7", "name:squat", "name:plank", "round:1:2", "round:2:2"} <= set(
        plan
    )
    assert plan["round:2:2"].text == "round 2 of 2"
    assert plan["cue:s1"].layer == "cues" and plan["cue:t1"].text == "Chest up."
    assert plan["n:3"].layer == "counts" and plan["name:squat"].layer == "names"
    assert "n:8" not in plan  # no count the routine never reaches
    assert "cue:x1" in plan  # a notice is planned; the player never says it


def test_a_translation_changes_the_round_words():
    plan = {
        u.id: u for u in voice_plan(_doc(), strings={"round": "ronda {round} de {of}"})
    }
    assert plan["round:1:2"].text == "ronda 1 de 2"


def test_synthesis_writes_clips_with_measured_lengths_and_a_manifest(tmp_path):
    plan = voice_plan(_doc())
    manifest = synthesize(plan, tmp_path, tts=_fake_tts)
    assert (tmp_path / "voice" / "manifest.json").is_file()
    assert set(manifest["clips"]) == {u.id for u in plan}
    for clip in manifest["clips"].values():
        assert (tmp_path / clip["file"]).is_file()
        assert clip["dur"] > 0.3
    # a longer text is a longer clip, which is what the schedule relies on
    assert manifest["clips"]["cue:s1"]["dur"] > manifest["clips"]["n:1"]["dur"]


def test_a_second_synthesis_reuses_the_clips(tmp_path):
    calls = []

    def counting(text, path):
        calls.append(text)
        _fake_tts(text, path)

    plan = voice_plan(_doc())
    synthesize(plan, tmp_path, tts=counting)
    first = len(calls)
    synthesize(plan, tmp_path, tts=counting)
    assert first == len(plan) and len(calls) == first


def test_a_non_english_document_needs_a_voice_of_its_own(tmp_path):
    with pytest.raises(ValueError, match="voice="):
        synthesize(voice_plan(_doc()), tmp_path, lang="fr")


def test_the_flow_folder_gets_the_clips_and_says_where_the_manifest_is(tmp_path):
    render_flow(_doc(), tmp_path / "site", voice={"tts": _fake_tts})
    strings = json.loads((tmp_path / "site" / "strings.json").read_text())
    assert strings["voiceManifest"] == "voice/manifest.json"
    manifest = json.loads((tmp_path / "site" / "voice" / "manifest.json").read_text())
    assert "name:squat" in manifest["clips"]
    assert (tmp_path / "site" / "flow-voice.js").is_file()
    data = (tmp_path / "site" / "data.js").read_text()
    assert '"voice"' in data


def test_voice_true_means_the_defaults_not_off(tmp_path, monkeypatch):
    import paces.voice as voice_module

    seen = {}
    monkeypatch.setattr(
        voice_module,
        "synthesize",
        lambda plan, out, **kw: seen.update(n=len(plan), kw=kw) or {"clips": {}},
    )
    (tmp_path / "doc.json").write_text(
        _doc().model_dump_json(by_alias=True, exclude_none=True)
    )
    render(
        str(tmp_path / "doc.json"),
        renderer="flow",
        output=str(tmp_path / "site"),
        voice="true",
    )
    assert seen["n"] > 0 and seen["kw"]["lang"] == "en"


def test_no_voice_is_the_default_and_adds_nothing(tmp_path):
    render_flow(_doc(), tmp_path / "site")
    assert not (tmp_path / "site" / "voice").exists()
    assert "voiceManifest" not in json.loads(
        (tmp_path / "site" / "strings.json").read_text()
    )


def test_voice_is_an_option_of_the_flow_renderer_only(tmp_path):
    with pytest.raises(ValueError, match="does not take voice="):
        render(str(tmp_path / "x.json"), renderer="card", voice="true")


# ── the schedule, under node ────────────────────────────────────────────────


def _js(expression: str):
    script = (
        f"const V = require({json.dumps(str(FLOW / 'flow-voice.js'))});"
        f"const C = require({json.dumps(str(FLOW / 'flow-core.js'))});"
        f"const S = {json.dumps(default_strings())};"
        f"console.log(JSON.stringify({expression}));"
    )
    out = subprocess.run([node, "-e", script], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


CLIPS = (
    "{'n:1':{dur:.4},'n:2':{dur:.4},'n:3':{dur:.4},'n:4':{dur:.4},'n:5':{dur:.4},'n:6':{dur:.4},'n:7':{dur:.4},"
    "'name:next':{dur:1.5},'cue:a':{dur:2.5},'cue:b':{dur:2.5},'cue:c':{dur:2.5},'cue:early':{dur:2}}"
)


def _plan(**o):
    base = {"total": 21, "unit": 3, "n": 7, "counts": True, "cues": True}
    base.update(o)
    return (
        "V.planStop(Object.assign("
        + json.dumps(base)
        + f", {{clips: {CLIPS}, cueList: [{{id:'cue:a'}},{{id:'cue:b'}},{{id:'cue:c'}}], ahead: [{{id:'name:next',layer:'names'}}]}}))"
    )


def _overlaps(events):
    """Pairs of events that sound at once, as (earlier, later) layers."""
    pairs = []
    for i, a in enumerate(events):
        for b in events[i + 1 :]:
            if b["t"] < a["t"] + a["dur"] - 1e-9:
                pairs.append((a["layer"], b["layer"]))
    return pairs


@needs_node
def test_counts_fall_on_each_rep_and_voices_never_overlap_but_a_cue_over_a_count():
    plan = _js(_plan())
    counts = [e for e in plan["events"] if e["layer"] == "counts"]
    assert [e["t"] for e in counts] == [0, 3, 6, 9, 12, 15, 18]
    for a, b in _overlaps(plan["events"]):
        assert (a, b) in {("cues", "counts"), ("counts", "cues")}, (a, b)
    # no cue sits over two counts
    for cue in (e for e in plan["events"] if e["layer"] == "cues"):
        under = [
            c
            for c in counts
            if c["t"] < cue["t"] + cue["dur"] and c["t"] + c["dur"] > cue["t"]
        ]
        assert len(under) <= 1


@needs_node
def test_the_next_name_comes_after_the_last_count_and_ends_before_the_boundary():
    plan = _js(_plan())
    last = [e for e in plan["events"] if e["id"] == "n:7"][0]
    name = [e for e in plan["events"] if e["id"] == "name:next"][0]
    assert name["t"] >= last["t"] + last["dur"]
    assert name["t"] + name["dur"] <= 21 - 0.25


@needs_node
def test_a_cue_that_does_not_fit_is_dropped_and_reported():
    plan = _js(_plan(total=6, unit=2, n=3))
    reasons = {d["id"]: d["why"] for d in plan["dropped"]}
    assert "cue:c" in reasons or "name:next" in reasons
    for a, b in _overlaps(plan["events"]):
        assert (a, b) in {("cues", "counts"), ("counts", "cues")}


@needs_node
def test_a_cue_over_a_count_is_marked_so_the_player_ducks_it():
    plan = _js(_plan(total=21, unit=1.0, n=21))
    ducked = [e for e in plan["events"] if e["layer"] == "cues" and e.get("duck")]
    assert all(e["dur"] <= 3 for e in ducked)
    assert any(e["layer"] == "cues" for e in plan["events"])


@needs_node
def test_a_fast_pace_speaks_every_fifth_number_and_the_last_three():
    plan = _js(_plan(total=7 * 0.7, unit=0.7, n=7, cues=False))
    ids = [e["id"] for e in plan["events"] if e["layer"] == "counts"]
    assert ids == ["n:5", "n:6", "n:7"]


@needs_node
def test_a_timed_step_counts_down_its_last_three_seconds():
    plan = _js(_plan(total=20, unit=None, n=0, cues=False))
    assert [(e["id"], e["t"]) for e in plan["events"] if e["layer"] == "counts"] == [
        ("n:3", 17),
        ("n:2", 18),
        ("n:1", 19),
    ]


@needs_node
def test_a_layer_that_is_off_is_silent():
    plan = _js(_plan(counts=False, cues=False))
    assert [e["layer"] for e in plan["events"]] == ["names"]


@needs_node
def test_the_lead_in_says_its_words_then_counts_down_without_overlap():
    lead = _js(
        "V.planLeadIn({counts:true,minLength:5,clips:"
        + CLIPS
        + ",items:[{id:'name:next',layer:'names'},{id:'cue:early',layer:'cues'}]})"
    )
    assert lead["countIn"] >= 5
    assert _overlaps(lead["events"]) == []
    assert [e["id"] for e in lead["events"] if e["layer"] == "counts"] == [
        "n:3",
        "n:2",
        "n:1",
    ]
    assert lead["events"][0]["id"] == "name:next"


@needs_node
def test_later_rounds_say_cautions_and_one_other_cue_in_turn():
    cues = (
        "[{id:'w',kind:'warning'},{id:'s',kind:'setup'},{id:'t',kind:'technique'},"
        "{id:'b',kind:'breath'},{id:'f',kind:'fault'},{id:'n',kind:'notice'}]"
    )

    def ids(r):
        return [x["cue"]["id"] for x in _js(f"V.pickCues({cues}, S, {r})")]

    assert ids(1) == ["w", "f", "s", "t", "b"]  # everything, cautions first, no notice
    assert ids(2) == ["w", "f", "b"]  # cautions again, and one more: breath leads
    assert ids(3) == ["w", "f", "t"]  # then the next in turn
    assert ids(4) == ["w", "f", "b"]


# ── the clip follows the count ──────────────────────────────────────────────


@needs_node
def test_a_clip_is_stretched_so_one_cycle_spans_one_count():
    assert _js("C.clipRate(2.5, 5)") == 0.5
    assert _js("C.clipRate(4, 2)") == 2
    assert _js("C.clipRate(3, 3)") == 1
    # beyond what a browser plays well, the rate is held and the beat re-synchronised
    assert _js("C.clipRate(1, 10)") == 0.5
    assert _js("C.clipRate(9, 1)") == 2
    assert _js("C.clipRate(0, 3)") == 1 and _js("C.clipRate(3, 0)") == 1


@needs_node
def test_a_clip_off_the_beat_is_restarted_and_one_on_it_is_left_alone():
    assert _js("C.needsResync(0.02, 4)") is False
    assert _js("C.needsResync(3.95, 4)") is False  # just before the next cycle
    assert _js("C.needsResync(1.5, 4)") is True


@needs_node
def test_the_unit_is_the_count_at_the_viewers_pace_and_none_for_seconds():
    doc = _doc().model_dump_json(by_alias=True, exclude_none=True)
    script = (
        "(function(){const stops = C.buildStops(doc);"
        "const st = {bpm:0, secondsPerRep:3, secondsPerStep:30, pace:'rep'};"
        "return [C.unitSeconds(doc, stops[0], st), C.unitSeconds(doc, stops[1], st),"
        " C.unitSeconds(doc, stops[0], Object.assign({}, st, {secondsPerRep: 1.5})),"
        " C.unitSeconds(doc, stops[0], {bpm:0, secondsPerRep:3, secondsPerStep:35, pace:'step'})];})()"
    )
    got = _js_doc(script, json.loads(doc))
    assert got == [3, None, 1.5, 5]


def _js_doc(expression: str, document: dict):
    script = (
        f"const C = require({json.dumps(str(FLOW / 'flow-core.js'))});"
        f"const doc = {json.dumps(document)};"
        f"console.log(JSON.stringify({expression}));"
    )
    out = subprocess.run([node, "-e", script], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


@needs_node
def test_a_clips_cycle_is_its_length_unless_it_holds_several():
    doc = {
        "steps": [
            {
                "id": "a",
                "artifacts": [
                    {"role": "clip", "uri": "a.mp4", "durationS": "6"},
                    {
                        "role": "clip",
                        "uri": "b.mp4",
                        "durationS": "6",
                        "attrs": {"cycles": 3},
                    },
                ],
            }
        ]
    }
    got = _js_doc("C.listMedia(doc.steps[0]).map(m => m.cycle)", doc)
    assert got == [6, 2]


@needs_node
def test_the_next_name_survives_where_the_round_label_does_not_fit():
    plan = _js(
        "V.planStop({total:30,unit:3,n:10,counts:true,cues:false,clips:"
        + CLIPS
        + ",cueList:[],ahead:[{id:'round:2:3',layer:'names'},{id:'name:next',layer:'names'}]})"
    )
    spoken = [e["id"] for e in plan["events"] if e["layer"] == "names"]
    assert "name:next" in spoken


@needs_node
def test_a_timed_step_names_the_next_one_before_its_countdown():
    plan = _js(_plan(total=30, unit=None, n=0, cues=False))
    name = [e for e in plan["events"] if e["id"] == "name:next"]
    assert name and name[0]["t"] + name[0]["dur"] <= 27 - 0.1
    assert _overlaps(plan["events"]) == []


@needs_node
def test_counts_longer_than_their_unit_are_thinned_not_overlapped():
    plan = _js(
        "V.planStop({total:12,unit:0.5,n:24,counts:true,cues:false,clips:{"
        + ",".join(f"'n:{k}':{{dur:.45}}" for k in range(1, 25))
        + "},cueList:[],ahead:[]})"
    )
    assert _overlaps(plan["events"]) == []


# ── previous, like a media player ───────────────────────────────────────────


@needs_node
def test_previous_restarts_the_segment_then_goes_back():
    # well into a segment: back to its start
    assert _js("C.previousTarget(3, 12, Infinity)") == 3
    # just started, or a second tap soon after the first: the previous segment
    assert _js("C.previousTarget(3, 1, Infinity)") == 2
    assert _js("C.previousTarget(3, 12, 2)") == 2
    assert _js("C.previousTarget(3, 12, 5)") == 3
    # the window is a setting; the first segment has nothing before it
    assert _js("C.previousTarget(3, 12, 5, 6)") == 2
    assert _js("C.previousTarget(0, 1, Infinity)") == 0


@needs_node
def test_a_resumed_clip_lands_in_step_with_the_count():
    assert (
        _js("C.clipPhase(5, 4, 2)") == 0.5
    )  # a quarter of the way through the 2nd rep
    assert _js("C.clipPhase(8, 4, 2)") == 0
    assert _js("C.clipPhase(-1, 4, 2)") == 0 and _js("C.clipPhase(3, 0, 2)") == 0


# ── the premium tier: paid lines are prepared once, as voxy takes ───────────


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")
def test_a_paid_voice_renders_each_line_once_across_documents(tmp_path):
    voxy = pytest.importorskip("voxy")
    from voxy.base import Speech

    from paces.voice import pending_characters

    calls = []

    def fake_engine(text, voice, **options):
        calls.append((text, voice, options))
        wav = tmp_path / "engine.wav"
        _fake_tts(text, wav)
        return Speech(wav.read_bytes(), format="wav", voice=voice)

    takes = voxy.Takes({}, synthesize=fake_engine)
    plan = voice_plan(_doc())
    chars = sum(len(u.text) for u in plan)
    assert pending_characters(plan, backend="elevenlabs", takes=takes) == chars
    assert pending_characters(plan, backend="kokoro", takes=takes) == 0

    manifest = synthesize(plan, tmp_path / "a", backend="elevenlabs", takes=takes)
    assert len(calls) == len(plan)
    assert calls[0][2] == {"backend": "elevenlabs", "model": "eleven_multilingual_v2"}
    assert manifest["backend"] == "elevenlabs" and manifest["model"]
    clip = manifest["clips"]["cue:s1"]
    assert clip["take"] and (tmp_path / "a" / clip["file"]).is_file()
    assert not list((tmp_path / "a" / "voice").glob("*.raw"))

    # another routine saying the same lines pays nothing
    synthesize(plan, tmp_path / "b", backend="elevenlabs", takes=takes)
    assert len(calls) == len(plan)
    assert pending_characters(plan, backend="elevenlabs", takes=takes) == 0


# ── ducking as data (paces#93) ──────────────────────────────────────────────


@needs_node
def test_a_running_cue_dips_for_the_count_then_comes_back():
    steps = _js("V.duckSteps({now: 10, seconds: 0.4, running: true})")
    duck = _js("V.VOICE.duck")
    assert steps[0] == {"at": 10, "target": duck, "tau": 0.02, "cancel": True}
    assert steps[1]["at"] == pytest.approx(10.4) and steps[1]["target"] == 1
    assert len(steps) == 2


@needs_node
def test_a_cue_that_starts_under_a_count_starts_low_and_a_missing_length_has_a_default():
    steps = _js("V.duckSteps({now: 2, running: false})")
    assert steps[0] == {"at": 2, "set": _js("V.VOICE.duck")}
    assert steps[1]["at"] == pytest.approx(2 + _js("V.VOICE.duckForDefault"))


@needs_node
def test_applying_the_steps_calls_an_audio_param_in_order():
    calls = _js(
        "(() => { const c = [], p = {"
        "cancelScheduledValues: (t) => c.push(['cancel', t]),"
        "setValueAtTime: (v, t) => c.push(['set', v, t]),"
        "setTargetAtTime: (v, t, k) => c.push(['target', v, t, k])};"
        "V.applyDuck(p, V.duckSteps({now: 1, seconds: 2, running: true}));"
        "V.applyDuck(p, V.duckSteps({now: 5, seconds: 1, running: false}));"
        "return c; })()"
    )
    duck = _js("V.VOICE.duck")
    assert calls == [
        ["cancel", 1],
        ["target", duck, 1, 0.02],
        ["target", 1, 3, 0.05],
        ["set", duck, 5],
        ["target", 1, 6, 0.05],
    ]


@needs_node
def test_a_zero_or_negative_length_is_the_default_not_an_instant_return():
    default = _js("V.VOICE.duckForDefault")
    for seconds in (0, -1):
        steps = _js(f"V.duckSteps({{now: 4, seconds: {seconds}, running: true}})")
        assert steps[1]["at"] == pytest.approx(4 + default)
