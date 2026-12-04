"""Eyes-free voice for the flow player: what to say, and the audio for it.

A step document can be followed without looking at the screen when the player
speaks three things: the **counts** (numbers), the **names** (steps, rounds) and
the **cues** (the how-to-do-it-well text). The audio is generated when the
player folder is rendered, never at play time, and lives only in that folder
(``voice/`` plus ``voice/manifest.json``): it is routine data, not package data.

Two halves, so each can be used alone:

- :func:`voice_plan` is pure: the utterances (id, layer, text) a document needs.
  The ids are the ones ``flow-voice.js`` looks up, so the two files must agree.
- :func:`synthesize` turns a plan into audio files and the manifest the player
  reads (each clip's file and *measured* length; the player schedules from those
  lengths so voices never overlap).

Text to speech costs nothing by default: the fleet's speech facade ``voxy`` with
its local ``kokoro`` voices, or the operating system's own voice (``say``). A
paid service is reachable only by naming it in ``backend=`` (the premium tier,
``backend="elevenlabs"``): its audio is prepared once and kept as voxy *takes*
(``voxy.Takes``, a store shared by every document), so a line any routine has
already said in that voice is reused, never paid for twice, and
:func:`pending_characters` says what a render would bill before it runs. ``voxy`` is an
optional extra (``paces[voice]``) and imported only when audio is made;
``tts=`` injects any ``(text, path) -> None`` writer, which is how the tests run
with no speech engine.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import shutil
import subprocess
import tempfile
import wave
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path

from paces.model import Step, StepDocument

VOICE_DIRNAME = "voice"
MANIFEST_FILE = "manifest.json"
LAYERS = ("counts", "names", "cues")

#: Backends tried in order when ``backend="auto"``: both are free and local.
AUTO_BACKENDS = ("kokoro", "say")
#: Default voice per backend, for English documents; pass ``voice=`` for another language.
#: ElevenLabs: "Sarah" (warm, reassuring, American; a stock voice on every account).
DEFAULT_VOICES = {
    "kokoro": "af_heart",
    "say": "Samantha",
    "elevenlabs": "EXAVITQu4vr4xnSDxMaL",
}
#: Paid backends: never on the fly, always through a takes store, so each line is
#: rendered once and reused across documents. Value: the default model.
PREPARED_BACKENDS = {"elevenlabs": "eleven_multilingual_v2"}
#: The longest count a document asks for is bounded; the count-in and a timed
#: step's last seconds always need the first few numbers.
MIN_COUNT = 3
MAX_COUNT = 99
#: Silence trimmed from both ends of a clip, so a clip's length is its speech.
_TRIM = (
    "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.02,"
    "areverse,"
    "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.02,"
    "areverse"
)


@dataclass(frozen=True)
class Utterance:
    """One thing to say: ``id`` is the clip id the player looks up."""

    id: str
    layer: str
    text: str


def count_id(k: int) -> str:
    return f"n:{k}"


def name_id(step: Step) -> str:
    return f"name:{step.id}"


def round_id(r: int, of: int) -> str:
    return f"round:{r}:{of}"


def cue_id(cue) -> str:
    return f"cue:{cue.id}"


def _walk(
    steps: list[Step], ancestors: tuple[Step, ...] = ()
) -> Iterator[tuple[Step, tuple[Step, ...]]]:
    for step in steps:
        yield step, ancestors
        yield from _walk(step.steps, ancestors + (step,))


def _round_template(strings: Mapping | None) -> str:
    if strings and strings.get("round"):
        return str(strings["round"])
    from paces.render_flow import default_strings

    return default_strings()["round"]


def voice_plan(doc: StepDocument, *, strings: Mapping | None = None) -> list[Utterance]:
    """The utterances ``doc`` needs, in speaking order and without duplicates.

    Counts: the numbers ``1..N`` for the longest counted step (at least three,
    for the count-in and a timed step's last seconds). Names: every step with a
    name, and "round r of n" for every repeating step that has children. Cues:
    every cue anchored to a step (the player decides which are spoken, and when).
    """
    plan: dict[str, Utterance] = {}

    def add(uid: str, layer: str, text: str) -> None:
        text = " ".join((text or "").split())
        if text and uid not in plan:
            plan[uid] = Utterance(uid, layer, text)

    biggest = MIN_COUNT
    template = _round_template(strings)
    for step, _ in _walk(doc.steps):
        if step.steps and step.repeat > 1:
            for r in range(1, step.repeat + 1):
                add(
                    round_id(r, step.repeat),
                    "names",
                    template.replace("{round}", str(r)).replace(
                        "{of}", str(step.repeat)
                    ),
                )
        if not step.steps:
            m = step.duration
            if m.unit not in ("second", "minute") and "learner-led" not in step.tags:
                try:
                    biggest = max(biggest, min(MAX_COUNT, math.ceil(float(m.value))))
                except ValueError:
                    pass
            add(name_id(step), "names", step.name)
    for k in range(1, biggest + 1):
        add(count_id(k), "counts", str(k))
    steps = {s.id for s, _ in _walk(doc.steps)}
    for cue in doc.cues:
        if cue.anchor.step in steps:
            add(cue_id(cue), "cues", cue.text)
    order = {layer: i for i, layer in enumerate(LAYERS)}
    return sorted(plan.values(), key=lambda u: order[u.layer])


# ── audio ──────────────────────────────────────────────────────────────────


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:24] or "clip"


def _clip_name(utt: Utterance, backend: str, voice: str, speed: float) -> str:
    digest = hashlib.sha1(
        f"{backend}|{voice}|{speed}|{utt.text}".encode("utf-8")
    ).hexdigest()[:10]
    return f"{utt.layer}-{_slug(utt.text)}-{digest}"


def _wav_seconds(path: Path) -> float:
    with wave.open(str(path)) as w:
        return w.getnframes() / float(w.getframerate())


def _probe_seconds(path: Path) -> float:
    out = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "csv=p=0",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return float(out.stdout.strip())


def _voxy_writer(
    backend: str, voice: str | None, speed: float
) -> Callable[[str, Path], None]:
    """A ``(text, path)`` writer over the speech facade (imported now, not before)."""
    try:
        import voxy
    except ImportError as e:
        raise RuntimeError(
            "making voice audio needs the speech facade voxy: install the extra "
            "with `pip install 'paces[voice]'` (free local voices), or pass tts= "
            "a function (text, path) -> None"
        ) from e

    def write(text: str, path: Path) -> None:
        kwargs = {"speed": speed} if speed != 1.0 and backend == "kokoro" else {}
        voxy.text_to_speech(text, voice, backend=backend, **kwargs).save(str(path))

    return write


def _takes_writer(
    backend: str, voice: str | None, model: str | None, takes
) -> Callable[[str, Path], str]:
    """A ``(text, path) -> take ref`` (``key/take_id.format``) writer: the segment's chosen take, rendered
    into ``takes`` only if it has none (``takes=None``: voxy's default store)."""
    try:
        import voxy
    except ImportError as e:
        raise RuntimeError(
            "premium voices go through the speech facade voxy: install the extras "
            "paces[voice] and voxy[elevenlabs]"
        ) from e
    store = takes if takes is not None else voxy.Takes()

    def write(text: str, path: Path) -> str:
        take = store.speak(text, backend=backend, voice=voice, model=model)
        path.write_bytes(store.audio(take))
        return f"{take.key}/{take.take_id}.{take.format}"

    return write


def pending_characters(
    plan: list[Utterance],
    *,
    backend: str,
    voice: str | None = None,
    model: str | None = None,
    takes=None,
) -> int:
    """Characters a render with a paid ``backend`` would bill: the plan's texts
    with no take yet in ``takes`` (default voxy's store). Zero for free backends."""
    if backend not in PREPARED_BACKENDS:
        return 0
    import voxy

    store = takes if takes is not None else voxy.Takes()
    texts = store.missing(
        [u.text for u in plan],
        backend=backend,
        voice=voice or DEFAULT_VOICES.get(backend),
        model=model or PREPARED_BACKENDS[backend],
    )
    return sum(len(t) for t in dict.fromkeys(texts))


def _auto_writer(voice: str | None, speed: float) -> tuple[str, str, Callable]:
    """The first of :data:`AUTO_BACKENDS` that speaks a test sentence."""
    errors = []
    for backend in AUTO_BACKENDS:
        chosen = voice or DEFAULT_VOICES[backend]
        write = _voxy_writer(backend, chosen, speed)
        try:
            with tempfile.TemporaryDirectory() as tmp:
                write("One", Path(tmp) / "probe.wav")
            return backend, chosen, write
        except Exception as e:  # noqa: BLE001 - any engine failure means "try the next"
            errors.append(f"{backend}: {e}")
    raise RuntimeError(
        "no free speech backend worked (" + "; ".join(errors) + "). On macOS the "
        "system voice needs only voxy; elsewhere run `python -m voxy setup kokoro`."
    )


def synthesize(
    plan: list[Utterance],
    folder: str | Path,
    *,
    backend: str = "auto",
    voice: str | None = None,
    speed: float = 1.0,
    tts: Callable[[str, Path], None] | None = None,
    lang: str = "en",
    model: str | None = None,
    takes=None,
) -> dict:
    """Write one audio file per utterance into ``folder/voice/`` and the manifest.

    Returns the manifest: ``{"backend", "voice", "lang", "clips": {id: {file,
    dur, layer, text}}}`` with ``file`` relative to ``folder`` and ``dur`` the
    clip's measured length in seconds. Clips are trimmed of leading and trailing
    silence and encoded as mp3 when ``ffmpeg`` is available (wav otherwise).
    A clip already there for the same text, voice and backend is reused.

    ``backend="auto"`` takes the first free local backend that works (``kokoro``,
    then the system voice). ``tts=`` replaces the speech engine entirely.

    A paid backend (``"elevenlabs"``, see :data:`PREPARED_BACKENDS`) reads and
    writes a takes store (``takes=``, default ``voxy.Takes()``): a line with a
    take is copied from it, only a new line is rendered (and billed), and each
    clip's manifest entry names its take (``take``). ``model=`` picks the
    backend's model (default the one in :data:`PREPARED_BACKENDS`).
    """
    if lang.split("-")[0].lower() != "en" and voice is None and tts is None:
        raise ValueError(
            f"the default voices speak English; pass voice= for lang {lang!r}"
        )
    out = Path(folder) / VOICE_DIRNAME
    out.mkdir(parents=True, exist_ok=True)
    if tts is not None:
        used_backend, used_voice, write = "custom", voice or "", tts
    elif backend == "auto":
        used_backend, used_voice, write = _auto_writer(voice, speed)
    elif backend in PREPARED_BACKENDS:
        used_voice = voice or DEFAULT_VOICES[backend]
        model = model or PREPARED_BACKENDS[backend]
        used_backend = backend
        write = _takes_writer(backend, used_voice, model, takes)
        if not shutil.which("ffmpeg"):
            raise RuntimeError(
                f"the {backend} voice needs ffmpeg to trim and measure its clips"
            )
    else:
        used_voice = voice or DEFAULT_VOICES.get(backend, "")
        used_backend, write = backend, _voxy_writer(backend, used_voice or None, speed)
    ffmpeg = shutil.which("ffmpeg")
    clips: dict[str, dict] = {}
    for utt in plan:
        take_ref = None
        if used_backend in PREPARED_BACKENDS:
            # the take decides the file: a new take or a pin changes the clip
            raw = out / f"{utt.layer}.raw"
            take_ref = write(utt.text, raw)
            # speed is a kokoro option: a take is spoken at its own pace
            stem = _clip_name(utt, used_backend, f"{used_voice}|{take_ref}", 1.0)
        else:
            stem = _clip_name(utt, used_backend, used_voice, speed)
            raw = out / (stem + ".raw.wav")
        final = out / (stem + (".mp3" if ffmpeg else ".wav"))
        if final.is_file():
            raw.unlink(missing_ok=True)
        else:
            if take_ref is None:
                write(utt.text, raw)
            if ffmpeg:
                subprocess.run(
                    [
                        ffmpeg,
                        "-y",
                        "-v",
                        "error",
                        "-i",
                        str(raw),
                        "-af",
                        _TRIM,
                        "-ac",
                        "1",
                        "-b:a",
                        "56k",
                        str(final),
                    ],
                    check=True,
                )
                raw.unlink()
            else:
                raw.replace(final)
        try:
            seconds = _probe_seconds(final) if ffmpeg else _wav_seconds(final)
        except ValueError as e:  # a clip trimmed to nothing: ffprobe says N/A
            raise RuntimeError(f"no speech in the clip for {utt.text!r}") from e
        clips[utt.id] = {
            "file": f"{VOICE_DIRNAME}/{final.name}",
            "dur": round(seconds, 3),
            "layer": utt.layer,
            "text": utt.text,
            **({"take": take_ref} if take_ref else {}),
        }
    manifest = {
        "backend": used_backend,
        "voice": used_voice,
        **({"model": model} if used_backend in PREPARED_BACKENDS else {}),
        "lang": lang,
        "clips": clips,
    }
    (out / MANIFEST_FILE).write_text(
        json.dumps(manifest, indent=1, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return manifest
