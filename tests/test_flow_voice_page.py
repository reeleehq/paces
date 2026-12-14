"""The voice and the clip pace in a real browser.

Skipped when playwright or a chromium build is not installed (CI has neither).
A fake speech writer makes the clips, so no speech engine is needed; the page's
own log of what it said (``player.spoken``) is what the assertions read.
"""

from __future__ import annotations

import functools
import http.server
import math
import shutil
import struct
import subprocess
import threading
import wave

import pytest

pytest.importorskip("playwright.sync_api")
from playwright.sync_api import sync_playwright  # noqa: E402

from paces.model import (  # noqa: E402
    Anchor,
    ArtifactRef,
    Cue,
    Measure,
    Step,
    StepDocument,
)
from paces.render_flow import render_flow  # noqa: E402


def _tts(text, path):
    seconds, rate = 0.3 + 0.05 * len(text), 16000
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


def _doc(clip: str | None) -> StepDocument:
    art = (
        [
            ArtifactRef(
                role="clip",
                uri=clip,
                mime="video/webm",
                duration_s="2",
                width=160,
                height=90,
            )
        ]
        if clip
        else []
    )
    return StepDocument(
        id="routine",
        title="A circuit",
        steps=[
            Step(
                id="squat",
                name="Squat",
                duration=Measure(value="4", unit="rep"),
                artifacts=art,
            ),
            Step(id="lunge", name="Lunge", duration=Measure(value="3", unit="rep")),
        ],
        cues=[
            Cue(id="s1", kind="setup", text="Feet apart.", anchor=Anchor(step="squat")),
            Cue(
                id="t1", kind="technique", text="Chest up.", anchor=Anchor(step="squat")
            ),
        ],
    )


def _serve(directory):
    handler = functools.partial(
        http.server.SimpleHTTPRequestHandler, directory=str(directory)
    )
    handler.log_message = lambda *a, **k: None
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    root = tmp_path_factory.mktemp("voice")
    clip = None
    if shutil.which("ffmpeg"):
        (root / "src").mkdir()
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "testsrc=size=160x90:rate=10",
                "-t",
                "2",
                "-c:v",
                "libvpx",
                str(root / "src" / "loop.webm"),
            ],
            check=True,
        )
        clip = "src/loop.webm"
    import warnings

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        render_flow(_doc(clip), root / "voiced", media_from=root, voice={"tts": _tts})
        render_flow(_doc(clip), root / "plain", media_from=root)
    server = _serve(root)
    yield f"http://127.0.0.1:{server.server_address[1]}/"
    server.shutdown()


@pytest.fixture()
def page():
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch(
                args=["--autoplay-policy=no-user-gesture-required"]
            )
        except Exception as error:  # no browser build installed
            pytest.skip(f"chromium is not available: {error}")
        context = browser.new_context(viewport={"width": 390, "height": 844})
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        yield page
        browser.close()
    assert not errors, errors


def _fast(page, seconds_per_rep="1"):
    page.evaluate(f"player.state.settings.secondsPerRep = {seconds_per_rep}")


def _run(page, seconds):
    page.get_by_role("button", name="Start").first.click()
    page.wait_for_timeout(int(seconds * 1000))
    return page.evaluate("player.spoken")


def test_a_folder_without_voice_shows_no_voice_controls(site, page):
    page.goto(site + "plain/")
    page.wait_for_selector(".card")
    assert page.locator(".voicechip").count() == 0
    page.get_by_role("button", name="Pace").click()
    assert (
        page.get_by_role("switch").count() == 2
    )  # sounds, and: the video follows the count


def test_the_voice_has_three_switches_and_a_mute(site, page):
    page.goto(site + "voiced/")
    page.wait_for_selector(".card")
    assert page.locator(".voicechip").count() == 1
    page.get_by_role("button", name="Pace").click()
    labels = [
        page.get_by_role("switch").nth(i).evaluate("e => e.parentElement.textContent")
        for i in range(5)
    ]
    assert labels[1:4] == ["Count aloud", "Say step names", "Coaching tips"]


def test_it_introduces_the_step_counts_it_and_announces_the_next_without_overlap(
    site, page
):
    page.goto(site + "voiced/")
    page.wait_for_selector(".card")
    _fast(page, "1.5")
    said = _run(page, 17)
    ids = [s["id"] for s in said]
    # introduced before the count-in, then "three, two, one", then the four reps with
    # the technique cue in the gap after the first
    assert ids[:11] == [
        "name:squat",
        "cue:s1",
        "n:3",
        "n:2",
        "n:1",
        "n:1",
        "cue:t1",
        "n:2",
        "n:3",
        "n:4",
        "name:lunge",
    ]
    # nothing sounds at once, except a cue and a count
    for a, b in zip(said, said[1:]):
        if {a["layer"], b["layer"]} == {"cues", "counts"}:
            continue
        assert b["at"] >= a["at"] + a["dur"] - 0.12, (a["id"], b["id"])


def test_a_switch_that_is_off_keeps_that_layer_silent(site, page):
    page.goto(site + "voiced/")
    page.wait_for_selector(".card")
    page.get_by_role("button", name="Pace").click()
    page.get_by_role("switch").nth(1).uncheck(force=True)  # counts
    page.get_by_role("switch").nth(3).uncheck(force=True)  # cues
    _fast(page, "1.5")
    said = _run(page, 14)
    assert said and {s["layer"] for s in said} == {"names"}


def test_mute_silences_everything_and_unmute_brings_it_back(site, page):
    page.goto(site + "voiced/")
    page.wait_for_selector(".card")
    page.locator(".voicechip").click()
    _fast(page)
    assert _run(page, 8) == []
    assert page.evaluate("player.prefs.muted") is True
    page.get_by_role("button", name="Pace").click()
    assert (
        page.get_by_role("switch").nth(1).is_disabled()
    )  # the switches wait while muted


@pytest.mark.skipif(
    shutil.which("ffmpeg") is None, reason="needs ffmpeg for a test clip"
)
def test_the_clip_runs_at_the_pace_of_the_count(site, page):
    page.goto(site + "voiced/")
    page.wait_for_selector(".card")
    _fast(page, "4")  # a 2 s loop over a 4 s rep: half speed
    page.get_by_role("button", name="Start").first.click()
    page.wait_for_function(
        "player.state.countIn <= 0 && player.state.playing", timeout=15000
    )
    page.wait_for_timeout(500)
    rate = page.evaluate("document.querySelector('video.media').playbackRate")
    assert abs(rate - 0.5) < 0.01
    _fast(page, "1")  # a faster pace follows at once, up to the limit
    page.wait_for_timeout(300)
    assert page.evaluate("document.querySelector('video.media').playbackRate") == 2


@pytest.mark.skipif(
    shutil.which("ffmpeg") is None, reason="needs ffmpeg for a test clip"
)
def test_pause_holds_the_clip_and_resume_plays_it_again(site, page):
    page.goto(site + "voiced/")
    page.wait_for_selector(".card")
    _fast(page, "4")
    page.get_by_role("button", name="Start").first.click()
    page.wait_for_function(
        "player.state.countIn <= 0 && player.state.playing", timeout=15000
    )
    page.wait_for_timeout(400)
    assert page.evaluate("!document.querySelector('video.media').paused")
    page.click(".play")  # pause
    page.wait_for_timeout(200)
    assert page.evaluate("document.querySelector('video.media').paused")
    held = page.evaluate("document.querySelector('video.media').currentTime")
    page.wait_for_timeout(400)
    assert page.evaluate("document.querySelector('video.media').currentTime") == held
    page.click(".play")  # resume
    page.wait_for_timeout(400)
    assert page.evaluate("!document.querySelector('video.media').paused")



def _hold_voice_clips(page):
    """Hold every voice-clip request until ``release()``: a start that is still loading."""
    held = []
    page.route("**/voice/*.mp3", lambda route: held.append(route))

    def release():
        for route in held:
            route.continue_()
        held.clear()

    return held, release


def test_a_start_that_is_loading_its_voice_answers_the_transport_verbs_without_skipping_the_count_in(
    site, page
):
    held, release = _hold_voice_clips(page)
    page.goto(site + "voiced/")
    page.wait_for_selector(".card")
    page.wait_for_function("pacesFlow.state().ready")
    page.get_by_role("button", name="Start").first.click()
    page.wait_for_function("player.state.starting === true")
    assert page.evaluate("pacesFlow.play()") is False  # it did nothing: the start is loading
    assert page.evaluate("player.state.starting && !player.state.playing") is True
    # Play pressed (not the host's verb) during the load does not skip the count-in either
    page.keyboard.press("Space")
    assert page.evaluate("player.state.starting && !player.state.playing") is True
    # pause cancels the start; clips that arrive afterwards do not start it
    assert page.evaluate("pacesFlow.pause()") is True
    assert page.evaluate("player.state.view") == "overview"
    release()
    page.wait_for_timeout(800)
    assert page.evaluate("player.state.playing") is False
    # a new start after the clips have arrived runs with its count-in
    page.get_by_role("button", name="Start").first.click()
    page.wait_for_function("player.state.playing", timeout=15000)


def test_next_and_goto_during_a_voice_load_do_not_start_the_run(site, page):
    held, release = _hold_voice_clips(page)
    page.goto(site + "voiced/")
    page.wait_for_selector(".card")
    page.wait_for_function("pacesFlow.state().ready")
    page.get_by_role("button", name="Start").first.click()
    page.wait_for_function("player.state.starting === true")
    page.evaluate("pacesFlow.goto(1)")
    page.evaluate("pacesFlow.next()")
    assert page.evaluate("player.state.playing") is False  # a move is not a start
    release()
    page.wait_for_function("player.state.playing", timeout=15000)  # the load finishing is
