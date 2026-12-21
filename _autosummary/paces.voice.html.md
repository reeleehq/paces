# paces.voice

Eyes-free voice for the flow player: what to say, and the audio for it.

A step document can be followed without looking at the screen when the player
speaks three things: the **counts** (numbers), the **names** (steps, rounds) and
the **cues** (the how-to-do-it-well text). The audio is generated when the
player folder is rendered, never at play time, and lives only in that folder
(`voice/` plus `voice/manifest.json`): it is routine data, not package data.

Two halves, so each can be used alone:

- [`voice_plan()`](#paces.voice.voice_plan) is pure: the utterances (id, layer, text) a document needs.
  The ids are the ones `flow-voice.js` looks up, so the two files must agree.
- [`synthesize()`](#paces.voice.synthesize) turns a plan into audio files and the manifest the player
  reads (each clip’s file and *measured* length; the player schedules from those
  lengths so voices never overlap).

Text to speech costs nothing by default: the fleet’s speech facade `voxy` with
its local `kokoro` voices, or the operating system’s own voice (`say`). A
paid service is reachable only by naming it in `backend=` (the premium tier,
`backend="elevenlabs"`): its audio is prepared once and kept as voxy *takes*
(`voxy.Takes`, a store shared by every document), so a line any routine has
already said in that voice is reused, never paid for twice, and
[`pending_characters()`](#paces.voice.pending_characters) says what a render would bill before it runs. `voxy` is an
optional extra (`paces[voice]`) and imported only when audio is made;
`tts=` injects any `(text, path) -> None` writer, which is how the tests run
with no speech engine.

### Module Attributes

| [`AUTO_BACKENDS`](#paces.voice.AUTO_BACKENDS)     | both are free and local.                                                                                                          |
|--------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------------|
| [`DEFAULT_VOICES`](#paces.voice.DEFAULT_VOICES)    | Default voice per backend, for English documents; pass `voice=` for another language.                                             |
| [`PREPARED_BACKENDS`](#paces.voice.PREPARED_BACKENDS) | never on the fly, always through a takes store, so each line is rendered once and reused across documents.                        |
| [`MIN_COUNT`](#paces.voice.MIN_COUNT)         | The longest count a document asks for is bounded; the count-in and a timed step's last seconds always need the first few numbers. |

### Functions

| `count_id`(k)                                                                                 |                                                                                                                            |
|-----------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------------------|
| `cue_id`(cue)                                                                                 |                                                                                                                            |
| `name_id`(step)                                                                               |                                                                                                                            |
| [`pending_characters`](#paces.voice.pending_characters)(plan, \*, backend[, ...]) | Characters a render with a paid `backend` would bill: the plan's texts with no take yet in `takes` (default voxy's store). |
| `round_id`(r, of)                                                                             |                                                                                                                            |
| [`synthesize`](#paces.voice.synthesize)(plan, folder, \*[, backend, ...]) | Write one audio file per utterance into `folder/voice/` and the manifest.                                                  |
| [`voice_plan`](#paces.voice.voice_plan)(doc, \*[, strings])               | The utterances `doc` needs, in speaking order and without duplicates.                                                      |

### Classes

| [`Utterance`](#paces.voice.Utterance)(id, layer, text)   | One thing to say: `id` is the clip id the player looks up.   |
|-------------------------------------------------------------------------------|--------------------------------------------------------------|

### paces.voice.AUTO_BACKENDS *= ('kokoro', 'say')*

both are free and local.

* **Type:**
  Backends tried in order when `backend="auto"`

### paces.voice.DEFAULT_VOICES *= {'elevenlabs': 'EXAVITQu4vr4xnSDxMaL', 'kokoro': 'af_heart', 'say': 'Samantha'}*

Default voice per backend, for English documents; pass `voice=` for another language.
ElevenLabs: “Sarah” (warm, reassuring, American; a stock voice on every account).

### paces.voice.MIN_COUNT *= 3*

The longest count a document asks for is bounded; the count-in and a timed
step’s last seconds always need the first few numbers.

### paces.voice.PREPARED_BACKENDS *= {'elevenlabs': 'eleven_multilingual_v2'}*

never on the fly, always through a takes store, so each line is
rendered once and reused across documents. Value: the default model.

* **Type:**
  Paid backends

### *class* paces.voice.Utterance(id, layer, text)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One thing to say: `id` is the clip id the player looks up.

### paces.voice.pending_characters(plan, `*`, backend, voice=None, model=None, takes=None)

Characters a render with a paid `backend` would bill: the plan’s texts
with no take yet in `takes` (default voxy’s store). Zero for free backends.

* **Return type:**
  [`int`](https://docs.python.org/3/builtins/functions.html#int)

### paces.voice.synthesize(plan, folder, `*`, backend='auto', voice=None, speed=1.0, tts=None, lang='en', model=None, takes=None)

Write one audio file per utterance into `folder/voice/` and the manifest.

Returns the manifest: `{"backend", "voice", "lang", "clips": {id: {file,
dur, layer, text}}}` with `file` relative to `folder` and `dur` the
clip’s measured length in seconds. Clips are trimmed of leading and trailing
silence and encoded as mp3 when `ffmpeg` is available (wav otherwise).
A clip already there for the same text, voice and backend is reused.

`backend="auto"` takes the first free local backend that works (`kokoro`,
then the system voice). `tts=` replaces the speech engine entirely.

A paid backend (`"elevenlabs"`, see [`PREPARED_BACKENDS`](#paces.voice.PREPARED_BACKENDS)) reads and
writes a takes store (`takes=`, default `voxy.Takes()`): a line with a
take is copied from it, only a new line is rendered (and billed), and each
clip’s manifest entry names its take (`take`). `model=` picks the
backend’s model (default the one in [`PREPARED_BACKENDS`](#paces.voice.PREPARED_BACKENDS)).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### paces.voice.voice_plan(doc, `*`, strings=None)

The utterances `doc` needs, in speaking order and without duplicates.

Counts: the numbers `1..N` for the longest counted step (at least three,
for the count-in and a timed step’s last seconds). Names: every step with a
name, and “round r of n” for every repeating step that has children. Cues:
every cue anchored to a step (the player decides which are spoken, and when).

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Utterance`](#paces.voice.Utterance)]
