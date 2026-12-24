> built 2026-12-24 02:24 UTC from 074bf94 (main) · paces 0.0.65. Details: build_info.json

# index.html.md

# paces

Turn instructional media into structured, interactive learning material.
*Put it through its paces.*

Take a video of someone teaching something — a dance routine, a kata, a
recipe — plus, optionally, notes and a steering prompt. `paces` segments it
into named steps, builds a structured **step document** (an AST for
step-by-step instruction), and renders that into learning material: a
practice page with counts and deep links today, other guides later.

```bash
pip install paces
```

## Renderings

`paces render document.json --renderer html|flow|card --output ...` (and `paces schema` writes the document’s JSON Schema):

- `html`: the practice page below.
- `flow`: a folder with a static step-through player (manual or timed; nested steps and repeats shown as structure). A second routine is a different `document.json`. With the `voice` extra (`paces[voice]`, free local voices) and `--voice true` the player also speaks the counts, the step names and the coaching cues (three switches); the loop clip follows the count’s pace.
- `card`: a one- or two-sheet printable card, as HTML or, with the `pdf` extra (`paces[pdf]`), a PDF (`--output routine.pdf`, `--paper letter`).

An agent skill ships in the package (`paces/data/skills/paces/`), installable with `gh skill`.

## Quick example

```python
from paces import segment, to_document, render_html

seg = segment(
    "https://youtu.be/q_TUyxUhoEw",
    steps=[
        ("Mise en place", 2),
        ("Pas pieds pointe et ronde", 6),
        ("Soleil avec les bras", 4),
        ("Déhanchés", 8),
    ],
    grid={"unit": "eight", "subdivisions": 8, "tempoBpm": "129.2", "origin": "51.2"},
)
doc = to_document(
    seg,
    doc_id="que-calor",
    title="Chorégraphie Que Calor",
    source="https://youtu.be/q_TUyxUhoEw",
)
open("page.html", "w").write(render_html(doc))
```

The page lists every step with its counts, links each one back into the video
(both the at-tempo run-through and the slow breakdown, when both are known),
and — because the document carries a metric grid — includes a count-along
transport that paces you through the routine at the measured tempo.

Same thing from the shell:

```bash
paces segment VIDEO_URL --steps steps.json --grid grid.json --output seg.json
paces to-document seg.json --source VIDEO_URL --title "My routine" --output document.json
paces suggest-excerpts document.json --output document.json   # mark each block's loop window
paces derive document.json --media routine.mp4   # real loop clips + gifs + posters
paces render document.json --output page.html
```

`derive` (`pip install paces[media]`) cuts a loopable mp4, a palette-quality
gif and a poster for every excerpt-bearing span, writes them to `media/` next
to the document, and the practice page embeds them as looping clips. Crop
recipes persist in a hand-overridable `document.recipes.json` sidecar; the
`subject_locator=` seam (default: no crop) is where pose-based auto-crop
plugs in. Design record: `docs/adr/0005-media-derivation.md`.

Auto-crop to the people in frame with `pip install paces[pose]`, then
`paces derive doc.json --media routine.mp4 --subject-locator paces.pose:rtmlib_pose`
(or `subject_locator=paces.pose.rtmlib_pose` from Python). It probes each
excerpt window at ~5 fps and reports every person it sees; the crop policy
stays in the core, so two people in frame get one box around both. The extra
itself is [rtmlib](https://github.com/Tau-J/rtmlib) (Apache-2.0, pure Python)
and onnxruntime (MIT), with model weights downloaded on first use. Detection is
YOLOX (Apache-2.0); what is barred from every extra here — rather than
quarantined into one — is the **ultralytics** distribution, which is AGPL-3.0.

What it pulls in is a different question, and worth stating plainly: rtmlib
requires opencv, and opencv’s *bundled FFmpeg* is **GPL-3.0-or-later on macOS
wheels of the versions measured (4.12.0.88 / 4.13.0.92)** (built `--enable-gpl`
with libx264/libx265) though LGPL-2.1-or-later on manylinux and Windows — a
per-version fact, not a per-platform one: the 5.0.0.93 macOS x86_64 wheel ships
no FFmpeg at all. This is measured from the shipped binaries — the wheels’ own
`LICENSE-3RD-PARTY.txt` never mentions x264. `paces[media]` already brings such
a wheel, so `[pose]` adds a second copy rather than a higher tier. Worse:
rtmlib’s own metadata requires *both* `opencv-python` *and*
`opencv-contrib-python`, unpinned, so a plain `pip install paces[media,pose]`
ends up with two distributions owning one `cv2` — harmless until either is
uninstalled, at which point the survivor’s `cv2` can be left with files
missing (issue #20). rtmlib only calls plain `cv2` APIs (`VideoCapture`,
`dnn.readNetFromONNX`, drawing helpers — nothing contrib-only), so `[media]`’s
`opencv-contrib-python` already covers it; to keep the closure
single-provider, install in two steps instead of one:

```bash
pip install "paces[media]"                    # opencv-contrib-python, the fleet's one cv2
pip install --no-deps "rtmlib>=0.0.16,<0.1"   # skip rtmlib's own opencv-* re-declaration
pip install onnxruntime tqdm                  # rtmlib's other real deps (numpy already arrives via opencv)
```

`paces.pose.check_pose_requirements()` reports what you have, and names the
repair command if both providers are already present.

## How it thinks

**Analysis and rendering are separate phases** with a serialisable document
between them — like a parser emitting an AST and a backend interpreting it.
Renderers depend on the document, never on the analyser.

**Segmentation is a seam, not a stage.** `segment(media, segmenter=...)` —
segmenters are registered capabilities, the default follows from what is
present, and “the user typed the boundaries” is a first-class segmenter, not
a fallback. A segmenter that cannot *name* steps returns honest unnamed
boundaries (`flags: ['naming-abstained']`) rather than inventing names.

**The document keeps what the learner actually counts.** A dance step lasts
“4 eights”, not “14.86 seconds” — seconds are derived from the metric grid
(tempo + origin), never stored. A step can have *several* source spans (the
run-through and the breakdown are the same step seen twice). Uncertainty is
content (`OpenQuestion`), and human edits are protected from regeneration
(`Lock`).

## The evidence layer

The document is the *contract*; the machine evidence behind it — the
speech/music split, the metric grid, the beats, the transcript, the step
candidates, the crop recipes, and the lineage between them — lives in a
[`lacing`](https://github.com/reeleehq/lacing) store, and the document is a
**projection** of it. The document is derivable from the store; the store is
not derivable from the document.

```python
from lacing import MemoryStore                 # pip install 'paces[lacing]'
from paces import segment, from_store, to_store
from paces.model import dumps_document

grid = {"unit": "eight", "subdivisions": 8, "tempoBpm": "129.2", "origin": "51.2"}
asset_sha256 = "a" * 64                        # lacing.hash_file(video) in real use
seg = segment(None, steps=[("Mise en place", 2), ("Déhanchés", 8)], grid=grid)

store = MemoryStore()                          # or SqliteStore('project.annot')
guide = dict(doc_id="que-calor", title="Que Calor", domain="dance",
             source="https://youtu.be/q_TUyxUhoEw")

write = to_store(seg, store=store, asset_id=asset_sha256, **guide)

dumps_document(from_store(store, asset_id=asset_sha256)) == dumps_document(write.document)
# True — the projection is exact

to_store(seg, store=store, asset_id=asset_sha256, **guide).written
# 0 — a re-run of the same analysis writes nothing
```

The store is injected, never constructed for you: `MemoryStore()` in tests, a
`SqliteStore` for a project sidecar, any `dol` store that conforms. Annotation
ids are derived (`uuid5`) from the evidence they stand for, so a re-derivation
*is* the same annotation — which is what keeps `was_derived_from` lineage
resolving and lets `write.document`’s `Origin.annotationId` be committed. Rows
whose value digest did not change are left completely alone, so freshness does
not fire on a no-op re-run.

`to_store` is a **re-derivation** of the guide, not a merge into it: a step
that no longer exists is dropped rather than left to be resurrected by the
next projection. Pruning only ever touches this asset, this `doc_id`, and the
guide’s own tiers. Evidence *about the asset* — the speech/music split, the
beats, the transcript — is shared by every guide over that asset and is never
pruned, so one guide can’t delete what another’s lineage points at; a
re-measure adds a row under a new content-derived key and the old one stays.
`prune=False` opts out of the rest.

Analysis a `Segmentation` cannot carry rides along as keywords: `passes=`
(the speech/music split), `beats=`, `transcript=`, `cues=`, `recipes=`. What
stays on the document and never flows back into the store: `locks`,
`questions`, `artifacts`, and span `excerpt` windows — those are human
decisions, not measurements. Full table and rationale in
`docs/07-annotation-model.md` §6.

`import paces` does not import `lacing`: the core stays pydantic-only, and
`paces.to_store` resolves the extra on first use.

## The pieces

| you want                                     | reach for                                                                                                                                                                                                                                                                                                                                                                                               |
|----------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| cut media into steps                         | `segment(media, steps=..., grid=...)` → `Segmentation`                                                                                                                                                                                                                                                                                                                                                  |
| explicit/human boundaries                    | `segment(media, boundaries=[...], steps=[names])`                                                                                                                                                                                                                                                                                                                                                       |
| keep a human’s corrections across re-runs    | `segment(..., corrections=[split(t), merge(t), pin((s, e)), forbid(t, (s, e)), absent(t)])` — from `paces.corrections`; a time-keyed log, replayed as constraints, anything it could not honour flagged                                                                                                                                                                                                 |
| ask a human to check a segmentation          | `paces ask seg.json --media video.mp4 --output ask.html` → they confirm the step count, tap along to add cuts (or, when nothing was found, tap the cuts themselves), strike wrong ones → `answers.json` → `paces segment ... --answers answers.json`. The versioned proposal/answers JSON (`load_answers` → `Answers(k, corrections, boundaries)`) is the contract any other UI (or an agent) can speak |
| use the video’s own chapters                 | `segment(media, metadata=<yt-dlp info.json>)`                                                                                                                                                                                                                                                                                                                                                           |
| measure the grid from the media              | `segment(local_media, steps=[(name, counts), ...])` — no grid needed; tempo + structure measured, origin estimated and flagged (`pip install paces[audio]`)                                                                                                                                                                                                                                             |
| protect edits from regeneration              | `apply_edits(doc, patches, by="user:you")` + `merge_regenerated(committed, fresh)`                                                                                                                                                                                                                                                                                                                      |
| the committed artifact                       | `to_document(seg, ...)` → `StepDocument`                                                                                                                                                                                                                                                                                                                                                                |
| real clips/gifs/posters for the page         | `derive_document(doc, media=..., doc_path=...)` / `paces derive` (`pip install paces[media]`)                                                                                                                                                                                                                                                                                                           |
| auto-crop those clips to the people in frame | `derive(..., subject_locator=paces.pose.rtmlib_pose)` / `--subject-locator paces.pose:rtmlib_pose` (`pip install paces[pose]`)                                                                                                                                                                                                                                                                          |
| persist the analysis behind a document       | `to_store(seg, store=..., asset_id=...)` / `from_store(store, asset_id=...)` (`pip install paces[lacing]`)                                                                                                                                                                                                                                                                                              |
| a practice page                              | `render_html(doc)`                                                                                                                                                                                                                                                                                                                                                                                      |
| wall-clock times from counts                 | `resolve(doc)`                                                                                                                                                                                                                                                                                                                                                                                          |
| sanity checks                                | `validate_document(doc)`                                                                                                                                                                                                                                                                                                                                                                                |
| what segmenters exist                        | `capabilities()` / `paces list-segmenters`                                                                                                                                                                                                                                                                                                                                                              |
| add a segmenter                              | `register(Capability(name=..., gives="segmentation", target="mymod:fn", needs={...}))` — a new file, nothing edited                                                                                                                                                                                                                                                                                     |

## Status

Young and moving. The document schema is validated by round-tripping a real
proof of concept ([an interactive dance-practice
page](https://thorwhalen.com/que_calor_dance/)) through it — see
`tests/test_roundtrip_poc.py`. Media derivation (auto-cropped looping clips)
and the evidence layer have landed; intrinsic segmenters (scene/beat/speech
detection) are designed (see `docs/`) and arrive next.


# api.html.md

# API reference

| [`paces`](_autosummary/paces.html.md#module-paces)   | Turn instructional media into structured, interactive learning material.   |
|-----------------------------------------------------------------------|----------------------------------------------------------------------------|


# _autosummary/paces.html.md

# paces

Turn instructional media into structured, interactive learning material.

Take a video of someone teaching something — plus, optionally, notes and a
steering prompt — segment it into named steps, build a structured step
document (the AST), and render that into learning material: a practice page
today, other guides later. *Put it through its paces.*

Two phases, one contract between them:

- **Analyse** — [`segment()`](_autosummary/paces.html.md#paces.segment) cuts media into steps. Segmentation is a seam,
  not a stage: segmenters are registered capabilities and the default follows
  from what is present (ADR-0003).
- **Render** — renderers consume the [`StepDocument`](_autosummary/paces.html.md#paces.StepDocument) and never the
  analyser.

Quickstart:

```default
from paces import segment, to_document, render_html

seg = segment(
    "https://youtu.be/...",
    steps=[("Warm-up", 2), ("The turn", 4), ("Finale", 2)],
    grid={"unit": "eight", "subdivisions": 8,
          "tempoBpm": "129.2", "origin": "51.2"},
)
doc = to_document(seg, doc_id="my-routine", title="My routine",
                  source="https://youtu.be/...")
html = render_html(doc)
```

### Functions

| [`dumps_document`](_autosummary/paces.html.md#paces.dumps_document)(doc)                                | Serialise a document to its canonical wire form.                                                                                                                         |
|-----------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`loads_document`](_autosummary/paces.html.md#paces.loads_document)(text)                               | Parse a document from its wire form (accepts camelCase or snake_case).                                                                                                   |
| [`resolve`](_autosummary/paces.html.md#paces.resolve)(doc)                                       | Compute absolute metric offsets (and wall-clock times, when the grid allows) for every step.                                                                             |
| [`seconds_per_unit`](_autosummary/paces.html.md#paces.seconds_per_unit)(grid)                             | Seconds one domain unit lasts under *grid*, or None without a tempo.                                                                                                     |
| [`validate_document`](_autosummary/paces.html.md#paces.validate_document)(doc)                             | Semantic checks beyond the schema.                                                                                                                                       |
| [`segment`](_autosummary/paces.html.md#paces.segment)([media, segmenter, steps, ...])            | Cut *media* into named steps, using whatever else is present.                                                                                                            |
| [`register`](_autosummary/paces.html.md#paces.register)(capability)                               | Register a segmentation capability; returns it for assignment.                                                                                                           |
| [`capabilities`](_autosummary/paces.html.md#paces.capabilities)()                                     | The registered capability catalog (read-only view).                                                                                                                      |
| [`measure_grid`](_autosummary/paces.html.md#paces.measure_grid)(media, \*[, unit, subdivisions, ...]) | Measure tempo, macro-structure and (estimated) origin from *media*.                                                                                                      |
| [`to_document`](_autosummary/paces.html.md#paces.to_document)(seg, \*[, doc_id, title, source, ...]) | Project a segmentation into a fresh step document.                                                                                                                       |
| [`suggest_excerpts`](_autosummary/paces.html.md#paces.suggest_excerpts)(document, \*[, units, role, ...]) | Fill each step's first *role* span with a suggested `excerpt`.                                                                                                           |
| [`derive_document`](_autosummary/paces.html.md#paces.derive_document)(document, \*, media[, ...])        | Derive media for every excerpt-bearing span and return the updated document (the caller persists it; media and recipes are written here).                                |
| [`full_frame`](_autosummary/paces.html.md#paces.full_frame)(query)                                  | The default locator: no crop, ever — a real implementation of the contract whose honest answer is `None` (docs/09: the seam must be "genuinely pluggable and nullable"). |
| [`resolve_crop_box`](_autosummary/paces.html.md#paces.resolve_crop_box)(observation, \*, frame_size)      | The locator-agnostic crop policy: observation → ONE static box.                                                                                                          |
| [`check_media_requirements`](_autosummary/paces.html.md#paces.check_media_requirements)()                         | Two-channel media preflight (ADR-0005 §2), reported distinctly:                                                                                                          |
| [`apply_edits`](_autosummary/paces.html.md#paces.apply_edits)(doc, edits, \*, by[, at, reason])      | Apply typed patches to a document, recording a Lock per edit.                                                                                                            |
| [`merge_regenerated`](_autosummary/paces.html.md#paces.merge_regenerated)(committed, fresh)                | Merge a fresh analysis projection against the committed document.                                                                                                        |
| [`render_html`](_autosummary/paces.html.md#paces.render_html)(doc)                                   | The practice page: steps, counts, deep links, captions, and (with a grid) the count-along transport.                                                                     |

### Classes

| [`StepDocument`](_autosummary/paces.html.md#paces.StepDocument)(\*[, kind, schemaVersion, lang, ...])   | The committed, hand-editable, git-diffable step document — the AST.                                                                                                                                                                                                            |
|-------------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`Step`](_autosummary/paces.html.md#paces.Step)(\*, id, name, duration[, description, ...])     | One named piece of the routine — the unit a learner practises.                                                                                                                                                                                                                 |
| [`Measure`](_autosummary/paces.html.md#paces.Measure)(\*, value, unit)                             | A duration in the DOMAIN's own unit — never seconds unless the domain's unit is seconds.                                                                                                                                                                                       |
| [`MetricGrid`](_autosummary/paces.html.md#paces.MetricGrid)(\*, unit[, subdivisions, ...])            | How the domain unit relates to wall-clock time, when it does at all.                                                                                                                                                                                                           |
| [`Source`](_autosummary/paces.html.md#paces.Source)(\*, id, kind, uri[, assetId, ...])            | One input the document's spans refer into (a video, a notes doc, ...).                                                                                                                                                                                                         |
| [`SourceSpan`](_autosummary/paces.html.md#paces.SourceSpan)(\*, source[, role, end, excerpt, ...])    | ONE step's presence in ONE source, in ONE role.                                                                                                                                                                                                                                |
| [`ArtifactRef`](_autosummary/paces.html.md#paces.ArtifactRef)(\*, role, uri[, assetId, mime, ...])     | WHAT a derived file is, never HOW it was made — the recipe lives in the evidence layer (`paces.evidence`, tier `derivation`) and in the committed span-address-keyed `<stem>.recipes.json` sidecar (ADR-0005 §3), which stay in step: both are keyed by the same span address. |
| [`Cue`](_autosummary/paces.html.md#paces.Cue)(\*, id, kind, text, anchor[, duration, ...])     | A landmark the learner can hear or watch for (a lyric, a count, ...).                                                                                                                                                                                                          |
| [`Anchor`](_autosummary/paces.html.md#paces.Anchor)(\*, step[, offset])                           | Where a cue attaches: a step, plus an optional relative offset in the domain unit.                                                                                                                                                                                             |
| [`OpenQuestion`](_autosummary/paces.html.md#paces.OpenQuestion)(\*, id, text[, status, ...])            | The POC's `note` fields, promoted: uncertainty and its resolution are first-class content, not scratch.                                                                                                                                                                        |
| [`Note`](_autosummary/paces.html.md#paces.Note)(\*, text[, quote, authority, attrs])            | A document-level note that says whose words it is.                                                                                                                                                                                                                             |
| [`Lock`](_autosummary/paces.html.md#paces.Lock)(\*, path, by, at[, was, reason])                | A human (or approved-AI) decision that regeneration MUST NOT overwrite.                                                                                                                                                                                                        |
| [`Origin`](_autosummary/paces.html.md#paces.Origin)(\*[, annotationId, valueDigest, ...])         | Back-reference into the evidence layer: why this node says what it says, and what a regeneration may replace.                                                                                                                                                                  |
| [`Segmentation`](_autosummary/paces.html.md#paces.Segmentation)(\*[, steps, boundaries, unit, ...])     | What every segmenter returns.                                                                                                                                                                                                                                                  |
| [`SegStep`](_autosummary/paces.html.md#paces.SegStep)(\*, id[, name, spans, confidence, ...])      | One named piece of the media, as an analysis result.                                                                                                                                                                                                                           |
| [`Capability`](_autosummary/paces.html.md#paces.Capability)(\*, name, gives, summary, target)         | What one method needs, gives, and costs.                                                                                                                                                                                                                                       |
| [`GridMeasurement`](_autosummary/paces.html.md#paces.GridMeasurement)(\*, grid, confidence[, ...])         | A measured grid, how much to trust it, and the evidence why.                                                                                                                                                                                                                   |
| [`ExcerptResult`](_autosummary/paces.html.md#paces.ExcerptResult)(document[, flags, suggested])          | The updated document plus the honesty flags.                                                                                                                                                                                                                                   |
| [`DeriveResult`](_autosummary/paces.html.md#paces.DeriveResult)(document[, flags, derived])             | What a derive run did: the updated document, the honesty flags, and one row per derived (or byte-stably reused) span.                                                                                                                                                          |
| [`DirStore`](_autosummary/paces.html.md#paces.DirStore)(rootdir)                                    | Minimal `MutableMapping[str, bytes]` over files under a root directory, keyed by relative POSIX paths (`media/b4.mp4`).                                                                                                                                                        |
| [`LocateQuery`](_autosummary/paces.html.md#paces.LocateQuery)(media_path, start_s, end_s, ...)         | What a `subject_locator` is asked: one excerpt window of one media file, with read-only hints.                                                                                                                                                                                 |
| [`SubjectObservation`](_autosummary/paces.html.md#paces.SubjectObservation)(samples)                          | Timed raw region evidence: `samples[i] = (t_s, (box, box, ...))` — one region tuple per probed instant.                                                                                                                                                                        |

### *class* paces.Anchor(`*`, step, offset=None)

Bases: `_Base`

Where a cue attaches: a step, plus an optional relative offset in the
domain unit. NEVER an absolute time.

#### model_config *: [ClassVar](https://docs.python.org/3/library/typing.html#typing.ClassVar)[ConfigDict]* *= {'alias_generator': <function to_camel>, 'extra': 'forbid', 'populate_by_name': True}*

Configuration for the model, should be a dictionary conforming to [`ConfigDict`][pydantic.config.ConfigDict].

### *class* paces.ArtifactRef(\*, role, uri, assetId=None, mime=None, width=None, height=None, durationS=None, derivedFrom=None, attrs=<factory>)

Bases: `_Base`

WHAT a derived file is, never HOW it was made — the recipe lives in the
evidence layer (`paces.evidence`, tier `derivation`) and in the
committed span-address-keyed `<stem>.recipes.json` sidecar (ADR-0005 §3),
which stay in step: both are keyed by the same span address.

#### model_config *: [ClassVar](https://docs.python.org/3/library/typing.html#typing.ClassVar)[ConfigDict]* *= {'alias_generator': <function to_camel>, 'extra': 'forbid', 'populate_by_name': True}*

Configuration for the model, should be a dictionary conforming to [`ConfigDict`][pydantic.config.ConfigDict].

### *class* paces.Capability(`*`, name, gives, summary, target, needs=frozenset({}), reads=frozenset({}), boosts=dict(), requires=(), licence='MIT', base=0.0, s_per_min=0.0, usd_per_hour=0.0, device='cpu', fixed_s=0.0, resolution_s=1.0, calibrated_on=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

What one method needs, gives, and costs. Selection reads ONLY this.

The record from `docs/alignment/06 §1.2`, reused unchanged so the
eventual planner and the segmenter registry share one declaration format.
`target` is a lazy `"module:func"` ref — listing a heavy capability
must not import its dependencies.

### *class* paces.Cue(\*, id, kind, text, anchor, duration=None, source=None, atS=None, label=None, attrs=<factory>)

Bases: `_Base`

A landmark the learner can hear or watch for (a lyric, a count, …).

#### model_config *: [ClassVar](https://docs.python.org/3/library/typing.html#typing.ClassVar)[ConfigDict]* *= {'alias_generator': <function to_camel>, 'extra': 'forbid', 'populate_by_name': True}*

Configuration for the model, should be a dictionary conforming to [`ConfigDict`][pydantic.config.ConfigDict].

### *class* paces.DeriveResult(document, flags=list(), derived=list())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

What a derive run did: the updated document, the honesty flags, and
one row per derived (or byte-stably reused) span.

### *class* paces.DirStore(rootdir)

Bases: [`MutableMapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.MutableMapping)

Minimal `MutableMapping[str, bytes]` over files under a root
directory, keyed by relative POSIX paths (`media/b4.mp4`).

The default backend of the ADR-0005 store seam — stdlib-only so the
pydantic-only core stays intact (ADR-0004). Inject a `dol`/`s3dol`
store for other backends; the key contract (document-relative POSIX uri)
is backend-independent.

### *class* paces.ExcerptResult(document, flags=list(), suggested=list())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

The updated document plus the honesty flags.

### *class* paces.GridMeasurement(`*`, grid, confidence, flags=(), evidence=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

A measured grid, how much to trust it, and the evidence why.

### *class* paces.LocateQuery(media_path, start_s, end_s, frame_width, frame_height, step_id, tags=())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

What a `subject_locator` is asked: one excerpt window of one media
file, with read-only hints. Times are float seconds — a computed view,
like [`paces.model.resolve()`](_autosummary/paces.model.html.md#paces.model.resolve)’s output, never the stored document.

### *class* paces.Lock(`*`, path, by, at, was=None, reason=None)

Bases: `_Base`

A human (or approved-AI) decision that regeneration MUST NOT overwrite.

#### model_config *: [ClassVar](https://docs.python.org/3/library/typing.html#typing.ClassVar)[ConfigDict]* *= {'alias_generator': <function to_camel>, 'extra': 'forbid', 'populate_by_name': True}*

Configuration for the model, should be a dictionary conforming to [`ConfigDict`][pydantic.config.ConfigDict].

### *class* paces.Measure(`*`, value, unit)

Bases: `_Base`

A duration in the DOMAIN’s own unit — never seconds unless the domain’s
unit is seconds.

#### model_config *: [ClassVar](https://docs.python.org/3/library/typing.html#typing.ClassVar)[ConfigDict]* *= {'alias_generator': <function to_camel>, 'extra': 'forbid', 'populate_by_name': True}*

Configuration for the model, should be a dictionary conforming to [`ConfigDict`][pydantic.config.ConfigDict].

### *class* paces.MetricGrid(`*`, unit, subdivisions=1, tempoBpm=None, origin=None, originSource=None)

Bases: `_Base`

How the domain unit relates to wall-clock time, when it does at all.

Optional by design: a “reps” domain has no grid; a dance routine does —
and the grid is what drives the metronome and [`resolve()`](_autosummary/paces.html.md#paces.resolve).

A non-positive tempo or subdivision count is unrepresentable, not merely
discouraged: a zero tempo makes every duration infinite and every
`seconds_per_unit` division a crash, so “tempo unknown” is spelled
`tempo_bpm=None`, never `"0"`.

#### model_config *: [ClassVar](https://docs.python.org/3/library/typing.html#typing.ClassVar)[ConfigDict]* *= {'alias_generator': <function to_camel>, 'extra': 'forbid', 'populate_by_name': True}*

Configuration for the model, should be a dictionary conforming to [`ConfigDict`][pydantic.config.ConfigDict].

### *class* paces.Note(\*, text, quote=None, authority=None, attrs=<factory>)

Bases: `_Base`

A document-level note that says whose words it is.

A plain string note is the document’s own words; a `Note` adds the `quote`
behind it (with `quote.by`: who said it) and `authority`, so a renderer can label
it (“Your coach”) the way it labels a cue (paces#112). `attrs` is the open bag.

#### model_config *: [ClassVar](https://docs.python.org/3/library/typing.html#typing.ClassVar)[ConfigDict]* *= {'alias_generator': <function to_camel>, 'extra': 'forbid', 'populate_by_name': True}*

Configuration for the model, should be a dictionary conforming to [`ConfigDict`][pydantic.config.ConfigDict].

### *class* paces.OpenQuestion(\*, id, text, status='open', resolution=None, evidence=<factory>)

Bases: `_Base`

The POC’s `note` fields, promoted: uncertainty and its resolution are
first-class content, not scratch.

#### model_config *: [ClassVar](https://docs.python.org/3/library/typing.html#typing.ClassVar)[ConfigDict]* *= {'alias_generator': <function to_camel>, 'extra': 'forbid', 'populate_by_name': True}*

Configuration for the model, should be a dictionary conforming to [`ConfigDict`][pydantic.config.ConfigDict].

### *class* paces.Origin(`*`, annotationId=None, valueDigest=None, generatedBy=None, confidence=None)

Bases: `_Base`

Back-reference into the evidence layer: why this node says what it says,
and what a regeneration may replace.

#### model_config *: [ClassVar](https://docs.python.org/3/library/typing.html#typing.ClassVar)[ConfigDict]* *= {'alias_generator': <function to_camel>, 'extra': 'forbid', 'populate_by_name': True}*

Configuration for the model, should be a dictionary conforming to [`ConfigDict`][pydantic.config.ConfigDict].

### *class* paces.SegStep(`*`, id, name='', spans=(), confidence=0.0, children=(), source='', evidence=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One named piece of the media, as an analysis result.

`name=''` means “found, not named” — a VALID state, not an error.
`spans` is a tuple because a step legitimately appears in several places
(run-through AND breakdown).

### *class* paces.Segmentation(`*`, steps=(), boundaries=(), unit='seconds', grid=None, confidence=0.0, method='', flags=(), elapsed_s=0.0, spent_usd=0.0)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

What every segmenter returns. Reviewable, re-runnable, arguable.

`boundaries` is separate from `steps` and populated even when naming
failed: nine excellent unnamed cuts are a useful, honest result. `steps`
may be empty while `boundaries` is not.

### *class* paces.Source(\*, id, kind, uri, assetId=None, durationS=None, title=None, attribution=None, rights=None, attrs=<factory>)

Bases: `_Base`

One input the document’s spans refer into (a video, a notes doc, …).

#### model_config *: [ClassVar](https://docs.python.org/3/library/typing.html#typing.ClassVar)[ConfigDict]* *= {'alias_generator': <function to_camel>, 'extra': 'forbid', 'populate_by_name': True}*

Configuration for the model, should be a dictionary conforming to [`ConfigDict`][pydantic.config.ConfigDict].

### *class* paces.SourceSpan(\*, source, role='performance', start, end=None, excerpt=None, marks=None, label=None, caption=None, confidence=None, attrs=<factory>)

Bases: `_Base`

ONE step’s presence in ONE source, in ONE role. A step has a LIST of
these — several roles is the norm, not the exception.

`end=None` means “starts here, extent not recorded” (a deep link is a
point of entry, not an interval; recording an end it does not know would
be invention, not data).

#### model_config *: [ClassVar](https://docs.python.org/3/library/typing.html#typing.ClassVar)[ConfigDict]* *= {'alias_generator': <function to_camel>, 'extra': 'forbid', 'populate_by_name': True}*

Configuration for the model, should be a dictionary conforming to [`ConfigDict`][pydantic.config.ConfigDict].

### *class* paces.Step(\*, id, name, duration, description='', spans=<factory>, artifacts=<factory>, steps=<factory>, repeat=1, optional=False, variantOf=None, tags=<factory>, questions=<factory>, origin=None, locks=<factory>, attrs=<factory>)

Bases: `_Base`

One named piece of the routine — the unit a learner practises.

A step is a step: sub-steps are `Step``s in ``steps`. `repeat` says the
children cycle N times (the POC’s block 9 is `repeat=4` over two
sub-steps — structure, where the original hand-wrote a display override).

#### model_config *: [ClassVar](https://docs.python.org/3/library/typing.html#typing.ClassVar)[ConfigDict]* *= {'alias_generator': <function to_camel>, 'extra': 'forbid', 'populate_by_name': True}*

Configuration for the model, should be a dictionary conforming to [`ConfigDict`][pydantic.config.ConfigDict].

### *class* paces.StepDocument(\*, kind='StepDocument', schemaVersion='0.3.0', id, title, lang='en', domain='generic', metric=None, sources=<factory>, steps=<factory>, cues=<factory>, resources=<factory>, notes=<factory>, questions=<factory>, credits=None, locks=<factory>, attrs=<factory>)

Bases: `_Base`

The committed, hand-editable, git-diffable step document — the AST.

#### model_config *: [ClassVar](https://docs.python.org/3/library/typing.html#typing.ClassVar)[ConfigDict]* *= {'alias_generator': <function to_camel>, 'extra': 'forbid', 'populate_by_name': True}*

Configuration for the model, should be a dictionary conforming to [`ConfigDict`][pydantic.config.ConfigDict].

### *class* paces.SubjectObservation(samples)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Timed raw region evidence: `samples[i] = (t_s, (box, box, ...))` —
one region tuple per probed instant. Deliberately not person-shaped: one
box for a dancer, two for judo, hands + workpiece for cooking. Samples
are transient locator output; only the resolved box is ever persisted.

### paces.apply_edits(doc, edits, `*`, by, at=None, reason=None)

Apply typed patches to a document, recording a Lock per edit.

Each edit is `{"op": "set", "path": ..., "value": ...}` (a single edit
may be passed bare). All edits are validated together — an invalid edit
means NO edit is applied. Editing an already-locked path replaces the
lock (`was` becomes the value this edit overwrote, keeping the last
edit reversible).

```pycon
>>> from paces.model import Measure, Step, StepDocument
>>> doc = StepDocument(id='g', title='G', steps=[
...     Step(id='a', name='old', duration=Measure(value='2', unit='eight'))])
>>> edited = apply_edits(doc, [{'op': 'set', 'path': '/steps/a/name',
...                             'value': 'new'}], by='user:thor')
>>> edited.steps[0].name, edited.steps[0].locks[0].was
('new', 'old')
```

* **Return type:**
  [`StepDocument`](_autosummary/paces.model.html.md#paces.model.StepDocument)

### paces.capabilities()

The registered capability catalog (read-only view).

* **Return type:**
  [`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Capability`](_autosummary/paces.segmenters.html.md#paces.segmenters.Capability)]

### paces.check_media_requirements()

Two-channel media preflight (ADR-0005 §2), reported distinctly:

- `bundled_ffmpeg` — the pip-bundled imageio-ffmpeg binary, which is
  all `derive` needs (mp4/gif via mixing; posters via cv2).
- `system_ffmpeg` — a PATH ffmpeg, which `derive` does NOT need but
  `measure_grid` on non-wav input does (pydub knows nothing of the
  bundled binary). A bundled-only check would report healthy on a
  machine where `measure_grid("video.mp4")` fails.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### paces.derive_document(document, `*`, media, doc_path=None, media_store=None, recipes_path=None, subject_locator=None, aspect=0.8, pad=0.16, roles=('clip', 'gif', 'poster'))

Derive media for every excerpt-bearing span and return the updated
document (the caller persists it; media and recipes are written here).

* **Parameters:**
  * **document** ([`StepDocument`](_autosummary/paces.model.html.md#paces.model.StepDocument)) – the committed document (worked on a deep copy).
  * **media** – local media — one path when exactly one source carries
    excerpts, else `{source_id: path}`.
  * **doc_path** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path) | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – the document’s file path — the anchor for the default
    media store (`<dir>/media/`) and recipes sidecar
    (`<dir>/<stem>.recipes.json`). Without it, `media_store`
    AND `recipes_path` must be given explicitly: a document that
    arrived as data has no directory, and deriving into cwd
    silently would make every written uri a lie (ADR-0005 §1).
  * **media_store** ([`MutableMapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.MutableMapping) | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – `MutableMapping[str, bytes]` keyed by
    document-relative POSIX uri. Default: [`DirStore`](_autosummary/paces.html.md#paces.DirStore) beside
    the document.
  * **recipes_path** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path) | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – the crop-recipes sidecar path.
  * **subject_locator** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`LocateQuery`](_autosummary/paces.derivation.html.md#paces.derivation.LocateQuery)], [`SubjectObservation`](_autosummary/paces.derivation.html.md#paces.derivation.SubjectObservation) | [`None`](https://docs.python.org/3/builtins/constants.html#None)]]) – the ADR-0005 §3 seam; default [`full_frame()`](_autosummary/paces.html.md#paces.full_frame)
    (no crop).
  * **aspect** ([`float`](https://docs.python.org/3/builtins/functions.html#float)) – crop aspect (w/h) the policy forces — only when a locator
    yields regions; never applied to a locked or full-frame box.
  * **pad** ([`float`](https://docs.python.org/3/builtins/functions.html#float)) – padding fraction around the envelope.
  * **roles** ([`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis)]) – which artifact roles to produce, of `("clip", "gif",
    "poster")`.
* **Return type:**
  [`DeriveResult`](_autosummary/paces.derivation.html.md#paces.derivation.DeriveResult)

### paces.dumps_document(doc)

Serialise a document to its canonical wire form.

camelCase keys in declaration order, 2-space indent, UTF-8 readable
(`ensure_ascii=False` equivalent), trailing newline.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### paces.full_frame(query)

The default locator: no crop, ever — a real implementation of the
contract whose honest answer is `None` (docs/09: the seam must be
“genuinely pluggable and nullable”). Pointable replacement: rtmlib pose
boxes (Apache-2.0; never YOLO/ultralytics — AGPL, see ADR-0005 §3).

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

### paces.loads_document(text)

Parse a document from its wire form (accepts camelCase or snake_case).

* **Return type:**
  [`StepDocument`](_autosummary/paces.model.html.md#paces.model.StepDocument)

### paces.measure_grid(media, `*`, unit='eight', subdivisions=8, tempo_bpm=None, origin=None, total_units=None, sample_rate=22050)

Measure tempo, macro-structure and (estimated) origin from *media*.

*media* is a local audio (or audio-bearing) file. *tempo_bpm* and
*origin*, when given, are what the caller already knows: they WIN over
the measured values (a disagreement is flagged, never silently resolved).
*total_units* (the sum of a step list’s durations) buys a sanity check: a
routine that cannot fit inside the detected music region is flagged.

Returns a [`GridMeasurement`](_autosummary/paces.html.md#paces.GridMeasurement); whatever could not be measured stays
honestly `None` on the grid, with a flag naming it.

* **Return type:**
  [`GridMeasurement`](_autosummary/paces.measure.html.md#paces.measure.GridMeasurement)

### paces.merge_regenerated(committed, fresh)

Merge a fresh analysis projection against the committed document.

The rules, in order of authority:

1. **Locked paths keep the committed value** — on the document and on
   every step matched by id, recursively — re-applied by structural
   match, never by bare position (a reorder must not land a locked value
   on the wrong item).
2. Everything else takes the fresh value (regeneration is allowed to
   improve what nobody protected) — except `attrs`, where committed
   wins per key.
3. Committed-only steps survive when protected (locks in their subtree or
   a `user:` origin); unprotected ones are superseded analysis output.
4. Cues, questions, sources and resources are unioned by id (fresh wins on shared
   ids) — analysis rarely regenerates them, and dropping committed content
   silently is the failure this module exists to prevent. `notes` follow
   `_merge_notes()`.
5. Repeated steps are matched by name and time, not by their generated
   `-N` suffix (`_repeat_ids()`): a repeat inserted earlier
   does not move a lock onto the wrong occurrence (paces#50).

Notes (a string, or a `Note`) have no id, so a lock on `/notes/0` keeps that
note at its place; lock the whole `/notes` list to protect them all.

The merged document declares at least the schema version its content needs
([`paces.model.schema_version_needed()`](_autosummary/paces.model.html.md#paces.model.schema_version_needed)).

Edits made through [`apply_edits()`](_autosummary/paces.html.md#paces.apply_edits) are always locked, so “hand edit”
and “protected” coincide by construction; edits made by hand-editing the
JSON without locks are, deliberately, not protected.

* **Return type:**
  [`StepDocument`](_autosummary/paces.model.html.md#paces.model.StepDocument)

### paces.register(capability)

Register a segmentation capability; returns it for assignment.

* **Return type:**
  [`Capability`](_autosummary/paces.segmenters.html.md#paces.segmenters.Capability)

### paces.render_html(doc)

The practice page: steps, counts, deep links, captions, and (with a
grid) the count-along transport. Self-contained; media-free by design —
derived clips arrive via `ArtifactRef` when the media layer exists.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### paces.resolve(doc)

Compute absolute metric offsets (and wall-clock times, when the grid
allows) for every step. Pure; the analogue of walkthru’s
`resolve_timeline`.

Returns a JSON-able dict: `{"unit", "seconds_per_unit", "origin_s",
"total_units", "steps": [{"id", "name", "offset", "duration", "start_s",
"end_s", "repeat", "children": [...]}, ...]}`. Times are floats — this is
a computed view, not the stored document.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### paces.resolve_crop_box(observation, `*`, frame_size, aspect=0.8, pad=0.16, lo=4, hi=96)

The locator-agnostic crop policy: observation → ONE static box.

Union regions per sample → robust percentile envelope (`lo`/`hi`) →
pad → force `aspect` (w/h, expanding the deficient dimension) → clamp
into the frame (shrinking aspect-true when the padded box exceeds it).
`None` in (no observation, or no sample carried a region) → `None`
out: full frame, no policy — no crop is genuinely uncropped.

```pycon
>>> obs = SubjectObservation(samples=((0.0, ((40, 40, 20, 40),)),))
>>> resolve_crop_box(obs, frame_size=(200, 200), pad=0.0, aspect=0.5)
(40, 40, 20, 40)
```

* **Return type:**
  [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`int`](https://docs.python.org/3/builtins/functions.html#int), [`int`](https://docs.python.org/3/builtins/functions.html#int), [`int`](https://docs.python.org/3/builtins/functions.html#int), [`int`](https://docs.python.org/3/builtins/functions.html#int)] | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### paces.seconds_per_unit(grid)

Seconds one domain unit lasts under *grid*, or None without a tempo.

```pycon
>>> seconds_per_unit(MetricGrid(unit='eight', subdivisions=8, tempo_bpm='129.2'))
3.7151702786377707
```

* **Return type:**
  [`float`](https://docs.python.org/3/builtins/functions.html#float) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### paces.segment(media=None, `*`, segmenter=None, steps=None, boundaries=None, grid=None, metadata=None, transcript=None, k=None, corrections=None, media_key=None, catalog=None)

Cut *media* into named steps, using whatever else is present.

Returns a [`Segmentation`](_autosummary/paces.html.md#paces.Segmentation) ALWAYS. A segmenter that cannot name the
steps returns `boundaries` and `steps=()`; when nothing applies the
result is the refused state (`flags=('no-signal', 'try: ...')`), not an
exception.

The seam: `segmenter=None` selects from what is present; a name pins it.

`corrections` is a human’s correction log ([`paces.corrections`](_autosummary/paces.corrections.html.md#module-paces.corrections)):
constraints that survive re-runs. A segmenter that lists
`"corrections"` in `reads` receives the log and honours it itself;
for any other, the log is replayed over its result, and every correction
that could not be honoured is flagged, never dropped. `media_key` names
the rendering of *media* being cut: a correction made against another one
is held back from both paths and flagged `correction-stale` until
[`paces.corrections.migrate_corrections()`](_autosummary/paces.corrections.html.md#paces.corrections.migrate_corrections) moves it (paces#34).

```pycon
>>> seg = segment(boundaries=[0, 10, 20], steps=['intro', 'verse'])
>>> [(s.name, s.spans) for s in seg.steps]
[('intro', ((0.0, 10.0),)), ('verse', ((10.0, 20.0),))]
```

* **Return type:**
  [`Segmentation`](_autosummary/paces.segmentation.html.md#paces.segmentation.Segmentation)

### paces.suggest_excerpts(document, `*`, units=None, role='performance', overwrite=False)

Fill each step’s first *role* span with a suggested `excerpt`.

* **Parameters:**
  * **document** ([`StepDocument`](_autosummary/paces.model.html.md#paces.model.StepDocument)) – the committed document (worked on a deep copy).
  * **units** ([`float`](https://docs.python.org/3/builtins/functions.html#float) | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – `None` (default) → the excerpt is the span’s whole window
    (`start`..\`\`end\`\` — for grid-placed segmentation that IS the
    block’s grid window, which is issue #3’s acceptance). A number →
    the first that-many metric units from the span’s start, computed
    through the document’s grid and clipped to the span’s end.
  * **role** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – which span carries the clip (default `"performance"` — the
    run-through). A step whose spans lack the role is flagged; a
    step with SEVERAL role spans gets a suggestion on the first and
    a `multiple-<role>-spans:` flag for the rest (the POC’s b8
    shape — the other moments still derive once excerpts are set by
    hand or a future picker).
  * **overwrite** ([`bool`](https://docs.python.org/3/builtins/functions.html#bool)) – replace existing excerpts with new suggestions. Off by
    default; replacement never degrades to deletion, and a span-
    locked step abstains entirely (see the module docstring).
* **Return type:**
  [`ExcerptResult`](_autosummary/paces.excerpts.html.md#paces.excerpts.ExcerptResult)

### paces.to_document(seg, `*`, doc_id='guide', title='', source=None, domain='generic', lang='en')

Project a segmentation into a fresh step document.

*source* is the media the spans refer into: a URI string, a
[`Source`](_autosummary/paces.model.html.md#paces.model.Source), or a mapping. Hand edits belong on the
returned document, never back on the segmentation.

* **Return type:**
  [`StepDocument`](_autosummary/paces.model.html.md#paces.model.StepDocument)

### paces.validate_document(doc)

Semantic checks beyond the schema. Returns human-readable issues
(empty list = clean); never raises.

Checks: children durations account for the parent’s (`repeat` included;
only when the children count in the parent’s own unit),
span sources exist, cue anchors point at real steps, step ids are unique
(id-addressed edits and the regeneration merge both key on them — a
duplicate makes those silently ambiguous), and no raw `float` has
leaked onto the no-floats wire through an `attrs` bag or a `Lock.was`
(both typed `Any`, so the schema alone cannot catch this).

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### Modules

| [`ask`](_autosummary/paces.ask.html.md#module-paces.ask)                   | The ask segmenter's interaction half: what the machine proposes, and the page a human answers it on (issue #10, `docs/alignment/07 §7.2–7.4`).                                                                                          |
|-----------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`ask_contract`](_autosummary/paces.ask_contract.html.md#module-paces.ask_contract) | The ask contract as types: the proposal a machine writes and the answers a human returns.                                                                                                                                               |
| [`corrections`](_autosummary/paces.corrections.html.md#module-paces.corrections)   | Human corrections as a replayable log of constraints (issue #10, ADR-0003 §4).                                                                                                                                                          |
| [`cues`](_autosummary/paces.cues.html.md#module-paces.cues)                 | Lexical cue segmenters: subtitles and transcripts → proposed named spans.                                                                                                                                                               |
| [`derivation`](_autosummary/paces.derivation.html.md#module-paces.derivation)     | Media derivation: fill <br/><br/>```<br/>``<br/>```<br/><br/>ArtifactRef\`\`s with real clips, gifs and posters.                                                                                                                        |
| [`edits`](_autosummary/paces.edits.html.md#module-paces.edits)               | Document-layer edit protection: typed patches write Locks; regeneration merges without eating edits.                                                                                                                                    |
| [`excerpts`](_autosummary/paces.excerpts.html.md#module-paces.excerpts)         | Excerpt suggestion: mark the loopable sub-window each step's clip is cut from.                                                                                                                                                          |
| [`known_k`](_autosummary/paces.known_k.html.md#module-paces.known_k)           | Known-K change points: the step count a human gave turns peak-picking into exact change-point detection (paces#39).                                                                                                                     |
| [`landmarks`](_autosummary/paces.landmarks.html.md#module-paces.landmarks)       | A `subject_locator` built from landmarks the caller already holds.                                                                                                                                                                      |
| [`measure`](_autosummary/paces.measure.html.md#module-paces.measure)           | Measure a [`MetricGrid`](_autosummary/paces.model.html.md#paces.model.MetricGrid) from the media itself.                                                                                                                     |
| [`media_paths`](_autosummary/paces.media_paths.html.md#module-paces.media_paths)   | Where a document's relative media lives, and the one boundary it is read within.                                                                                                                                                        |
| [`model`](_autosummary/paces.model.html.md#module-paces.model)               | The paces intermediate representation: the `StepDocument`.                                                                                                                                                                              |
| [`pose`](_autosummary/paces.pose.html.md#module-paces.pose)                 | The pointable `subject_locator`: person boxes from rtmlib pose keypoints.                                                                                                                                                               |
| [`projection`](_autosummary/paces.projection.html.md#module-paces.projection)     | The projection from analysis result to document: `to_document`.                                                                                                                                                                         |
| [`render`](_autosummary/paces.render.html.md#module-paces.render)             | Render a [`StepDocument`](_autosummary/paces.model.html.md#paces.model.StepDocument) into learning material.                                                                                                                 |
| [`render_card`](_autosummary/paces.render_card.html.md#module-paces.render_card)   | The card renderer: one routine on a printable card, as HTML or PDF.                                                                                                                                                                     |
| [`render_flow`](_autosummary/paces.render_flow.html.md#module-paces.render_flow)   | The flow renderer: a static step-through player for any document.                                                                                                                                                                       |
| [`schema`](_autosummary/paces.schema.html.md#module-paces.schema)             | The JSON Schema of a [`StepDocument`](_autosummary/paces.model.html.md#paces.model.StepDocument), for other languages.                                                                                                       |
| [`segmentation`](_autosummary/paces.segmentation.html.md#module-paces.segmentation) | What a segmenter returns: [`Segmentation`](_autosummary/paces.html.md#paces.Segmentation), its [`SegStep`](_autosummary/paces.html.md#paces.SegStep) records and the `Span` they cover — the analysis-result types, with nothing else. |
| [`segmenters`](_autosummary/paces.segmenters.html.md#module-paces.segmenters)     | Segmentation is a seam, not a stage (ADR-0003).                                                                                                                                                                                         |
| [`timed_text`](_autosummary/paces.timed_text.html.md#module-paces.timed_text)     | Timed-text normalisation: any subtitle/transcript shape → `{start, end, text}` rows.                                                                                                                                                    |
| [`tools`](_autosummary/paces.tools.html.md#module-paces.tools)               | Agent-callable tool surface over `paces` — plain functions with JSON-able arguments returning JSON-ready values, deliberately CLI/MCP/HTTP-agnostic.                                                                                    |
| [`voice`](_autosummary/paces.voice.html.md#module-paces.voice)               | Eyes-free voice for the flow player: what to say, and the audio for it.                                                                                                                                                                 |


# _autosummary/paces.ask.html.md

# paces.ask

The ask segmenter’s interaction half: what the machine proposes, and the page
a human answers it on (issue #10, `docs/alignment/07 §7.2–7.4`).

“Ask the user” is first-class, and the gap between a 30-minute chore and a
2-minute confirmation is the *proposal*. So this module is three pure pieces
around one JSON contract:

- [`propose()`](_autosummary/paces.ask.html.md#paces.ask.propose) — what the machine pre-computes from a `Segmentation`:
  a proposed step count K with the evidence for it (the cheapest, highest-value
  question comes first, §7.3 step 1), the candidate cuts, the steps, and the
  snap targets a tap lands on (the cuts, plus the grid’s unit ticks when there
  is a grid: on rhythmic content a boundary is a downbeat).
- [`render_ask_page()`](_autosummary/paces.ask.html.md#paces.ask.render_ask_page) — the default UI: one self-contained static HTML page
  (no server, no framework, no dependency) that asks for K, lets a human tap
  along with the media to add cuts, strike cuts that are wrong and mark steps
  that are not in the media, and exports the answers as JSON.
- [`load_answers()`](_autosummary/paces.ask.html.md#paces.ask.load_answers) — reads those answers back as [`Answers`](_autosummary/paces.ask.html.md#paces.ask.Answers): the
  step count (only when the human touched it), a [`paces.corrections`](_autosummary/paces.corrections.html.md#module-paces.corrections)
  log, and — when the proposal had nothing to correct (the refused state) —
  the boundaries the human tapped, so the answers re-enter the next
  [`segment()`](_autosummary/paces.segmenters.html.md#paces.segmenters.segment) run as constraints or as boundaries.

**The seam is the contract, not a callback.** Any other UI — the real
frontend, a CLI prompt, a notebook widget, or an agent with the proposal in
context (§7.4) — reads the proposal JSON and writes the answers JSON; nothing
here has to change for it.

```pycon
>>> from paces.segmenters import segment
>>> proposal = propose(segment(boundaries=[0, 10, 20, 30]))
>>> proposal["k"], proposal["cuts"]
(3, ['10', '20'])
```

### Module Attributes

| [`DFLT_SNAP_S`](_autosummary/paces.ask.html.md#paces.ask.DFLT_SNAP_S)         | How far a tap may land from a snap target and still snap to it (§7.3 step 3).                                                      |
|----------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------------------------------|
| [`DFLT_MAX_GRID_TICKS`](_autosummary/paces.ask.html.md#paces.ask.DFLT_MAX_GRID_TICKS) | Above this many grid ticks the page snaps to cuts only — a dense tick list would make every tap snap somewhere and bloat the page. |

### Functions

| [`load_answers`](_autosummary/paces.ask.html.md#paces.ask.load_answers)(answers)                         | [`Answers`](_autosummary/paces.ask.html.md#paces.ask.Answers) from the page's answers JSON.   |
|------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------|
| [`propose`](_autosummary/paces.ask.html.md#paces.ask.propose)(seg, \*[, media, title, snap_s, ...]) | What the machine pre-computes for a human to confirm — a JSON-ready dict.                |
| [`render_ask_page`](_autosummary/paces.ask.html.md#paces.ask.render_ask_page)(proposal, \*[, author])       | The default `ask` UI: a self-contained static HTML page.                                 |

### Classes

| [`Answers`](_autosummary/paces.ask.html.md#paces.ask.Answers)(k[, corrections, boundaries])   | What a human answered on the ask page, ready for the next run.   |
|------------------------------------------------------------------------------------------|------------------------------------------------------------------|

### *class* paces.ask.Answers(k, corrections=(), boundaries=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

What a human answered on the ask page, ready for the next run.

`k` is the step count they gave (`None` unless they touched it);
`corrections` is a [`paces.corrections`](_autosummary/paces.corrections.html.md#module-paces.corrections) log; `boundaries` holds
the cuts they tapped when the proposal had none to correct (the refused
state), from 0 to the media’s end — `None` otherwise.

### paces.ask.DFLT_MAX_GRID_TICKS *= 2000*

Above this many grid ticks the page snaps to cuts only — a dense tick list
would make every tap snap somewhere and bloat the page.

### paces.ask.DFLT_SNAP_S *= 1.5*

How far a tap may land from a snap target and still snap to it (§7.3 step
3). It is the merge tolerance on purpose: both absorb the same thing, the
imprecision of a human tapping along, so one number serves both.

### paces.ask.load_answers(answers)

[`Answers`](_autosummary/paces.ask.html.md#paces.ask.Answers) from the page’s answers JSON.

Validated here, so a bad file fails now and not halfway through a re-run:
the kind, the contract `version` (required), `k`, every correction,
and the boundaries.

```pycon
>>> load_answers({"kind": "PacesAskAnswers", "version": 1, "k": 4,
...               "corrections": [{"verb": "split", "anchorT": "15"}]})
Answers(k=4, corrections=(Correction(verb='split', anchor_t=15.0, span=None, step_id=None, author='', at='', media_key=None, reason='', migrated_from=None),), boundaries=None)
```

* **Return type:**
  [`Answers`](_autosummary/paces.ask.html.md#paces.ask.Answers)

### paces.ask.propose(seg, `*`, media=None, title='', snap_s=1.5, min_step_s=0.25, max_grid_ticks=2000)

What the machine pre-computes for a human to confirm — a JSON-ready dict.

`k` is the proposed step count (`None` when the segmentation has
nothing to count) and `k_evidence` says where it came from, so the human
confirms a number they can see the reasoning for. Times are decimal
strings, as everywhere on paces’ wire; cuts that are the same millisecond
are one cut. `minStepS` is the narrowest step a split may make
([`DFLT_MIN_STEP_S`](_autosummary/paces.corrections.html.md#paces.corrections.DFLT_MIN_STEP_S)): the page ignores a tap
closer than that to a cut, as replay would.

```pycon
>>> propose(Segmentation(boundaries=(0, 10, 10.0001, 20)))["cuts"]
['10']
```

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### paces.ask.render_ask_page(proposal, `*`, author='')

The default `ask` UI: a self-contained static HTML page.

It posts nothing. The human’s answers autosave in the browser (so a
closed tab loses nothing) and leave as a downloaded `answers.json` or
copied text, which [`load_answers()`](_autosummary/paces.ask.html.md#paces.ask.load_answers) reads. `author` is stamped on
every correction the page emits.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)


# _autosummary/paces.ask_contract.html.md

# paces.ask_contract

The ask contract as types: the proposal a machine writes and the answers a human returns.

[`paces.ask`](_autosummary/paces.ask.html.md#module-paces.ask) produces and reads these two JSON documents (`docs/alignment/07
§7.4`), and every other UI (the real frontend, a CLI prompt, an agent) speaks
the same two. They are declared here as pydantic models, so the shape is
written once, `load_answers` validates against it, and the JSON Schema a
TypeScript side needs comes from [`contract_schemas()`](_autosummary/paces.ask_contract.html.md#paces.ask_contract.contract_schemas) and not from a second
hand-written copy.

Field names are camelCase on the wire, as the page reads them. Times are
decimal strings, as everywhere on paces’ wire.

```pycon
>>> sorted(contract_schemas())
['answers', 'proposal']
```

### Module Attributes

| [`CONTRACT_VERSION`](_autosummary/paces.ask_contract.html.md#paces.ask_contract.CONTRACT_VERSION)   | The proposal/answers contract version.   |
|---------------------------------------------------------------------|------------------------------------------|

### Functions

| [`contract_schemas`](_autosummary/paces.ask_contract.html.md#paces.ask_contract.contract_schemas)()   | The JSON Schema of both documents, for a UI written in another language.   |
|-----------------------------------------------------------------------|----------------------------------------------------------------------------|

### Classes

| [`AnswersDocument`](_autosummary/paces.ask_contract.html.md#paces.ask_contract.AnswersDocument)(\*[, kind, k, corrections, ...])   | What the page exports ([`paces.ask.load_answers()`](_autosummary/paces.ask.html.md#paces.ask.load_answers) reads it).             |
|-----------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------------------------------------------|
| [`Proposal`](_autosummary/paces.ask_contract.html.md#paces.ask_contract.Proposal)(\*[, kind, version, answersKind, ...])    | What the machine pre-computes for a human to confirm ([`paces.ask.propose()`](_autosummary/paces.ask.html.md#paces.ask.propose)). |
| [`ProposedStep`](_autosummary/paces.ask_contract.html.md#paces.ask_contract.ProposedStep)(\*, id[, name])                       | A step as the machine found it: its spans, as `[start, end]` time strings.                                                                     |
| [`Snap`](_autosummary/paces.ask_contract.html.md#paces.ask_contract.Snap)(\*, windowS, targets)                         | Where a tap lands: within `window_s` of a target (a cut, or a grid tick).                                                                      |

### *class* paces.ask_contract.AnswersDocument(`*`, kind='', version, k=None, corrections=[], boundaries=None, proposal=None)

Bases: `_Wire`

What the page exports ([`paces.ask.load_answers()`](_autosummary/paces.ask.html.md#paces.ask.load_answers) reads it).

`corrections` is a [`paces.corrections`](_autosummary/paces.corrections.html.md#module-paces.corrections) log, each entry validated by
[`paces.corrections.normalize_corrections()`](_autosummary/paces.corrections.html.md#paces.corrections.normalize_corrections). `boundaries` holds the
cuts tapped when the proposal had none to correct, from 0 to the media’s
end, as time strings or seconds.

#### model_config *: [ClassVar](https://docs.python.org/3/library/typing.html#typing.ClassVar)[ConfigDict]* *= {'alias_generator': <function to_camel>, 'extra': 'forbid', 'frozen': True, 'populate_by_name': True}*

Configuration for the model, should be a dictionary conforming to [`ConfigDict`][pydantic.config.ConfigDict].

### paces.ask_contract.CONTRACT_VERSION *= 1*

The proposal/answers contract version. Both documents carry it; a reader
refuses any other, so a page and a loader of different ages fail loudly.

### *class* paces.ask_contract.Proposal(`*`, kind='PacesAskProposal', version=1, answersKind='PacesAskAnswers', title='', media=None, method=None, flags=[], k, kEvidence, extent, cuts, cutMeets=[], steps, minStepS, timePlaces=3, snap)

Bases: `_Wire`

What the machine pre-computes for a human to confirm ([`paces.ask.propose()`](_autosummary/paces.ask.html.md#paces.ask.propose)).

`cut_meets` is aligned with `cuts`: `True` where one step ends and
another begins (so striking the cut merges them), `False` at the edge of a
gap between steps, where there is nothing to merge. Empty (an older proposal)
reads as all `True`.

#### model_config *: [ClassVar](https://docs.python.org/3/library/typing.html#typing.ClassVar)[ConfigDict]* *= {'alias_generator': <function to_camel>, 'extra': 'forbid', 'frozen': True, 'populate_by_name': True}*

Configuration for the model, should be a dictionary conforming to [`ConfigDict`][pydantic.config.ConfigDict].

#### time_places *: [int](https://docs.python.org/3/builtins/functions.html#int)*

The decimal places every time here keeps (the page writes its own the same way).

### *class* paces.ask_contract.ProposedStep(`*`, id, name=None, spans)

Bases: `_Wire`

A step as the machine found it: its spans, as `[start, end]` time strings.

#### model_config *: [ClassVar](https://docs.python.org/3/library/typing.html#typing.ClassVar)[ConfigDict]* *= {'alias_generator': <function to_camel>, 'extra': 'forbid', 'frozen': True, 'populate_by_name': True}*

Configuration for the model, should be a dictionary conforming to [`ConfigDict`][pydantic.config.ConfigDict].

### *class* paces.ask_contract.Snap(`*`, windowS, targets)

Bases: `_Wire`

Where a tap lands: within `window_s` of a target (a cut, or a grid tick).

#### model_config *: [ClassVar](https://docs.python.org/3/library/typing.html#typing.ClassVar)[ConfigDict]* *= {'alias_generator': <function to_camel>, 'extra': 'forbid', 'frozen': True, 'populate_by_name': True}*

Configuration for the model, should be a dictionary conforming to [`ConfigDict`][pydantic.config.ConfigDict].

### paces.ask_contract.contract_schemas()

The JSON Schema of both documents, for a UI written in another language.

```pycon
>>> contract_schemas()["proposal"]["properties"]["kind"]["const"]
'PacesAskProposal'
```

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)]


# _autosummary/paces.corrections.html.md

# paces.corrections

Human corrections as a replayable log of constraints (issue #10, ADR-0003 §4).

“Ask the user” is a first-class segmenter, and this module is the half of it
that decides how an answer *survives a re-run*: corrections re-enter as
constraints for the next run, never as a patch on an output that the next run
would overwrite (`docs/alignment/07 §7.5`).

Two rules from that section shape everything here:

- **Five verbs, constraints only.** `pin` (“it is HERE”), `forbid` (“it is
  not there”), `absent` (“not in this media”), `split` (“that is two
  steps”) and `merge` (“those are one step”). `rename` is deliberately not
  a verb: a name is content and belongs in the document layer, which is what
  lets the log be replayed against a completely different segmenter.
- **Keyed by time, not by step id.** `anchor_t` is a point on the media clock;
  a step id invented by one run may mean something else in the next, a time
  does not.

How the log is honoured is a seam on the segmenter, not here: a capability
that lists `"corrections"` in `reads` receives the log as an input and
treats it as solver constraints (the alignment engine, issue #9, will). For
every other segmenter, `segment()` falls back to [`replay()`](_autosummary/paces.corrections.html.md#paces.corrections.replay), which
applies the log to the result in order. A correction is **never silently
dropped**: one that finds nothing to act on, or that would make the result
infeasible, is reported in `Segmentation.flags`.

```pycon
>>> from paces.segmenters import segment
>>> log = [split(15.0), merge(20.0)]
>>> seg = segment(boundaries=[0, 10, 20, 30], corrections=log)
>>> seg.boundaries
(0.0, 10.0, 15.0, 30.0)
>>> [s.spans for s in seg.steps]
[((0.0, 10.0),), ((10.0, 15.0),), ((15.0, 30.0),)]
```

### Module Attributes

| [`DFLT_MERGE_TOLERANCE_S`](_autosummary/paces.corrections.html.md#paces.corrections.DFLT_MERGE_TOLERANCE_S)   | How far a `merge` time may sit from the boundary it means.   |
|---------------------------------------------------------------------------|--------------------------------------------------------------|
| [`DFLT_MIN_STEP_S`](_autosummary/paces.corrections.html.md#paces.corrections.DFLT_MIN_STEP_S)          | The narrowest step a `split` may create.                     |

### Functions

| [`absent`](_autosummary/paces.corrections.html.md#paces.corrections.absent)(anchor_t, \*\*meta)                      | Absent — "the step placed at `anchor_t` is not in this media".                                                                           |
|--------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------------------------------------|
| [`forbid`](_autosummary/paces.corrections.html.md#paces.corrections.forbid)(anchor_t, span, \*\*meta)                | Forbid — "the step at `anchor_t` is not in `span`".                                                                                      |
| [`from_wire`](_autosummary/paces.corrections.html.md#paces.corrections.from_wire)(wire)                                 | Parse one wire dict.                                                                                                                     |
| [`merge`](_autosummary/paces.corrections.html.md#paces.corrections.merge)(at_t, \*\*meta)                           | Merge — "those are one step": remove the cut nearest `at_t` (K -= 1).                                                                    |
| [`migrate_corrections`](_autosummary/paces.corrections.html.md#paces.corrections.migrate_corrections)(corrections, \*, cuts, ...) | Move the corrections made against `from_media_key` onto the rendering `to_media_key`, which is that media with `cuts` removed.           |
| [`normalize_corrections`](_autosummary/paces.corrections.html.md#paces.corrections.normalize_corrections)(corrections)              | Accept [`Correction`](_autosummary/paces.corrections.html.md#paces.corrections.Correction) objects or their wire dicts, in log order.                            |
| [`pin`](_autosummary/paces.corrections.html.md#paces.corrections.pin)(span, \*[, anchor_t])                       | Pin — "the step is HERE": the step covering `anchor_t` (default: the span's midpoint) occupies exactly `span`.                           |
| [`replay`](_autosummary/paces.corrections.html.md#paces.corrections.replay)(seg, corrections, \*[, ...])             | Apply a correction log to a segmentation, in log order.                                                                                  |
| [`split`](_autosummary/paces.corrections.html.md#paces.corrections.split)(at_t, \*\*meta)                           | Split — "that is two steps": cut the step covering `at_t` there (K += 1).                                                                |
| [`stale_corrections`](_autosummary/paces.corrections.html.md#paces.corrections.stale_corrections)(corrections, media_key)       | `(current, flags)`: the log without the corrections made against another rendering of the media, and a `correction-stale` flag for each. |
| [`to_wire`](_autosummary/paces.corrections.html.md#paces.corrections.to_wire)(correction)                             | A JSON-ready dict: camelCase keys, times as decimal strings, defaults omitted.                                                           |

### Classes

| [`Correction`](_autosummary/paces.corrections.html.md#paces.corrections.Correction)(\*, verb, anchor_t[, span, ...])      | One thing a human said about a segmentation, keyed by media time.                                                         |
|---------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------|
| [`CorrectionMigration`](_autosummary/paces.corrections.html.md#paces.corrections.CorrectionMigration)(corrections[, dropped, ...]) | What [`migrate_corrections()`](_autosummary/paces.corrections.html.md#paces.corrections.migrate_corrections) did: the new log, and what it could not move. |

### *class* paces.corrections.Correction(`*`, verb, anchor_t, span=None, step_id=None, author='', at='', media_key=None, reason='', migrated_from=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One thing a human said about a segmentation, keyed by media time.

`step_id` is for display only and is NEVER the join key: replay finds
its target by `anchor_t`. `media_key` records which rendering of the
media the correction was true of, so a later re-cut can migrate the log
([`migrate_corrections()`](_autosummary/paces.corrections.html.md#paces.corrections.migrate_corrections), which sets `migrated_from`), and a replay
told another key skips it as stale ([`stale_corrections()`](_autosummary/paces.corrections.html.md#paces.corrections.stale_corrections)).
Times are kept to the millisecond (`TIME_PLACES`), so the wire form
round-trips exactly.

```pycon
>>> split(0.8550444).anchor_t
0.855
```

#### *property* label *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)*

`'split@95.8'` — how flags name this correction.

### *class* paces.corrections.CorrectionMigration(corrections, dropped=(), moved=0, untagged=0)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

What [`migrate_corrections()`](_autosummary/paces.corrections.html.md#paces.corrections.migrate_corrections) did: the new log, and what it could not move.

#### *property* flags *: [tuple](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), ...]*

One `correction-unmigrated` line per dropped correction, saying why;
and `correction-migration-empty` when nothing was made against the old
rendering, so a no-op is never mistaken for a migration.

### paces.corrections.DFLT_MERGE_TOLERANCE_S *= 1.5*

How far a `merge` time may sit from the boundary it means. A human taps
approximately; the machine finds the cut (`docs/alignment/07 §7.3` step 3
snaps taps within ±1.5 s).

### paces.corrections.DFLT_MIN_STEP_S *= 0.25*

The narrowest step a `split` may create. A split closer than this to an
existing cut is a tap on that cut, not a new step, so it is unmatched.

### paces.corrections.absent(anchor_t, \*\*meta)

Absent — “the step placed at `anchor_t` is not in this media”.

* **Return type:**
  [`Correction`](_autosummary/paces.corrections.html.md#paces.corrections.Correction)

### paces.corrections.forbid(anchor_t, span, \*\*meta)

Forbid — “the step at `anchor_t` is not in `span`”.

* **Return type:**
  [`Correction`](_autosummary/paces.corrections.html.md#paces.corrections.Correction)

### paces.corrections.from_wire(wire)

Parse one wire dict. Unknown or missing keys raise `ValueError` (a typo
must not vanish, and a correction without a verb or a time is not one).

```pycon
>>> from_wire({"verb": "split", "anchorT": "95.8"}) == split(95.8)
True
```

* **Return type:**
  [`Correction`](_autosummary/paces.corrections.html.md#paces.corrections.Correction)

### paces.corrections.merge(at_t, \*\*meta)

Merge — “those are one step”: remove the cut nearest `at_t` (K -= 1).

* **Return type:**
  [`Correction`](_autosummary/paces.corrections.html.md#paces.corrections.Correction)

### paces.corrections.migrate_corrections(corrections, `*`, cuts, from_media_key, to_media_key, remap=None)

Move the corrections made against `from_media_key` onto the rendering
`to_media_key`, which is that media with `cuts` removed.

`cuts` are `(start, end)` pairs or `{"start", "end"}` mappings on the
old timeline (`mixing`’s cut list). Each moved correction’s times go
through `remap` (default: `mixing.transcript.formats.remap_time_after_cuts`,
the fleet’s one rule), its `media_key` becomes `to_media_key` and
`migrated_from` records the old one. A correction whose anchor was cut
out, or whose span the cuts remove or collapse, has nothing left to say
about the new rendering: it is returned in `dropped` with the reason,
never silently lost. Corrections made against any other rendering, or with
no `media_key`, are kept unchanged, in log order.

```pycon
>>> remap = lambda t, cuts: t - sum(c["end"] - c["start"] for c in cuts if c["end"] <= t)
>>> moved = migrate_corrections([split(30, media_key="v1"), merge(5, media_key="v1")],
...                             cuts=[(10, 20)], from_media_key="v1", to_media_key="v2",
...                             remap=remap)
>>> [(c.label, c.media_key, c.migrated_from) for c in moved.corrections]
[('split@20', 'v2', 'v1'), ('merge@5', 'v2', 'v1')]
```

* **Return type:**
  [`CorrectionMigration`](_autosummary/paces.corrections.html.md#paces.corrections.CorrectionMigration)

### paces.corrections.normalize_corrections(corrections)

Accept [`Correction`](_autosummary/paces.corrections.html.md#paces.corrections.Correction) objects or their wire dicts, in log order.

A log is a *sequence*: one correction passed bare (a mapping) is refused
rather than iterated over its keys.

```pycon
>>> normalize_corrections({"verb": "split", "anchorT": "1"})
Traceback (most recent call last):
...
ValueError: corrections must be a list of corrections, got a single mapping; wrap it in a list
```

* **Return type:**
  [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`Correction`](_autosummary/paces.corrections.html.md#paces.corrections.Correction), [`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis)]

### paces.corrections.pin(span, `*`, anchor_t=None, \*\*meta)

Pin — “the step is HERE”: the step covering `anchor_t` (default: the span’s
midpoint) occupies exactly `span`.

* **Return type:**
  [`Correction`](_autosummary/paces.corrections.html.md#paces.corrections.Correction)

### paces.corrections.replay(seg, corrections, `*`, merge_tolerance_s=1.5, min_step_s=0.25, media_key=None)

Apply a correction log to a segmentation, in log order.

`media_key` names the rendering `seg` was made from: a correction made
against another one is skipped and flagged `correction-stale`
([`stale_corrections()`](_autosummary/paces.corrections.html.md#paces.corrections.stale_corrections)). `None` (default) applies every correction.

Each correction acts on the result of the ones before it, as the human
made them. Applied ones are flagged `corrected: <verb>@<t>`; one that
finds nothing to act on is flagged `correction-unmatched`, one that
would leave an empty, inverted or overlapping span
`correction-infeasible` (and changes nothing). A `forbid` is judged
against the *final* placement: `satisfied: forbid@<t>`, or
`correction-unenforced` — moving a step elsewhere needs a solver, which
replay is not. A pin that clips a child step out of existence says so
(`correction-clipped`). Checking the result is not replay’s job:
[`paces.segmenters.segment()`](_autosummary/paces.segmenters.html.md#paces.segmenters.segment) runs
[`inconsistencies()`](_autosummary/paces.segmentation.html.md#paces.segmentation.inconsistencies) on every segmentation. A log
in which no correction edits the cut set leaves `boundaries` exactly as
given (duplicates included); once one does, they are rebuilt from it.

```pycon
>>> seg = Segmentation(steps=(SegStep(id="a", spans=((0.0, 10.0),)),),
...                    boundaries=(0.0, 10.0))
>>> replay(seg, [split(5), split(5.1)]).flags
('corrected: split@5', 'correction-unmatched: split@5.1 (within 0.25 s of a cut)')
```

* **Return type:**
  [`Segmentation`](_autosummary/paces.segmentation.html.md#paces.segmentation.Segmentation)

### paces.corrections.split(at_t, \*\*meta)

Split — “that is two steps”: cut the step covering `at_t` there (K += 1).

* **Return type:**
  [`Correction`](_autosummary/paces.corrections.html.md#paces.corrections.Correction)

### paces.corrections.stale_corrections(corrections, media_key)

`(current, flags)`: the log without the corrections made against
another rendering of the media, and a `correction-stale` flag for each.

A correction recorded against another `media_key` is about different
times (a re-cut moved everything after its cut), so replaying it would act
on the wrong moment. It is skipped and said, never dropped silently; once
[`migrate_corrections()`](_autosummary/paces.corrections.html.md#paces.corrections.migrate_corrections) moves it to this rendering it applies again. A
correction with no `media_key` (a hand-written log), or a call with
`media_key=None` (the rendering is not known), is current.

```pycon
>>> log = [split(5, media_key="cut-a"), split(9, media_key="cut-b"), merge(20)]
>>> current, flags = stale_corrections(log, "cut-b")
>>> [c.label for c in current]
['split@9', 'merge@20']
>>> flags
("correction-stale: split@5 (made against media 'cut-a', not 'cut-b'; migrate it with migrate_corrections)",)
```

* **Return type:**
  [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`Correction`](_autosummary/paces.corrections.html.md#paces.corrections.Correction), [`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis)], [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis)]]

### paces.corrections.to_wire(correction)

A JSON-ready dict: camelCase keys, times as decimal strings, defaults omitted.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)


# _autosummary/paces.cues.html.md

# paces.cues

Lexical cue segmenters: subtitles and transcripts → proposed named spans.

Instructional narration announces its own structure — “now”, “next”, “step
two”, “and finally”. Over *timed text* those words are a near-free boundary
detector with a name attached (`docs/alignment/07 §2.13(a)`, `§6.3`): no
ASR bill when the text already exists (uploader subtitles, auto-captions, a
transcript from an earlier run).

Two capabilities share one detector, because the *source* differs in how far
it can be trusted, not in what is done with it:

- `subtitle-cues` — `metadata={"subtitles": ...}`: human-written or
  auto-caption cues.
- `transcript-cues` — `transcript=...`: any transcript (ASR output).

Both are *proposers*, not authorities: the result is graded
`proposed-uncertain` (`DFLT_CUES_CONFIDENCE`) and flagged so. When no cue
word is found the result is the refused state, never an invented step list.
The LLM rung over a transcript is `mixing.chapters.detect_chapters`; it is
a different capability and is not wrapped here.

Accepted timed text: whatever [`paces.timed_text.normalize_timed_text()`](_autosummary/paces.timed_text.html.md#paces.timed_text.normalize_timed_text)
takes — SRT/WebVTT text or file, cue mappings, `(start, end, text)` triples,
a Whisper `{"segments": ...}` result. Parsing subtitle *text* needs the
optional `mixing` package; cue rows do not.

Word-level transcripts (one cue per word) mostly yield *unnamed* steps: the
marker is found but the name that follows it lives in later cues. Pass
phrase- or sentence-level cues when you want names.

Registration: these capabilities register when this module is imported, and
`paces/__init__.py` imports it — so any `paces.*` import (including
`from paces.segmenters import segment`) sees them. `paces.segmenters`
does not import this module itself, which would be circular.

### Module Attributes

| [`DFLT_CUE_PATTERNS`](_autosummary/paces.cues.html.md#paces.cues.DFLT_CUE_PATTERNS)   | Discourse markers that open a step, matched at the start of a cue (case- insensitive).   |
|----------------------------------------------------------------------|------------------------------------------------------------------------------------------|

### Functions

| [`detect_cues`](_autosummary/paces.cues.html.md#paces.cues.detect_cues)(cues, \*[, patterns, min_gap_s, ...])   | Cue rows that open a step: `{start, name, cue}` (the matched marker).   |
|------------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------|
| [`normalize_timed_text`](_autosummary/paces.cues.html.md#paces.cues.normalize_timed_text)(source)                        | Uniform, sorted `{start, end, text}` rows from any accepted timed text. |

### paces.cues.DFLT_CUE_PATTERNS *: [tuple](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), ...]* *= ('(?:(?:and|so|ok(?:ay)?|alright)[,\\\\s]+)?(now|next|first\\\\s+of\\\\s+all|first(?:ly)?|second(?:ly)?|third(?:ly)?|finally|lastly)\\\\b[,\\\\s]\*', '((?:step|number|part)\\\\s+(?:\\\\d+|one|two|three|four|five|six|seven|eight|nine|ten))\\\\b[\\\\s:.,)-]\*', '(to\\\\s+start|to\\\\s+begin|moving\\\\s+on|after\\\\s+that)\\\\b[,\\\\s]\*')*

Discourse markers that open a step, matched at the start of a cue (case-
insensitive). Each may carry a leading “and”/”so”/”okay”. Capture group 1
is the marker, stripped from the step’s name. Deliberately narrow: bare
“then”, “and then”, “let’s” and leading numerals (“2.”) were dropped as
too false-positive-prone in running speech.

### paces.cues.detect_cues(cues, `*`, patterns=('(?:(?:and|so|ok(?:ay)?|alright)[,\\\\s]+)?(now|next|first\\\\s+of\\\\s+all|first(?:ly)?|second(?:ly)?|third(?:ly)?|finally|lastly)\\\\b[,\\\\s]\*', '((?:step|number|part)\\\\s+(?:\\\\d+|one|two|three|four|five|six|seven|eight|nine|ten))\\\\b[\\\\s:.,)-]\*', '(to\\\\s+start|to\\\\s+begin|moving\\\\s+on|after\\\\s+that)\\\\b[,\\\\s]\*'), min_gap_s=8.0, max_name_chars=60)

Cue rows that open a step: `{start, name, cue}` (the matched marker).

A cue opens a step when its text — after any speaker or sound-tag prefix
(”- “, “>> “, “[music] “) — starts with one of *patterns*; one that lands
within *min_gap_s* of the previous accepted step is folded into it (and
lends it its name if that step had none). The name is the cue’s text
without its lead-in marker, trimmed to *max_name_chars* at a word boundary
(a marker alone leaves the name empty — found, not named).

```pycon
>>> rows = [{"start": 0, "end": 4, "text": "Hi everyone"},
...         {"start": 10, "end": 14, "text": ">> Now we do the turn."}]
>>> detect_cues(rows)
[{'start': 10.0, 'name': 'we do the turn', 'cue': 'Now'}]
```

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)]

### paces.cues.normalize_timed_text(source)

Uniform, sorted `{start, end, text}` rows from any accepted timed text.

```pycon
>>> normalize_timed_text([(1, 3, "<i>Now</i> we turn")])
[{'start': 1.0, 'end': 3.0, 'text': 'Now we turn'}]
>>> normalize_timed_text({"segments": [{"start": 0, "end": 2, "text": " Hi"}]})
[{'start': 0.0, 'end': 2.0, 'text': 'Hi'}]
>>> normalize_timed_text(None)
[]
```

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)]


# _autosummary/paces.derivation.html.md

# paces.derivation

Media derivation: fill 

```
``
```

ArtifactRef\`\`s with real clips, gifs and posters.

For every excerpt-bearing [`SourceSpan`](_autosummary/paces.model.html.md#paces.model.SourceSpan), cut a loopable
mp4, a palette-quality gif and a poster frame from the local media, write
them through a store keyed by document-relative uri, and upsert the
resulting [`ArtifactRef`](_autosummary/paces.model.html.md#paces.model.ArtifactRef)s onto the owning step. The
design — where media lands, why CI needs no system ffmpeg, and the
`subject_locator=` seam — is ADR-0005 (`docs/adr/0005-media-derivation.md`);
this docstring only summarises the contracts.

**The locator seam (Shape B — locator observes, core decides).** A
`subject_locator` is a callable receiving a [`LocateQuery`](_autosummary/paces.derivation.html.md#paces.derivation.LocateQuery) and
returning a [`SubjectObservation`](_autosummary/paces.derivation.html.md#paces.derivation.SubjectObservation) — timed raw region evidence — or
`None`, which means “no crop” and is both the default locator’s honest
answer ([`full_frame()`](_autosummary/paces.derivation.html.md#paces.derivation.full_frame)) and the zero-detections fallback. The *core*
owns the one policy pipeline ([`resolve_crop_box()`](_autosummary/paces.derivation.html.md#paces.derivation.resolve_crop_box)): union regions per
sample → robust percentile envelope → pad → force aspect → clamp → **one
static box per excerpt window** (measured on 2.5–6 s loops; per-frame crops
are unstable). A `None` observation gets no policy: no crop means
genuinely uncropped, not letterboxed.

**Crop recipes** persist in a sidecar (`<document-stem>.recipes.json`,
next to the document, committed and diffable) keyed by the span address
`{step_id}/{source}/{role}/{start}`. A recipe whose inputs still match is
reused (the locator is skipped); a **locked** recipe’s box is used verbatim
— never re-padded, re-aspected or clamped — and survives drift with a loud
flag. Hand-override = edit `box`, set `locked: true`.

**Honesty flags over silence.** Every skipped span, unverifiable identity,
kept lock, refreshed or orphaned recipe, and stale artifact is a named flag
in the result — never a silent drop.

All media I/O goes through `mixing` (behind the `[media]` extra) — never
moviepy/ffmpeg directly.

### Module Attributes

| [`ENVELOPE_LO`](_autosummary/paces.derivation.html.md#paces.derivation.ENVELOPE_LO)    | Crop-policy defaults — the POC's shipped production values (`docs/poc-reference/tools/build_media.py`): 4th/96th percentile robust envelope, 16% padding, 4:5 portrait-ish aspect (width/height).   |
|-----------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`DFLT_ROLES`](_autosummary/paces.derivation.html.md#paces.derivation.DFLT_ROLES)     | The artifact roles derive produces, in production order.                                                                                                                                            |
| [`MEDIA_PREFIX`](_autosummary/paces.derivation.html.md#paces.derivation.MEDIA_PREFIX)   | Uri prefix (and store-key prefix) for derived media — POSIX '/', always.                                                                                                                            |
| [`Box`](_autosummary/paces.derivation.html.md#paces.derivation.Box)            | (x, y, w, h) from the frame's top-left.                                                                                                                                                             |
| [`SubjectLocator`](_autosummary/paces.derivation.html.md#paces.derivation.SubjectLocator) | returns an observation, or `None` meaning "no crop".                                                                                                                                                |

### Functions

| [`check_media_requirements`](_autosummary/paces.derivation.html.md#paces.derivation.check_media_requirements)()                    | Two-channel media preflight (ADR-0005 §2), reported distinctly:                                                                                                          |
|------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`derive_document`](_autosummary/paces.derivation.html.md#paces.derivation.derive_document)(document, \*, media[, ...])   | Derive media for every excerpt-bearing span and return the updated document (the caller persists it; media and recipes are written here).                                |
| [`full_frame`](_autosummary/paces.derivation.html.md#paces.derivation.full_frame)(query)                             | The default locator: no crop, ever — a real implementation of the contract whose honest answer is `None` (docs/09: the seam must be "genuinely pluggable and nullable"). |
| [`load_recipes`](_autosummary/paces.derivation.html.md#paces.derivation.load_recipes)(path)                            | Read the sidecar (missing file → an empty one).                                                                                                                          |
| [`resolve_crop_box`](_autosummary/paces.derivation.html.md#paces.derivation.resolve_crop_box)(observation, \*, frame_size) | The locator-agnostic crop policy: observation → ONE static box.                                                                                                          |
| [`save_recipes`](_autosummary/paces.derivation.html.md#paces.derivation.save_recipes)(recipes, path)                   | Write the sidecar in the document's canonical wire style.                                                                                                                |

### Classes

| [`CropRecipe`](_autosummary/paces.derivation.html.md#paces.derivation.CropRecipe)(\*[, box, sourceAssetId, params, ...])   | One span's derivation parameters: the resolved `box` (the *final* post-policy crop; `None` = full frame, a recorded decision) plus the input fingerprint that makes drift detectable.   |
|------------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`DeriveResult`](_autosummary/paces.derivation.html.md#paces.derivation.DeriveResult)(document[, flags, derived])            | What a derive run did: the updated document, the honesty flags, and one row per derived (or byte-stably reused) span.                                                                   |
| [`DirStore`](_autosummary/paces.derivation.html.md#paces.derivation.DirStore)(rootdir)                                   | Minimal `MutableMapping[str, bytes]` over files under a root directory, keyed by relative POSIX paths (`media/b4.mp4`).                                                                 |
| [`LocateQuery`](_autosummary/paces.derivation.html.md#paces.derivation.LocateQuery)(media_path, start_s, end_s, ...)        | What a `subject_locator` is asked: one excerpt window of one media file, with read-only hints.                                                                                          |
| [`RecipesFile`](_autosummary/paces.derivation.html.md#paces.derivation.RecipesFile)(\*[, kind, schemaVersion, entries])     | The sidecar document: span address → [`CropRecipe`](_autosummary/paces.derivation.html.md#paces.derivation.CropRecipe).                                                                                       |
| [`SubjectObservation`](_autosummary/paces.derivation.html.md#paces.derivation.SubjectObservation)(samples)                         | Timed raw region evidence: `samples[i] = (t_s, (box, box, ...))` — one region tuple per probed instant.                                                                                 |

### paces.derivation.Box

(x, y, w, h) from the frame’s top-left.

* **Type:**
  A pixel box

alias of [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`int`](https://docs.python.org/3/builtins/functions.html#int), [`int`](https://docs.python.org/3/builtins/functions.html#int), [`int`](https://docs.python.org/3/builtins/functions.html#int), [`int`](https://docs.python.org/3/builtins/functions.html#int)]

### *class* paces.derivation.CropRecipe(\*, box=None, window, frameWidth, frameHeight, sourceAssetId=None, locator, params=<factory>, locked=False, mediaDigest=None)

Bases: `_WireBase`

One span’s derivation parameters: the resolved `box` (the *final*
post-policy crop; `None` = full frame, a recorded decision) plus the
input fingerprint that makes drift detectable. `params` and `locator`
are read on reconcile — a locator upgrade or an aspect/pad change
re-locates an unlocked entry; a stored box is never re-run through the
policy. `media_digest` stamps what the stored media was actually cut
with (box + window + source hash), so a hand-edited box or a re-timed
window forces a re-encode instead of silently serving stale bytes —
the POC’s crops.json failure, kept dead. `params` values are decimal
strings (the sidecar is committed — no floats on the wire).

#### model_config *: [ClassVar](https://docs.python.org/3/library/typing.html#typing.ClassVar)[ConfigDict]* *= {'alias_generator': <function to_camel>, 'extra': 'forbid', 'populate_by_name': True}*

Configuration for the model, should be a dictionary conforming to [`ConfigDict`][pydantic.config.ConfigDict].

### paces.derivation.DFLT_ROLES *= ('clip', 'gif', 'poster')*

The artifact roles derive produces, in production order.

### *class* paces.derivation.DeriveResult(document, flags=list(), derived=list())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

What a derive run did: the updated document, the honesty flags, and
one row per derived (or byte-stably reused) span.

### *class* paces.derivation.DirStore(rootdir)

Bases: [`MutableMapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.MutableMapping)

Minimal `MutableMapping[str, bytes]` over files under a root
directory, keyed by relative POSIX paths (`media/b4.mp4`).

The default backend of the ADR-0005 store seam — stdlib-only so the
pydantic-only core stays intact (ADR-0004). Inject a `dol`/`s3dol`
store for other backends; the key contract (document-relative POSIX uri)
is backend-independent.

### paces.derivation.ENVELOPE_LO *= 4*

Crop-policy defaults — the POC’s shipped production values
(`docs/poc-reference/tools/build_media.py`): 4th/96th percentile robust
envelope, 16% padding, 4:5 portrait-ish aspect (width/height).

### *class* paces.derivation.LocateQuery(media_path, start_s, end_s, frame_width, frame_height, step_id, tags=())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

What a `subject_locator` is asked: one excerpt window of one media
file, with read-only hints. Times are float seconds — a computed view,
like [`paces.model.resolve()`](_autosummary/paces.model.html.md#paces.model.resolve)’s output, never the stored document.

### paces.derivation.MEDIA_PREFIX *= 'media'*

Uri prefix (and store-key prefix) for derived media — POSIX ‘/’, always.

### *class* paces.derivation.RecipesFile(\*, kind='paces.crop-recipes', schemaVersion='0.1.0', entries=<factory>)

Bases: `_WireBase`

The sidecar document: span address → [`CropRecipe`](_autosummary/paces.derivation.html.md#paces.derivation.CropRecipe).

#### model_config *: [ClassVar](https://docs.python.org/3/library/typing.html#typing.ClassVar)[ConfigDict]* *= {'alias_generator': <function to_camel>, 'extra': 'forbid', 'populate_by_name': True}*

Configuration for the model, should be a dictionary conforming to [`ConfigDict`][pydantic.config.ConfigDict].

### paces.derivation.SubjectLocator

returns an observation, or `None` meaning “no crop”.

* **Type:**
  The seam

alias of `Callable`[[[`LocateQuery`](_autosummary/paces.derivation.html.md#paces.derivation.LocateQuery)], `SubjectObservation | None`]

### *class* paces.derivation.SubjectObservation(samples)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Timed raw region evidence: `samples[i] = (t_s, (box, box, ...))` —
one region tuple per probed instant. Deliberately not person-shaped: one
box for a dancer, two for judo, hands + workpiece for cooking. Samples
are transient locator output; only the resolved box is ever persisted.

### paces.derivation.check_media_requirements()

Two-channel media preflight (ADR-0005 §2), reported distinctly:

- `bundled_ffmpeg` — the pip-bundled imageio-ffmpeg binary, which is
  all `derive` needs (mp4/gif via mixing; posters via cv2).
- `system_ffmpeg` — a PATH ffmpeg, which `derive` does NOT need but
  `measure_grid` on non-wav input does (pydub knows nothing of the
  bundled binary). A bundled-only check would report healthy on a
  machine where `measure_grid("video.mp4")` fails.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### paces.derivation.derive_document(document, `*`, media, doc_path=None, media_store=None, recipes_path=None, subject_locator=None, aspect=0.8, pad=0.16, roles=('clip', 'gif', 'poster'))

Derive media for every excerpt-bearing span and return the updated
document (the caller persists it; media and recipes are written here).

* **Parameters:**
  * **document** ([`StepDocument`](_autosummary/paces.model.html.md#paces.model.StepDocument)) – the committed document (worked on a deep copy).
  * **media** – local media — one path when exactly one source carries
    excerpts, else `{source_id: path}`.
  * **doc_path** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path) | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – the document’s file path — the anchor for the default
    media store (`<dir>/media/`) and recipes sidecar
    (`<dir>/<stem>.recipes.json`). Without it, `media_store`
    AND `recipes_path` must be given explicitly: a document that
    arrived as data has no directory, and deriving into cwd
    silently would make every written uri a lie (ADR-0005 §1).
  * **media_store** ([`MutableMapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.MutableMapping) | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – `MutableMapping[str, bytes]` keyed by
    document-relative POSIX uri. Default: [`DirStore`](_autosummary/paces.derivation.html.md#paces.derivation.DirStore) beside
    the document.
  * **recipes_path** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path) | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – the crop-recipes sidecar path.
  * **subject_locator** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`LocateQuery`](_autosummary/paces.derivation.html.md#paces.derivation.LocateQuery)], [`SubjectObservation`](_autosummary/paces.derivation.html.md#paces.derivation.SubjectObservation) | [`None`](https://docs.python.org/3/builtins/constants.html#None)]]) – the ADR-0005 §3 seam; default [`full_frame()`](_autosummary/paces.derivation.html.md#paces.derivation.full_frame)
    (no crop).
  * **aspect** ([`float`](https://docs.python.org/3/builtins/functions.html#float)) – crop aspect (w/h) the policy forces — only when a locator
    yields regions; never applied to a locked or full-frame box.
  * **pad** ([`float`](https://docs.python.org/3/builtins/functions.html#float)) – padding fraction around the envelope.
  * **roles** ([`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis)]) – which artifact roles to produce, of `("clip", "gif",
    "poster")`.
* **Return type:**
  [`DeriveResult`](_autosummary/paces.derivation.html.md#paces.derivation.DeriveResult)

### paces.derivation.full_frame(query)

The default locator: no crop, ever — a real implementation of the
contract whose honest answer is `None` (docs/09: the seam must be
“genuinely pluggable and nullable”). Pointable replacement: rtmlib pose
boxes (Apache-2.0; never YOLO/ultralytics — AGPL, see ADR-0005 §3).

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

### paces.derivation.load_recipes(path)

Read the sidecar (missing file → an empty one).

* **Return type:**
  [`RecipesFile`](_autosummary/paces.derivation.html.md#paces.derivation.RecipesFile)

### paces.derivation.resolve_crop_box(observation, `*`, frame_size, aspect=0.8, pad=0.16, lo=4, hi=96)

The locator-agnostic crop policy: observation → ONE static box.

Union regions per sample → robust percentile envelope (`lo`/`hi`) →
pad → force `aspect` (w/h, expanding the deficient dimension) → clamp
into the frame (shrinking aspect-true when the padded box exceeds it).
`None` in (no observation, or no sample carried a region) → `None`
out: full frame, no policy — no crop is genuinely uncropped.

```pycon
>>> obs = SubjectObservation(samples=((0.0, ((40, 40, 20, 40),)),))
>>> resolve_crop_box(obs, frame_size=(200, 200), pad=0.0, aspect=0.5)
(40, 40, 20, 40)
```

* **Return type:**
  [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`int`](https://docs.python.org/3/builtins/functions.html#int), [`int`](https://docs.python.org/3/builtins/functions.html#int), [`int`](https://docs.python.org/3/builtins/functions.html#int), [`int`](https://docs.python.org/3/builtins/functions.html#int)] | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### paces.derivation.save_recipes(recipes, path)

Write the sidecar in the document’s canonical wire style.

Deliberately NOT `exclude_none`: `box: null` (full frame) and
`sourceAssetId: null` (identity unverified) are recorded decisions a
hand-editor must be able to see and override (ADR-0005 §3).

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)


# _autosummary/paces.edits.html.md

# paces.edits

Document-layer edit protection: typed patches write Locks; regeneration
merges without eating edits.

The POC’s single most expensive failure was regeneration destroying hand
edits (`docs/07-annotation-model.md §1.3`). The remedy has two halves, both
here and both store-independent (`docs/07 §6.4` steps 4–6):

- [`apply_edits()`](_autosummary/paces.edits.html.md#paces.edits.apply_edits) — edits are **typed patches**
  (`{"op": "set", "path": "/steps/b4/name", "value": ...}`), validated
  before application, and every edit writes a [`Lock`](_autosummary/paces.model.html.md#paces.model.Lock) with
  the pre-edit value, so every edit is reversible and every protected path is
  explicit.
- [`merge_regenerated()`](_autosummary/paces.edits.html.md#paces.edits.merge_regenerated) — a fresh analysis projection merged against the
  committed document: locked paths keep the committed value, everything else
  takes the fresh value, and committed-only steps that carry protection
  survive.

Path rules (each earned by an adversarial review, PR #11):

- List items are addressed **by id first** (`/steps/b4/name`); an ASCII
  digit segment is an index only when no item carries that id. Ids are
  stabler across regenerations — always prefer them.
- Field segments accept the wire’s camelCase or Python’s snake_case; recorded
  `Lock.path`s are canonicalised to snake_case and to id-form where an
  unambiguous id exists.
- On merge, a lock is re-applied by **matching list items structurally**
  (id; a span’s exact `(source, role, start)`, falling back to
  `(source, role)` only for singleton groups; an artifact’s `uri`) —
  never by bare position, not even within a group, because regeneration
  reorders lists and a positional write would land on the wrong item. When
  no confident match exists, nothing is written and the lock survives as
  the record. Scalar list items (tags) have no identity besides their
  value, so an edited scalar cannot be re-found after regeneration — the
  edit does not survive; only its lock record does.
- `attrs` bags merge committed-over-fresh per key: they are user/renderer
  data that analysis does not produce, so regeneration never wins there.
- Renaming a list item’s `id` onto an id already used by another item in
  the same list is refused at edit time (previously accepted, and only
  flagged later by [`validate_document()`](_autosummary/paces.model.html.md#paces.model.validate_document)) — issue #12.
- A step rename (its own `/id` lock) is remembered by [`merge_regenerated()`](_autosummary/paces.edits.html.md#paces.edits.merge_regenerated):
  a fresh projection that still emits the pre-rename id (because analysis
  does not know about the rename) is matched to the renamed committed step
  instead of being treated as a new, unrelated step — otherwise the old id
  resurfaces alongside the renamed one. This does not follow renames inside
  a merge across multiple regenerations; only the most recent `/id` lock is
  consulted (issue #12).

Not yet recorded anywhere: the fresh values a merge *rejects*. The evidence
they would be recorded against now exists — `paces.evidence` fills
`Origin.annotation_id` / `Origin.value_digest` on every projected step
(issue #4) — but wiring the *rejected* value into the merge is document-side
work and belongs with the rest of issue #12.

### Module Attributes

| [`SUPPORTED_OPS`](_autosummary/paces.edits.html.md#paces.edits.SUPPORTED_OPS)   | The ops v1 supports.   |
|------------------------------------------------------------------|------------------------|

### Functions

| [`apply_edits`](_autosummary/paces.edits.html.md#paces.edits.apply_edits)(doc, edits, \*, by[, at, reason])   | Apply typed patches to a document, recording a Lock per edit.     |
|--------------------------------------------------------------------------------------------------|-------------------------------------------------------------------|
| [`merge_regenerated`](_autosummary/paces.edits.html.md#paces.edits.merge_regenerated)(committed, fresh)             | Merge a fresh analysis projection against the committed document. |

### paces.edits.SUPPORTED_OPS *= ('set',)*

The ops v1 supports. `append`/`delete` arrive at the third real need
(they require tombstone semantics in the merge — see issue #5).

### paces.edits.apply_edits(doc, edits, `*`, by, at=None, reason=None)

Apply typed patches to a document, recording a Lock per edit.

Each edit is `{"op": "set", "path": ..., "value": ...}` (a single edit
may be passed bare). All edits are validated together — an invalid edit
means NO edit is applied. Editing an already-locked path replaces the
lock (`was` becomes the value this edit overwrote, keeping the last
edit reversible).

```pycon
>>> from paces.model import Measure, Step, StepDocument
>>> doc = StepDocument(id='g', title='G', steps=[
...     Step(id='a', name='old', duration=Measure(value='2', unit='eight'))])
>>> edited = apply_edits(doc, [{'op': 'set', 'path': '/steps/a/name',
...                             'value': 'new'}], by='user:thor')
>>> edited.steps[0].name, edited.steps[0].locks[0].was
('new', 'old')
```

* **Return type:**
  [`StepDocument`](_autosummary/paces.model.html.md#paces.model.StepDocument)

### paces.edits.merge_regenerated(committed, fresh)

Merge a fresh analysis projection against the committed document.

The rules, in order of authority:

1. **Locked paths keep the committed value** — on the document and on
   every step matched by id, recursively — re-applied by structural
   match, never by bare position (a reorder must not land a locked value
   on the wrong item).
2. Everything else takes the fresh value (regeneration is allowed to
   improve what nobody protected) — except `attrs`, where committed
   wins per key.
3. Committed-only steps survive when protected (locks in their subtree or
   a `user:` origin); unprotected ones are superseded analysis output.
4. Cues, questions, sources and resources are unioned by id (fresh wins on shared
   ids) — analysis rarely regenerates them, and dropping committed content
   silently is the failure this module exists to prevent. `notes` follow
   `_merge_notes()`.
5. Repeated steps are matched by name and time, not by their generated
   `-N` suffix (`_repeat_ids()`): a repeat inserted earlier
   does not move a lock onto the wrong occurrence (paces#50).

Notes (a string, or a `Note`) have no id, so a lock on `/notes/0` keeps that
note at its place; lock the whole `/notes` list to protect them all.

The merged document declares at least the schema version its content needs
([`paces.model.schema_version_needed()`](_autosummary/paces.model.html.md#paces.model.schema_version_needed)).

Edits made through [`apply_edits()`](_autosummary/paces.edits.html.md#paces.edits.apply_edits) are always locked, so “hand edit”
and “protected” coincide by construction; edits made by hand-editing the
JSON without locks are, deliberately, not protected.

* **Return type:**
  [`StepDocument`](_autosummary/paces.model.html.md#paces.model.StepDocument)


# _autosummary/paces.excerpts.html.md

# paces.excerpts

Excerpt suggestion: mark the loopable sub-window each step’s clip is cut
from.

A [`SourceSpan`](_autosummary/paces.model.html.md#paces.model.SourceSpan) with an `excerpt` is what media
derivation (ADR-0005) cuts; nothing upstream sets one. This module holds the
v1 heuristic (issue #3’s cost note): **a step’s excerpt is its own grid
window** — the span itself — or, with `units=`, its first N metric units.
Editorial window-picking (the POC spent ~11 min of LLM agents over contact
sheets choosing windows by eye) is a later capability that replaces this
default behind the same seam; corrections meanwhile are ordinary document
edits, which a suggestion must never eat:

- an existing excerpt is only replaced under `overwrite=True`, and even
  then only by a real new suggestion — **never by nothing** (a heuristic
  that cannot compute a window keeps what the human picked, with a flag);
- a step carrying any span-level lock that could denote an excerpt gets
  **no suggestions at all**: lock paths are recorded in index form and a
  regeneration merge reorders spans (`edits.py`’s own premise), so “which
  span does `/spans/0/excerpt` mean now?” cannot be answered here —
  abstaining loses a default; guessing can silently undo a locked edit.

Honesty flags over silence: every span this module skips or cannot fill is
flagged by name.

### Module Attributes

| [`DFLT_EXCERPT_ROLE`](_autosummary/paces.excerpts.html.md#paces.excerpts.DFLT_EXCERPT_ROLE)   | The span role a clip is cut from by default — the at-tempo run-through.   |
|----------------------------------------------------------------------|---------------------------------------------------------------------------|

### Functions

| [`suggest_excerpts`](_autosummary/paces.excerpts.html.md#paces.excerpts.suggest_excerpts)(document, \*[, units, role, ...])   | Fill each step's first *role* span with a suggested `excerpt`.   |
|-------------------------------------------------------------------------------------------------------|------------------------------------------------------------------|

### Classes

| [`ExcerptResult`](_autosummary/paces.excerpts.html.md#paces.excerpts.ExcerptResult)(document[, flags, suggested])   | The updated document plus the honesty flags.   |
|------------------------------------------------------------------------------------------------|------------------------------------------------|

### paces.excerpts.DFLT_EXCERPT_ROLE *= 'performance'*

The span role a clip is cut from by default — the at-tempo run-through.

### *class* paces.excerpts.ExcerptResult(document, flags=list(), suggested=list())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

The updated document plus the honesty flags.

### paces.excerpts.suggest_excerpts(document, `*`, units=None, role='performance', overwrite=False)

Fill each step’s first *role* span with a suggested `excerpt`.

* **Parameters:**
  * **document** ([`StepDocument`](_autosummary/paces.model.html.md#paces.model.StepDocument)) – the committed document (worked on a deep copy).
  * **units** ([`float`](https://docs.python.org/3/builtins/functions.html#float) | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – `None` (default) → the excerpt is the span’s whole window
    (`start`..\`\`end\`\` — for grid-placed segmentation that IS the
    block’s grid window, which is issue #3’s acceptance). A number →
    the first that-many metric units from the span’s start, computed
    through the document’s grid and clipped to the span’s end.
  * **role** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – which span carries the clip (default `"performance"` — the
    run-through). A step whose spans lack the role is flagged; a
    step with SEVERAL role spans gets a suggestion on the first and
    a `multiple-<role>-spans:` flag for the rest (the POC’s b8
    shape — the other moments still derive once excerpts are set by
    hand or a future picker).
  * **overwrite** ([`bool`](https://docs.python.org/3/builtins/functions.html#bool)) – replace existing excerpts with new suggestions. Off by
    default; replacement never degrades to deletion, and a span-
    locked step abstains entirely (see the module docstring).
* **Return type:**
  [`ExcerptResult`](_autosummary/paces.excerpts.html.md#paces.excerpts.ExcerptResult)


# _autosummary/paces.known_k.html.md

# paces.known_k

Known-K change points: the step count a human gave turns peak-picking into exact change-point detection (paces#39).

The ask page asks for the number of steps first (`docs/alignment/07 §7.3`
step 1): one integer turns “find the peaks of a novelty curve” into “find the
K-1 change points that best split this signal”, which kernel change-point
detection solves exactly (`docs/alignment/05 §7`, `07 §2.16`). The
`known-k` capability is that consumer of `k`:

- **features**: a frame-wise description of the media’s audio
  ([`audio_features()`](_autosummary/paces.known_k.html.md#paces.known_k.audio_features): MFCCs and their spectral contrast, each dimension
  standardised), through paces’ own audio decode (the `[audio]` extra);
- **cuts**: [`known_k_cuts()`](_autosummary/paces.known_k.html.md#paces.known_k.known_k_cuts), `ruptures.KernelCPD(...).predict(n_bkps=K-1)`
  over those frames, no cut closer than `min_step_s` to another or to an end
  (the `[cpd]` extra; `ruptures` is BSD-2-Clause);
- **names**: zipped on when a step list of exactly K was given, else honestly
  unnamed (the `explicit` segmenter’s rule, [`paces.segmenters.steps_on_boundaries()`](_autosummary/paces.segmenters.html.md#paces.segmenters.steps_on_boundaries)).

The boundaries are a proposal: the confidence is low
([`DFLT_KNOWN_K_CONFIDENCE`](_autosummary/paces.known_k.html.md#paces.known_k.DFLT_KNOWN_K_CONFIDENCE)) and the result is flagged
`boundaries-proposed` for the ask page to confirm. A K the media is too
short to hold (fewer than `min_step_s` per step) is refused, with a reason,
never a made-up split.

The pure core, [`known_k_cuts()`](_autosummary/paces.known_k.html.md#paces.known_k.known_k_cuts), runs on any feature matrix:

```pycon
>>> import numpy as np
>>> x = np.repeat([[0.0], [5.0], [0.0]], 50, axis=0)  # three flat steps (needs ruptures)
>>> known_k_cuts(x, 3, frame_s=0.1, min_step_s=1.0)
[5.0, 10.0]
```

### Module Attributes

| [`DFLT_HOP_S`](_autosummary/paces.known_k.html.md#paces.known_k.DFLT_HOP_S)              | fine enough for a step boundary, coarse enough that kernel change-point detection stays fast on a long video.   |
|--------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------|
| [`DFLT_N_MFCC`](_autosummary/paces.known_k.html.md#paces.known_k.DFLT_N_MFCC)             | MFCC coefficients per frame.                                                                                    |
| [`DFLT_KNOWN_K_MIN_STEP_S`](_autosummary/paces.known_k.html.md#paces.known_k.DFLT_KNOWN_K_MIN_STEP_S) | The narrowest step a cut may make (s), from a cut or an end.                                                    |
| [`DFLT_KNOWN_K_CONFIDENCE`](_autosummary/paces.known_k.html.md#paces.known_k.DFLT_KNOWN_K_CONFIDENCE) | the human confirms it on the ask page.                                                                          |
| [`DFLT_KERNEL`](_autosummary/paces.known_k.html.md#paces.known_k.DFLT_KERNEL)             | rbf compares feature distributions, not just means.                                                             |
| [`DFLT_SAMPLE_RATE`](_autosummary/paces.known_k.html.md#paces.known_k.DFLT_SAMPLE_RATE)        | The sample rate audio is decoded at for the features.                                                           |

### Functions

| [`audio_features`](_autosummary/paces.known_k.html.md#paces.known_k.audio_features)(path, \*[, hop_s, n_mfcc, ...])   | `(features, frame_s, duration_s)` of the audio of `path`: per frame, its MFCCs and spectral contrast, each dimension standardised over the media (so no one dimension's scale decides the cuts).                                                 |
|---------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`known_k_cuts`](_autosummary/paces.known_k.html.md#paces.known_k.known_k_cuts)(features, k, \*, frame_s[, ...])    | The `k - 1` interior cut times (s) that best split `features` (one row per frame, `frame_s` apart) into `k` steps, by kernel change-point detection; `[]` for one step, `None` when `k` steps of at least `min_step_s` do not fit in the frames. |

### paces.known_k.DFLT_HOP_S *: [float](https://docs.python.org/3/builtins/functions.html#float)* *= 0.1*

fine enough for a step boundary, coarse
enough that kernel change-point detection stays fast on a long video.

* **Type:**
  Seconds between two feature frames

### paces.known_k.DFLT_KERNEL *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)* *= 'rbf'*

rbf compares feature distributions, not just means.

* **Type:**
  The ruptures kernel

### paces.known_k.DFLT_KNOWN_K_CONFIDENCE *: [float](https://docs.python.org/3/builtins/functions.html#float)* *= 0.35*

the human confirms it on the ask page.

* **Type:**
  A proposal from the signal alone

### paces.known_k.DFLT_KNOWN_K_MIN_STEP_S *: [float](https://docs.python.org/3/builtins/functions.html#float)* *= 2.0*

The narrowest step a cut may make (s), from a cut or an end.

### paces.known_k.DFLT_N_MFCC *: [int](https://docs.python.org/3/builtins/functions.html#int)* *= 13*

MFCC coefficients per frame.

### paces.known_k.DFLT_SAMPLE_RATE *: [int](https://docs.python.org/3/builtins/functions.html#int)* *= 22050*

The sample rate audio is decoded at for the features.

### paces.known_k.audio_features(path, `*`, hop_s=0.1, n_mfcc=13, sample_rate=22050)

`(features, frame_s, duration_s)` of the audio of `path`: per frame,
its MFCCs and spectral contrast, each dimension standardised over the
media (so no one dimension’s scale decides the cuts).

* **Return type:**
  [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`Any`](https://docs.python.org/3/library/typing.html#typing.Any), [`float`](https://docs.python.org/3/builtins/functions.html#float), [`float`](https://docs.python.org/3/builtins/functions.html#float)]

### paces.known_k.known_k_cuts(features, k, `*`, frame_s, min_step_s=2.0, kernel='rbf')

The `k - 1` interior cut times (s) that best split `features` (one
row per frame, `frame_s` apart) into `k` steps, by kernel
change-point detection; `[]` for one step, `None` when `k` steps of
at least `min_step_s` do not fit in the frames.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`float`](https://docs.python.org/3/builtins/functions.html#float)] | [`None`](https://docs.python.org/3/builtins/constants.html#None)


# _autosummary/paces.landmarks.html.md

# paces.landmarks

A `subject_locator` built from landmarks the caller already holds.

`paces.pose:rtmlib_pose` detects people from the video itself. A caller that
already has landmarks for the media (from its own pose pass, in its own store)
should not run detection twice: [`from_landmarks()`](_autosummary/paces.landmarks.html.md#paces.landmarks.from_landmarks) turns what it has into a
locator that follows the ADR-0005 §3 contract, so `derive` crops without
re-detecting:

```default
derive_document(doc, media=..., doc_path=..., subject_locator=from_landmarks(samples))
```

The landmarks are *evidence*, never a crop: this module only boxes them (the
bounding box of each person’s points, plus an optional `margin`). Resolving
the one static box per excerpt window stays the core’s
[`resolve_crop_box()`](_autosummary/paces.derivation.html.md#paces.derivation.resolve_crop_box), exactly as for any locator.

Producing the landmarks is the caller’s analysis and out of scope here.

### Functions

| [`from_landmarks`](_autosummary/paces.landmarks.html.md#paces.landmarks.from_landmarks)(landmarks, \*[, kind, margin, ...])   | A `subject_locator` that boxes landmarks the caller supplies.   |
|-------------------------------------------------------------------------------------------------------|-----------------------------------------------------------------|

### Classes

| [`LandmarkLocator`](_autosummary/paces.landmarks.html.md#paces.landmarks.LandmarkLocator)(\*, landmarks[, kind, ...])   | The locator [`from_landmarks()`](_autosummary/paces.landmarks.html.md#paces.landmarks.from_landmarks) returns: callable per the seam contract.   |
|------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------|

### *class* paces.landmarks.LandmarkLocator(`*`, landmarks, kind='points', margin=0.0, min_points=1)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

The locator [`from_landmarks()`](_autosummary/paces.landmarks.html.md#paces.landmarks.from_landmarks) returns: callable per the seam contract.

`landmarks` is a `Landmarks` table, or a callable taking the
[`LocateQuery`](_autosummary/paces.derivation.html.md#paces.derivation.LocateQuery) and returning one (for landmarks the
caller reads lazily from its own store, one window at a time).

#### *property* locator_name *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)*

The policy identity the crop recipe records. A table’s content digest is
in it, so changed landmarks re-locate rather than silently reusing a box
measured from other data; a callable names itself.

### paces.landmarks.from_landmarks(landmarks, `*`, kind='points', margin=0.0, min_points=1)

A `subject_locator` that boxes landmarks the caller supplies.

* **Parameters:**
  * **landmarks** – `{t_s: persons}` or `[(t_s, persons), ...]` (see
    `Landmarks`), or a callable `LocateQuery -> that` for lazy
    lookup. Only samples inside the excerpt window are used.
  * **kind** ([`Literal`](https://docs.python.org/3/library/typing.html#typing.Literal)[`'points'`, `'boxes'`]) – `"points"` (each person is `(x, y)` landmark points, boxed by
    their extent) or `"boxes"` (each person is an `(x, y, w, h)`).
  * **margin** ([`float`](https://docs.python.org/3/builtins/functions.html#float)) – fraction of a person’s box added on every side; the core’s crop
    policy pads again, so the default is none.
  * **min_points** ([`int`](https://docs.python.org/3/builtins/functions.html#int)) – a person with fewer finite points is ignored.
* **Return type:**
  [`LandmarkLocator`](_autosummary/paces.landmarks.html.md#paces.landmarks.LandmarkLocator)

Returns `None` (no crop, the honest answer) for a window with no usable
sample.

```pycon
>>> loc = from_landmarks({1.0: [[(10, 20), (30, 60)]]})
>>> q = LocateQuery("m.mp4", 0.0, 2.0, 100, 100, "s")
>>> loc(q).samples
((1.0, ((10, 20, 20, 40),)),)
```


# _autosummary/paces.measure.html.md

# paces.measure

Measure a [`MetricGrid`](_autosummary/paces.model.html.md#paces.model.MetricGrid) from the media itself.

Roadmap issue #2: when no grid is supplied, the media can often supply its
own — the fleet’s `mixing` package owns the primitives (speech/music
segmentation, beat tracking) and this module composes them, in the cost order
the POC proved out (`docs/01-what-was-built.md §3.1`):

1. **Macro-structure** — `find_segments(strategy="speech_music")` splits
   talk from music; the longest music region is where a routine lives.
2. **Tempo** — `beat_grid` on that region (librosa under the hood).
3. **Origin** — the weak link, stated honestly: tempo alone cannot give the
   phase. v1 anchors on the first detected beat of the music region, reports
   LOW confidence, and flags the estimate for confirmation — per ADR-0003, a
   default chosen automatically must be reported with its confidence and
   overridable by one keyword (`grid=`).

Honesty under failure (adversarial review, PR #13): media with no beat
structure — silence, ambience, an empty file — yields a grid whose tempo is
honestly `None` (never `"0"`: [`MetricGrid`](_autosummary/paces.model.html.md#paces.model.MetricGrid) refuses
non-positive tempi) plus a `tempo-unmeasured` flag, and the `segment()`
facade keeps its returns-a-Segmentation-always contract.

The `grid-measured` capability wires this into `
segment()`: media + a step list with durations, no full grid → measure, then
place exactly as `grid-placed` would. A *partial* `grid=` is honoured as
“what the caller knows” — unit and subdivisions always, and a caller-supplied
tempo or origin **wins over the measured value** (explicit beats inferred),
with a `tempo-disagreement` flag when the media measurably disagrees — the
POC’s doc-said-100-video-says-129 lesson, surfaced as a diff instead of
silently resolved either way.

Everything heavy is imported lazily — `import paces` never pulls librosa —
and the capability preflights `mixing`/`librosa` (the `[audio]` extra).

### Module Attributes

| [`DFLT_MEASURED_CONFIDENCE`](_autosummary/paces.measure.html.md#paces.measure.DFLT_MEASURED_CONFIDENCE)   | "first beat of the music region" is right when the routine starts on bar one, and wrong by an intro.   |
|-----------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------|
| [`KNOWN_ORIGIN_CONFIDENCE`](_autosummary/paces.measure.html.md#paces.measure.KNOWN_ORIGIN_CONFIDENCE)    | A caller-supplied origin removes the weak link; the tempo half is reliable.                            |
| [`FIT_BONUS`](_autosummary/paces.measure.html.md#paces.measure.FIT_BONUS)                  | Earned when the declared routine length fits inside the music region.                                  |
| [`TEMPO_DISAGREEMENT_RTOL`](_autosummary/paces.measure.html.md#paces.measure.TEMPO_DISAGREEMENT_RTOL)    | A caller tempo further than this (relative) from the measured one is flagged.                          |

### Functions

| [`measure_grid`](_autosummary/paces.measure.html.md#paces.measure.measure_grid)(media, \*[, unit, subdivisions, ...])   | Measure tempo, macro-structure and (estimated) origin from *media*.   |
|-------------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------|

### Classes

| [`GridMeasurement`](_autosummary/paces.measure.html.md#paces.measure.GridMeasurement)(\*, grid, confidence[, ...])   | A measured grid, how much to trust it, and the evidence why.   |
|-------------------------------------------------------------------------------------------------|----------------------------------------------------------------|

### Exceptions

| [`MediaDecodeError`](_autosummary/paces.measure.html.md#paces.measure.MediaDecodeError)   | The file exists but could not be read as audio.   |
|---------------------------------------------------------------------|---------------------------------------------------|

### paces.measure.DFLT_MEASURED_CONFIDENCE *= 0.5*

“first beat of the music
region” is right when the routine starts on bar one, and wrong by an intro.

* **Type:**
  The origin estimate is the honest weak link

### paces.measure.FIT_BONUS *= 0.2*

Earned when the declared routine length fits inside the music region.

### *class* paces.measure.GridMeasurement(`*`, grid, confidence, flags=(), evidence=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

A measured grid, how much to trust it, and the evidence why.

### paces.measure.KNOWN_ORIGIN_CONFIDENCE *= 0.75*

A caller-supplied origin removes the weak link; the tempo half is reliable.

### *exception* paces.measure.MediaDecodeError

Bases: [`ValueError`](https://docs.python.org/3/builtins/exceptions.html#ValueError)

The file exists but could not be read as audio.

### paces.measure.TEMPO_DISAGREEMENT_RTOL *= 0.02*

A caller tempo further than this (relative) from the measured one is flagged.

### paces.measure.measure_grid(media, `*`, unit='eight', subdivisions=8, tempo_bpm=None, origin=None, total_units=None, sample_rate=22050)

Measure tempo, macro-structure and (estimated) origin from *media*.

*media* is a local audio (or audio-bearing) file. *tempo_bpm* and
*origin*, when given, are what the caller already knows: they WIN over
the measured values (a disagreement is flagged, never silently resolved).
*total_units* (the sum of a step list’s durations) buys a sanity check: a
routine that cannot fit inside the detected music region is flagged.

Returns a [`GridMeasurement`](_autosummary/paces.measure.html.md#paces.measure.GridMeasurement); whatever could not be measured stays
honestly `None` on the grid, with a flag naming it.

* **Return type:**
  [`GridMeasurement`](_autosummary/paces.measure.html.md#paces.measure.GridMeasurement)


# _autosummary/paces.media_paths.html.md

# paces.media_paths

Where a document’s relative media lives, and the one boundary it is read within.

A document’s artifact uris are relative to a *base* folder (`media_from`,
usually the document’s own folder). Reading them is confined to a *root*
(`media_root`, by default the base itself), so a document cannot name a file
the caller did not mean to expose; a caller whose media sits beside the
document (`../media/a.mp4`) widens the root explicitly. Both renderers that
read files (flow copies them, card embeds posters) resolve through here.

### Module Attributes

| [`SHOWN_ROLES`](_autosummary/paces.media_paths.html.md#paces.media_paths.SHOWN_ROLES)   | clip, gif, poster; card: poster).   |
|----------------------------------------------------------------|-------------------------------------|

### Functions

| [`is_relative_path`](_autosummary/paces.media_paths.html.md#paces.media_paths.is_relative_path)(uri)                            | A file path relative to the document: no scheme, no leading slash or drive.                                                         |
|---------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------------------|
| [`resolve_media`](_autosummary/paces.media_paths.html.md#paces.media_paths.resolve_media)(uri, media_from[, media_root])     | The file `uri` names, or `None` when it is not a relative path, there is no base, or the file does not exist.                       |
| [`unshowable_steps`](_autosummary/paces.media_paths.html.md#paces.media_paths.unshowable_steps)(doc)                            | Steps that have artifacts, none of which has a role a renderer knows, as `(step id, roles)`: such a step would render an empty box. |
| [`warn_unshowable`](_autosummary/paces.media_paths.html.md#paces.media_paths.warn_unshowable)(doc, renderer, \*[, stacklevel]) | Warn, naming steps and roles, about artifacts `renderer` cannot show.                                                               |

### paces.media_paths.SHOWN_ROLES *= ('clip', 'gif', 'poster')*

clip, gif, poster; card:
poster). Kept equal to `SHOWN_ROLES` in `flow-core.js` by a test.

* **Type:**
  The artifact roles the renderers can show (flow

### paces.media_paths.is_relative_path(uri)

A file path relative to the document: no scheme, no leading slash or drive.

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### paces.media_paths.resolve_media(uri, media_from, media_root=None)

The file `uri` names, or `None` when it is not a relative path, there
is no base, or the file does not exist.

Raises `ValueError` when the uri leaves the root (`media_root`, default
`media_from`): the caller must widen it on purpose.

* **Return type:**
  [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### paces.media_paths.unshowable_steps(doc)

Steps that have artifacts, none of which has a role a renderer knows, as
`(step id, roles)`: such a step would render an empty box.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]]]

### paces.media_paths.warn_unshowable(doc, renderer, `*`, stacklevel=2)

Warn, naming steps and roles, about artifacts `renderer` cannot show.

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)


# _autosummary/paces.model.html.md

# paces.model

The paces intermediate representation: the `StepDocument`.

This is the contract between *analysis* (segment media into steps) and
*rendering* (emit a practice page, a PDF, a deck). Renderers depend on this
document and never on the analyser — the parse → AST → render split the whole
package is organised around (`docs/03-design-brief.md §1`).

Design decisions, each argued in `docs/07-annotation-model.md`:

- **A step has SEVERAL source spans.** The at-tempo run-through and the slow
  explanation are the same step seen twice; `Step.spans` is a list and a
  one-span model is wrong on day one.
- **Duration is domain-specific.** A dance counts 8-counts, a workout counts
  reps; `Measure(value, unit)` stores the unit the learner actually counts,
  and wall-clock seconds are *derived* via the optional `MetricGrid`.
- **No floats on the wire.** Times are decimal strings (`"231.3"`) — exact,
  diffable as one token. Absolute positions are computed by [`resolve()`](_autosummary/paces.model.html.md#paces.model.resolve),
  never stored.
- **camelCase on the wire, snake_case in Python** (the walkthru convention).
- **Uncertainty is content.** The POC’s `note` fields are promoted to
  [`OpenQuestion`](_autosummary/paces.model.html.md#paces.model.OpenQuestion); human decisions regeneration must not overwrite are
  [`Lock`](_autosummary/paces.model.html.md#paces.model.Lock) records.

### Module Attributes

| [`SCHEMA_VERSION`](_autosummary/paces.model.html.md#paces.model.SCHEMA_VERSION)   | a note may be an object ([`Note`](_autosummary/paces.model.html.md#paces.model.Note)) saying whose words it is; plain-string notes keep their meaning.                    |
|-------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`Slug`](_autosummary/paces.model.html.md#paces.model.Slug)             | Git-readable stable identifier — deliberately NOT a uuid4.                                                                                                          |
| [`Decimal`](_autosummary/paces.model.html.md#paces.model.Decimal)          | Exact decimal number as a string ("231.3") — no float representation drift.                                                                                         |
| [`QuoteBy`](_autosummary/paces.model.html.md#paces.model.QuoteBy)          | Whose words a quote is; the same four values the fleet's score format uses.                                                                                         |
| [`Authority`](_autosummary/paces.model.html.md#paces.model.Authority)        | `said` (the quoted words, about this), `applied` (a quoted general rule applied to something its author did not name), `drafted` (written by an agent, to confirm). |

### Functions

| [`decimal_str`](_autosummary/paces.model.html.md#paces.model.decimal_str)(value, \*[, places])   | A clean wire decimal from a number ('95.78', never '95.78000000001').                                                                                                                               |
|-------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`dumps_document`](_autosummary/paces.model.html.md#paces.model.dumps_document)(doc)                | Serialise a document to its canonical wire form.                                                                                                                                                    |
| [`loads_document`](_autosummary/paces.model.html.md#paces.model.loads_document)(text)               | Parse a document from its wire form (accepts camelCase or snake_case).                                                                                                                              |
| [`required_schema_version`](_autosummary/paces.model.html.md#paces.model.required_schema_version)(doc)       | The oldest schema version that can hold `doc`: 0.3.0 for a note that is a [`Note`](_autosummary/paces.model.html.md#paces.model.Note), 0.2.0 for notes, resources or a cue label, else 0.1.0 (paces#115). |
| [`resolve`](_autosummary/paces.model.html.md#paces.model.resolve)(doc)                       | Compute absolute metric offsets (and wall-clock times, when the grid allows) for every step.                                                                                                        |
| [`schema_version_needed`](_autosummary/paces.model.html.md#paces.model.schema_version_needed)(doc)         | The version `doc` needs when it declares an older one (or `None`): a document must not use a feature of a schema newer than the one it declares (paces#115).                                        |
| [`seconds_per_unit`](_autosummary/paces.model.html.md#paces.model.seconds_per_unit)(grid)             | Seconds one domain unit lasts under *grid*, or None without a tempo.                                                                                                                                |
| [`validate_document`](_autosummary/paces.model.html.md#paces.model.validate_document)(doc)             | Semantic checks beyond the schema.                                                                                                                                                                  |

### Classes

| [`Anchor`](_autosummary/paces.model.html.md#paces.model.Anchor)(\*, step[, offset])                         | Where a cue attaches: a step, plus an optional relative offset in the domain unit.                                                                                                                                                                                             |
|-----------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`ArtifactRef`](_autosummary/paces.model.html.md#paces.model.ArtifactRef)(\*, role, uri[, assetId, mime, ...])   | WHAT a derived file is, never HOW it was made — the recipe lives in the evidence layer (`paces.evidence`, tier `derivation`) and in the committed span-address-keyed `<stem>.recipes.json` sidecar (ADR-0005 §3), which stay in step: both are keyed by the same span address. |
| [`Cue`](_autosummary/paces.model.html.md#paces.model.Cue)(\*, id, kind, text, anchor[, duration, ...])   | A landmark the learner can hear or watch for (a lyric, a count, ...).                                                                                                                                                                                                          |
| [`Lock`](_autosummary/paces.model.html.md#paces.model.Lock)(\*, path, by, at[, was, reason])              | A human (or approved-AI) decision that regeneration MUST NOT overwrite.                                                                                                                                                                                                        |
| [`Measure`](_autosummary/paces.model.html.md#paces.model.Measure)(\*, value, unit)                           | A duration in the DOMAIN's own unit — never seconds unless the domain's unit is seconds.                                                                                                                                                                                       |
| [`MetricGrid`](_autosummary/paces.model.html.md#paces.model.MetricGrid)(\*, unit[, subdivisions, ...])          | How the domain unit relates to wall-clock time, when it does at all.                                                                                                                                                                                                           |
| [`Note`](_autosummary/paces.model.html.md#paces.model.Note)(\*, text[, quote, authority, attrs])          | A document-level note that says whose words it is.                                                                                                                                                                                                                             |
| [`NoteQuote`](_autosummary/paces.model.html.md#paces.model.NoteQuote)(\*, text[, by, span])                    | Verbatim words behind a note, whose they are, and (optionally) where they sit in a source.                                                                                                                                                                                     |
| [`OpenQuestion`](_autosummary/paces.model.html.md#paces.model.OpenQuestion)(\*, id, text[, status, ...])          | The POC's `note` fields, promoted: uncertainty and its resolution are first-class content, not scratch.                                                                                                                                                                        |
| [`Origin`](_autosummary/paces.model.html.md#paces.model.Origin)(\*[, annotationId, valueDigest, ...])       | Back-reference into the evidence layer: why this node says what it says, and what a regeneration may replace.                                                                                                                                                                  |
| [`Resource`](_autosummary/paces.model.html.md#paces.model.Resource)(\*, id, name[, kind, quantity, ...])      | One thing the routine needs (an item, a tool, a space, an ingredient).                                                                                                                                                                                                         |
| [`Source`](_autosummary/paces.model.html.md#paces.model.Source)(\*, id, kind, uri[, assetId, ...])          | One input the document's spans refer into (a video, a notes doc, ...).                                                                                                                                                                                                         |
| [`SourceSpan`](_autosummary/paces.model.html.md#paces.model.SourceSpan)(\*, source[, role, end, excerpt, ...])  | ONE step's presence in ONE source, in ONE role.                                                                                                                                                                                                                                |
| [`Step`](_autosummary/paces.model.html.md#paces.model.Step)(\*, id, name, duration[, description, ...])   | One named piece of the routine — the unit a learner practises.                                                                                                                                                                                                                 |
| [`StepDocument`](_autosummary/paces.model.html.md#paces.model.StepDocument)(\*[, kind, schemaVersion, lang, ...]) | The committed, hand-editable, git-diffable step document — the AST.                                                                                                                                                                                                            |

### *class* paces.model.Anchor(`*`, step, offset=None)

Bases: `_Base`

Where a cue attaches: a step, plus an optional relative offset in the
domain unit. NEVER an absolute time.

#### model_config *: [ClassVar](https://docs.python.org/3/library/typing.html#typing.ClassVar)[ConfigDict]* *= {'alias_generator': <function to_camel>, 'extra': 'forbid', 'populate_by_name': True}*

Configuration for the model, should be a dictionary conforming to [`ConfigDict`][pydantic.config.ConfigDict].

### *class* paces.model.ArtifactRef(\*, role, uri, assetId=None, mime=None, width=None, height=None, durationS=None, derivedFrom=None, attrs=<factory>)

Bases: `_Base`

WHAT a derived file is, never HOW it was made — the recipe lives in the
evidence layer (`paces.evidence`, tier `derivation`) and in the
committed span-address-keyed `<stem>.recipes.json` sidecar (ADR-0005 §3),
which stay in step: both are keyed by the same span address.

#### model_config *: [ClassVar](https://docs.python.org/3/library/typing.html#typing.ClassVar)[ConfigDict]* *= {'alias_generator': <function to_camel>, 'extra': 'forbid', 'populate_by_name': True}*

Configuration for the model, should be a dictionary conforming to [`ConfigDict`][pydantic.config.ConfigDict].

### paces.model.Authority

`said` (the quoted words, about this),
`applied` (a quoted general rule applied to something its author did not name),
`drafted` (written by an agent, to confirm). The same three the fleet’s score format uses.

* **Type:**
  How a note relates to the words behind it

alias of [`Literal`](https://docs.python.org/3/library/typing.html#typing.Literal)[‘said’, ‘applied’, ‘drafted’]

### *class* paces.model.Cue(\*, id, kind, text, anchor, duration=None, source=None, atS=None, label=None, attrs=<factory>)

Bases: `_Base`

A landmark the learner can hear or watch for (a lyric, a count, …).

#### model_config *: [ClassVar](https://docs.python.org/3/library/typing.html#typing.ClassVar)[ConfigDict]* *= {'alias_generator': <function to_camel>, 'extra': 'forbid', 'populate_by_name': True}*

Configuration for the model, should be a dictionary conforming to [`ConfigDict`][pydantic.config.ConfigDict].

### paces.model.Decimal

Exact decimal number as a string (“231.3”) — no float representation drift.

alias of `Annotated`[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), FieldInfo(annotation=NoneType, required=True, metadata=[_PydanticGeneralMetadata(pattern=’^-?\\d+(\\.\\d+)?$’)])]

### *class* paces.model.Lock(`*`, path, by, at, was=None, reason=None)

Bases: `_Base`

A human (or approved-AI) decision that regeneration MUST NOT overwrite.

#### model_config *: [ClassVar](https://docs.python.org/3/library/typing.html#typing.ClassVar)[ConfigDict]* *= {'alias_generator': <function to_camel>, 'extra': 'forbid', 'populate_by_name': True}*

Configuration for the model, should be a dictionary conforming to [`ConfigDict`][pydantic.config.ConfigDict].

### *class* paces.model.Measure(`*`, value, unit)

Bases: `_Base`

A duration in the DOMAIN’s own unit — never seconds unless the domain’s
unit is seconds.

#### model_config *: [ClassVar](https://docs.python.org/3/library/typing.html#typing.ClassVar)[ConfigDict]* *= {'alias_generator': <function to_camel>, 'extra': 'forbid', 'populate_by_name': True}*

Configuration for the model, should be a dictionary conforming to [`ConfigDict`][pydantic.config.ConfigDict].

### *class* paces.model.MetricGrid(`*`, unit, subdivisions=1, tempoBpm=None, origin=None, originSource=None)

Bases: `_Base`

How the domain unit relates to wall-clock time, when it does at all.

Optional by design: a “reps” domain has no grid; a dance routine does —
and the grid is what drives the metronome and [`resolve()`](_autosummary/paces.model.html.md#paces.model.resolve).

A non-positive tempo or subdivision count is unrepresentable, not merely
discouraged: a zero tempo makes every duration infinite and every
`seconds_per_unit` division a crash, so “tempo unknown” is spelled
`tempo_bpm=None`, never `"0"`.

#### model_config *: [ClassVar](https://docs.python.org/3/library/typing.html#typing.ClassVar)[ConfigDict]* *= {'alias_generator': <function to_camel>, 'extra': 'forbid', 'populate_by_name': True}*

Configuration for the model, should be a dictionary conforming to [`ConfigDict`][pydantic.config.ConfigDict].

### *class* paces.model.Note(\*, text, quote=None, authority=None, attrs=<factory>)

Bases: `_Base`

A document-level note that says whose words it is.

A plain string note is the document’s own words; a `Note` adds the `quote`
behind it (with `quote.by`: who said it) and `authority`, so a renderer can label
it (“Your coach”) the way it labels a cue (paces#112). `attrs` is the open bag.

#### model_config *: [ClassVar](https://docs.python.org/3/library/typing.html#typing.ClassVar)[ConfigDict]* *= {'alias_generator': <function to_camel>, 'extra': 'forbid', 'populate_by_name': True}*

Configuration for the model, should be a dictionary conforming to [`ConfigDict`][pydantic.config.ConfigDict].

### *class* paces.model.NoteQuote(`*`, text, by=None, span=None)

Bases: `_Base`

Verbatim words behind a note, whose they are, and (optionally) where they sit in
a source. The same shape as a score’s quote (`span` here is a paces
[`SourceSpan`](_autosummary/paces.model.html.md#paces.model.SourceSpan); a locator into written text is a later, additive step).

#### model_config *: [ClassVar](https://docs.python.org/3/library/typing.html#typing.ClassVar)[ConfigDict]* *= {'alias_generator': <function to_camel>, 'extra': 'forbid', 'populate_by_name': True}*

Configuration for the model, should be a dictionary conforming to [`ConfigDict`][pydantic.config.ConfigDict].

### *class* paces.model.OpenQuestion(\*, id, text, status='open', resolution=None, evidence=<factory>)

Bases: `_Base`

The POC’s `note` fields, promoted: uncertainty and its resolution are
first-class content, not scratch.

#### model_config *: [ClassVar](https://docs.python.org/3/library/typing.html#typing.ClassVar)[ConfigDict]* *= {'alias_generator': <function to_camel>, 'extra': 'forbid', 'populate_by_name': True}*

Configuration for the model, should be a dictionary conforming to [`ConfigDict`][pydantic.config.ConfigDict].

### *class* paces.model.Origin(`*`, annotationId=None, valueDigest=None, generatedBy=None, confidence=None)

Bases: `_Base`

Back-reference into the evidence layer: why this node says what it says,
and what a regeneration may replace.

#### model_config *: [ClassVar](https://docs.python.org/3/library/typing.html#typing.ClassVar)[ConfigDict]* *= {'alias_generator': <function to_camel>, 'extra': 'forbid', 'populate_by_name': True}*

Configuration for the model, should be a dictionary conforming to [`ConfigDict`][pydantic.config.ConfigDict].

### paces.model.QuoteBy

Whose words a quote is; the same four values the fleet’s score format uses.

alias of [`Literal`](https://docs.python.org/3/library/typing.html#typing.Literal)[‘teacher’, ‘reference’, ‘learner’, ‘agent’]

### *class* paces.model.Resource(`*`, id, name, kind='item', quantity=None, optional=False, note=None)

Bases: `_Base`

One thing the routine needs (an item, a tool, a space, an ingredient).

The document-level half of the resource track docs/09 names: the printed
“what you need” list. A step does not reference it yet (additive later).
`quantity` is a [`Measure`](_autosummary/paces.model.html.md#paces.model.Measure) in the domain’s own unit, so there is no
second number format.

#### model_config *: [ClassVar](https://docs.python.org/3/library/typing.html#typing.ClassVar)[ConfigDict]* *= {'alias_generator': <function to_camel>, 'extra': 'forbid', 'populate_by_name': True}*

Configuration for the model, should be a dictionary conforming to [`ConfigDict`][pydantic.config.ConfigDict].

### paces.model.SCHEMA_VERSION *= '0.3.0'*

a note may be an object ([`Note`](_autosummary/paces.model.html.md#paces.model.Note)) saying whose words it is;
plain-string notes keep their meaning. Additive for writers, but a 0.2.0 reader
(schema or player) sees a note that is no longer always a string.
0.2.0 (paces#75): additive — `StepDocument.notes`, `StepDocument.resources`
and `Cue.label`, all optional with defaults; every 0.1.0 document is valid.

* **Type:**
  0.3.0 (paces#112)

### paces.model.Slug

Git-readable stable identifier — deliberately NOT a uuid4.

alias of `Annotated`[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), FieldInfo(annotation=NoneType, required=True, metadata=[_PydanticGeneralMetadata(pattern=’^[a-z0-9][a-z0-9._-]\*$’)])]

### *class* paces.model.Source(\*, id, kind, uri, assetId=None, durationS=None, title=None, attribution=None, rights=None, attrs=<factory>)

Bases: `_Base`

One input the document’s spans refer into (a video, a notes doc, …).

#### model_config *: [ClassVar](https://docs.python.org/3/library/typing.html#typing.ClassVar)[ConfigDict]* *= {'alias_generator': <function to_camel>, 'extra': 'forbid', 'populate_by_name': True}*

Configuration for the model, should be a dictionary conforming to [`ConfigDict`][pydantic.config.ConfigDict].

### *class* paces.model.SourceSpan(\*, source, role='performance', start, end=None, excerpt=None, marks=None, label=None, caption=None, confidence=None, attrs=<factory>)

Bases: `_Base`

ONE step’s presence in ONE source, in ONE role. A step has a LIST of
these — several roles is the norm, not the exception.

`end=None` means “starts here, extent not recorded” (a deep link is a
point of entry, not an interval; recording an end it does not know would
be invention, not data).

#### model_config *: [ClassVar](https://docs.python.org/3/library/typing.html#typing.ClassVar)[ConfigDict]* *= {'alias_generator': <function to_camel>, 'extra': 'forbid', 'populate_by_name': True}*

Configuration for the model, should be a dictionary conforming to [`ConfigDict`][pydantic.config.ConfigDict].

### *class* paces.model.Step(\*, id, name, duration, description='', spans=<factory>, artifacts=<factory>, steps=<factory>, repeat=1, optional=False, variantOf=None, tags=<factory>, questions=<factory>, origin=None, locks=<factory>, attrs=<factory>)

Bases: `_Base`

One named piece of the routine — the unit a learner practises.

A step is a step: sub-steps are `Step``s in ``steps`. `repeat` says the
children cycle N times (the POC’s block 9 is `repeat=4` over two
sub-steps — structure, where the original hand-wrote a display override).

#### model_config *: [ClassVar](https://docs.python.org/3/library/typing.html#typing.ClassVar)[ConfigDict]* *= {'alias_generator': <function to_camel>, 'extra': 'forbid', 'populate_by_name': True}*

Configuration for the model, should be a dictionary conforming to [`ConfigDict`][pydantic.config.ConfigDict].

### *class* paces.model.StepDocument(\*, kind='StepDocument', schemaVersion='0.3.0', id, title, lang='en', domain='generic', metric=None, sources=<factory>, steps=<factory>, cues=<factory>, resources=<factory>, notes=<factory>, questions=<factory>, credits=None, locks=<factory>, attrs=<factory>)

Bases: `_Base`

The committed, hand-editable, git-diffable step document — the AST.

#### model_config *: [ClassVar](https://docs.python.org/3/library/typing.html#typing.ClassVar)[ConfigDict]* *= {'alias_generator': <function to_camel>, 'extra': 'forbid', 'populate_by_name': True}*

Configuration for the model, should be a dictionary conforming to [`ConfigDict`][pydantic.config.ConfigDict].

### paces.model.decimal_str(value, `*`, places=3)

A clean wire decimal from a number (‘95.78’, never ‘95.78000000001’).

The one shared serialisation helper for computed values entering the
document’s no-floats wire format.

```pycon
>>> decimal_str(72.60000000000001, places=3)
'72.6'
>>> decimal_str(-0.0004, places=3)  # rounds to zero: no sign
'0'
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### paces.model.dumps_document(doc)

Serialise a document to its canonical wire form.

camelCase keys in declaration order, 2-space indent, UTF-8 readable
(`ensure_ascii=False` equivalent), trailing newline.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### paces.model.loads_document(text)

Parse a document from its wire form (accepts camelCase or snake_case).

* **Return type:**
  [`StepDocument`](_autosummary/paces.model.html.md#paces.model.StepDocument)

### paces.model.required_schema_version(doc)

The oldest schema version that can hold `doc`: 0.3.0 for a note that is a
[`Note`](_autosummary/paces.model.html.md#paces.model.Note), 0.2.0 for notes, resources or a cue label, else 0.1.0 (paces#115).

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### paces.model.resolve(doc)

Compute absolute metric offsets (and wall-clock times, when the grid
allows) for every step. Pure; the analogue of walkthru’s
`resolve_timeline`.

Returns a JSON-able dict: `{"unit", "seconds_per_unit", "origin_s",
"total_units", "steps": [{"id", "name", "offset", "duration", "start_s",
"end_s", "repeat", "children": [...]}, ...]}`. Times are floats — this is
a computed view, not the stored document.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### paces.model.schema_version_needed(doc)

The version `doc` needs when it declares an older one (or `None`): a document
must not use a feature of a schema newer than the one it declares (paces#115).

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### paces.model.seconds_per_unit(grid)

Seconds one domain unit lasts under *grid*, or None without a tempo.

```pycon
>>> seconds_per_unit(MetricGrid(unit='eight', subdivisions=8, tempo_bpm='129.2'))
3.7151702786377707
```

* **Return type:**
  [`float`](https://docs.python.org/3/builtins/functions.html#float) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### paces.model.validate_document(doc)

Semantic checks beyond the schema. Returns human-readable issues
(empty list = clean); never raises.

Checks: children durations account for the parent’s (`repeat` included;
only when the children count in the parent’s own unit),
span sources exist, cue anchors point at real steps, step ids are unique
(id-addressed edits and the regeneration merge both key on them — a
duplicate makes those silently ambiguous), and no raw `float` has
leaked onto the no-floats wire through an `attrs` bag or a `Lock.was`
(both typed `Any`, so the schema alone cannot catch this).

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]


# _autosummary/paces.pose.html.md

# paces.pose

The pointable `subject_locator`: person boxes from rtmlib pose keypoints.

ADR-0005 §3 shipped the `subject_locator=` seam with [`paces.derivation.full_frame()`](_autosummary/paces.derivation.html.md#paces.derivation.full_frame)
as its default — a real implementation whose honest answer is “no crop” — and pinned
the contract with fake locators. This module is the pointable replacement: probe the
excerpt window at ~5 fps, run RTMPose over each probed frame, and hand the core one
region list per instant, every person seen. It **observes only**; the core still owns
the one policy pipeline (union → percentile envelope → pad → aspect → clamp → one
static box per window), which is exactly where the POC measured that crops go wrong.

**Licence perimeter.** What this extra itself adds is permissive: rtmlib is
Apache-2.0 (a pure-Python wheel, no bundled binaries or weights) and onnxruntime is
MIT. Its detector is **YOLOX** (Megvii, Apache-2.0) — measured, not assumed: every
`Body` mode downloads a `yolox_*` checkpoint from download.openmmlab.com, and the
RTMDet code in rtmlib is not what `Body` uses. So the accurate claim is *not* “no
YOLO” (the issue and ADR-0005 §3 say RTMDet; that is wrong) but the one that actually
carries the licence: no **ultralytics**, whose YOLOv5/v8/v11 are AGPL-3.0 and whose §13
network clause reaches users you serve rather than only people you hand a copy to. What
is barred is that distribution, not the word YOLO.
`tests/test_pose.py` guards that perimeter as the packaging fact it is. kodokan’s
`pose`/`track` split is the fleet’s worked example of the same quarantine.

**The closure is NOT uniformly permissive, and the wheel’s own notice file will not
tell you so.** opencv — which rtmlib pulls, and which `[media]`’s mixing already
declares — bundles FFmpeg whose licence tier is **platform-dependent** and must be
read off the binary, because `LICENSE-3RD-PARTY.txt` never mentions x264 on any
platform. Measured per wheel (see the PR for #15 for the commands):

- manylinux (what CI installs) and Windows: no x264/x265, no `--enable-gpl`;
  `libavutil license: LGPL version 2.1 or later`.
- macOS, **both** arm64 and x86_64: `--enable-gpl --enable-version3
  --enable-libx264 --enable-libx265`, libx264/libx265 shipped;
  `libavutil license: GPL version 3 or later`.

That tier already arrives with `[media]`. `[pose]` does not raise it — but it is
not free of it either: rtmlib requires opencv-python *and* opencv-contrib-python,
both unpinned, so installing it adds a second wheel carrying its own copy of those
same binaries (issue #20).

**Nothing here is imported until it is used.** `import paces` never touches this
module, and importing *this* module never touches rtmlib: every rtmlib access goes
through `_import_body()` or `_rtmlib_version()`, both of which raise an
`ImportError` naming the extra. Model weights download on first inference, so CI
covers the seam’s contract through fake locators and never runs a model.

Usage — the shell, then the library:

```default
paces derive doc.json --media routine.mp4 --subject-locator paces.pose:rtmlib_pose

from paces.derivation import derive_document
from paces.pose import RtmlibPoseLocator, rtmlib_pose

derive_document(doc, media=..., doc_path=..., subject_locator=rtmlib_pose)
derive_document(..., subject_locator=RtmlibPoseLocator(probe_fps=10.0))
```

### Module Attributes

| [`DFLT_PROBE_FPS`](_autosummary/paces.pose.html.md#paces.pose.DFLT_PROBE_FPS)           | Probe rate across an excerpt window, in samples per second — the POC's rate.                                                                              |
|---------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`DFLT_MODE`](_autosummary/paces.pose.html.md#paces.pose.DFLT_MODE)                | "lightweight" | "balanced" | "performance".                                                                                                               |
| [`DFLT_DEVICE`](_autosummary/paces.pose.html.md#paces.pose.DFLT_DEVICE)              | onnxruntime execution device.                                                                                                                             |
| [`DFLT_KEYPOINT_CONFIDENCE`](_autosummary/paces.pose.html.md#paces.pose.DFLT_KEYPOINT_CONFIDENCE) | A keypoint below this score is noise, not evidence, and never widens a box.                                                                               |
| [`DFLT_MIN_KEYPOINTS`](_autosummary/paces.pose.html.md#paces.pose.DFLT_MIN_KEYPOINTS)       | Fewer confident keypoints than this is not a person — it is a hallucinated limb or two, and boxing it would hand the core a region with no subject in it. |
| [`POSE_EXTRA`](_autosummary/paces.pose.html.md#paces.pose.POSE_EXTRA)               | The extra that carries this locator, and the stem of its recorded identity.                                                                               |
| [`TEST_MODELS_ENVVAR`](_autosummary/paces.pose.html.md#paces.pose.TEST_MODELS_ENVVAR)       | Opt-in for the real-model smoke test.                                                                                                                     |
| [`rtmlib_pose`](_autosummary/paces.pose.html.md#paces.pose.rtmlib_pose)              | no configuration, and the target a CLI `--subject-locator paces.pose:rtmlib_pose` reference resolves to.                                                  |

### Functions

| [`check_pose_requirements`](_autosummary/paces.pose.html.md#paces.pose.check_pose_requirements)()                       | Preflight for the `[pose]` extra, per channel and never silently.             |
|--------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------|
| [`person_boxes`](_autosummary/paces.pose.html.md#paces.pose.person_boxes)(keypoints, scores, \*, frame_size) | One box per person, spanning that person's *confident* keypoints.             |
| [`probe_times`](_autosummary/paces.pose.html.md#paces.pose.probe_times)(start_s, end_s, \*[, probe_fps])    | The instants to look at: ~\`\`probe_fps\`\` samples spread inside the window. |

### Classes

| [`RtmlibPoseLocator`](_autosummary/paces.pose.html.md#paces.pose.RtmlibPoseLocator)(\*[, probe_fps, mode, ...])   | The pointable `subject_locator`: rtmlib pose boxes over a probed window.   |
|--------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------|

### paces.pose.DFLT_DEVICE *= 'cpu'*

onnxruntime execution device. “cpu” is the portable answer and the only one
CI would ever have; “cuda”/”mps” are a caller’s choice, not a default.

### paces.pose.DFLT_KEYPOINT_CONFIDENCE *= 0.3*

A keypoint below this score is noise, not evidence, and never widens a box.
This threshold is load-bearing, not decorative: rtmlib’s `Body` is a
top-down pipeline, so it returns a full 17-keypoint person for a frame with
nobody in it at all. Measured on a blank frame (rtmlib 0.0.15, balanced):
one “person”, every score ~0.11-0.13. Without this filter the locator would
hand the core a confident box around nothing, every time.

### paces.pose.DFLT_MIN_KEYPOINTS *= 4*

Fewer confident keypoints than this is not a person — it is a hallucinated
limb or two, and boxing it would hand the core a region with no subject in
it. The second half of the same defence: a real detection clears 0.3 on far
more than four joints, while the blank-frame phantom above clears it on none.

### paces.pose.DFLT_MODE *= 'balanced'*

“lightweight” | “balanced” | “performance”.

* **Type:**
  rtmlib `Body` accuracy/latency trade-off

### paces.pose.DFLT_PROBE_FPS *= 5.0*

Probe rate across an excerpt window, in samples per second — the POC’s rate.
Excerpts are 2.5–6 s loops, so ~5 fps is 13–30 looks: enough for the 4/96
envelope to shrug off a stray frame, cheap enough to run on CPU.

### paces.pose.POSE_EXTRA *= 'pose'*

The extra that carries this locator, and the stem of its recorded identity.

### *class* paces.pose.RtmlibPoseLocator(`*`, probe_fps=5.0, mode='balanced', device='cpu', keypoint_confidence=0.3, min_keypoints=4, pose_estimator=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

The pointable `subject_locator`: rtmlib pose boxes over a probed window.

Callable per the ADR-0005 §3 contract — a [`LocateQuery`](_autosummary/paces.derivation.html.md#paces.derivation.LocateQuery)
in, a [`SubjectObservation`](_autosummary/paces.derivation.html.md#paces.derivation.SubjectObservation) out, or `None`, the
honest “no crop”, when the window showed nobody. It never resolves a box:
that is the core’s [`resolve_crop_box()`](_autosummary/paces.derivation.html.md#paces.derivation.resolve_crop_box).

`pose_estimator` is the seam inside the seam: any
`callable(frame) -> (keypoints, scores)`. The default is rtmlib’s `Body`
(YOLOX + RTMPose, COCO-17); the replacements are already pointable —
rtmlib’s `Wholebody`, `Hand` and `Animal` solutions have exactly this
shape, and the ADR’s “hands + workpiece for cooking” case is one of them.
Tests inject a fake through it, which is how the contract is exercised with
no weights downloaded and no network reached.

All fields are keyword-only, and the defaults are the shipped policy.

#### *property* locator_name *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)*

The policy identity the crop recipe records — **every** input that
can move a box, not just the model version.

`derive` reuses a stored box when this name and the core’s params
still match (ADR-0005 §3), so anything left out of it silently reuses a
box that something else measured. That is the whole point of the
fingerprint, so the probe rate and both keypoint thresholds are in it
alongside the model:

```default
rtmlib-pose@0.0.16;mode=balanced;fps=5;conf=0.3;minkp=4
```

An injected `pose_estimator` names *itself* — claiming rtmlib’s
version for a box rtmlib did not measure would be exactly the false
identity this exists to prevent — and drops `mode`, which is a
`Body` argument and means nothing to another estimator:

```default
rtmlib-pose@custom:mypkg.my_estimator;fps=5;conf=0.3;minkp=4
```

`device` is deliberately absent: it selects an execution provider,
not a policy, and putting it in would re-locate every box on a machine
change — a false honesty flag, which this codebase treats as the
failure mode it is.

### paces.pose.TEST_MODELS_ENVVAR *= 'PACES_TEST_MODELS'*

Opt-in for the real-model smoke test. Unset (CI, always) = no weights, no
inference — the contract is covered by fake locators instead.

### paces.pose.check_pose_requirements()

Preflight for the `[pose]` extra, per channel and never silently.

- `rtmlib` / `onnxruntime` — the locator and its inference backend.
- `cv2_providers` — rtmlib declares BOTH `opencv-python` and
  `opencv-contrib-python`, while the fleet standardises on the contrib
  superset (mixing’s single cv2 provider). An install can therefore end up
  with two distributions owning one `cv2` package. Reported, not fatal:
  it works until one of them is uninstalled, and a reader deserves to know
  — and, since neither package’s uninstall is safe once both are present
  (each claims files the other also claims), the note names the repair
  command rather than only the collision. See README’s “Auto-crop” section
  for the install recipe that avoids the pair in the first place
  (issue #20).

Downloads nothing: weights arrive on first inference, not on this check.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### paces.pose.person_boxes(keypoints, scores, `*`, frame_size, keypoint_confidence=0.3, min_keypoints=4)

One box per person, spanning that person’s *confident* keypoints.

`keypoints` is `(n_persons, n_keypoints, 2)` and `scores` is
`(n_persons, n_keypoints)` — rtmlib’s output shape, read here as plain
nested sequences, so this stays a pure function and numpy remains the
extra’s business rather than this module’s. A person carrying fewer than
`min_keypoints` confident points is dropped rather than boxed from noise;
boxes are clamped into the frame, and a degenerate one is dropped too.
Zero detections is `()` — evidence that nobody was there, not an error.

Order is rtmlib’s and means nothing: the seam is a *set* of regions per
instant (the core unions them), so no person-identity claim is made here.

```pycon
>>> person_boxes(
...     [[(10, 20), (30, 60)]], [(0.9, 0.9)],
...     frame_size=(100, 100), min_keypoints=2,
... )
((10, 20, 20, 40),)
```

* **Return type:**
  [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`int`](https://docs.python.org/3/builtins/functions.html#int), [`int`](https://docs.python.org/3/builtins/functions.html#int), [`int`](https://docs.python.org/3/builtins/functions.html#int), [`int`](https://docs.python.org/3/builtins/functions.html#int)], [`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis)]

### paces.pose.probe_times(start_s, end_s, `*`, probe_fps=5.0)

The instants to look at: ~\`\`probe_fps\`\` samples spread inside the window.

Samples sit at the midpoints of `n` equal slices, so each one is strictly
inside `[start_s, end_s)` — a probe on the closing edge would read the
next shot — and a window shorter than one probe interval still gets exactly
one look, at its middle.

```pycon
>>> tuple(round(t, 3) for t in probe_times(0.0, 1.0, probe_fps=5.0))
(0.1, 0.3, 0.5, 0.7, 0.9)
>>> tuple(round(t, 3) for t in probe_times(10.0, 10.05))
(10.025,)
```

* **Return type:**
  [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`float`](https://docs.python.org/3/builtins/functions.html#float), [`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis)]

### paces.pose.rtmlib_pose *= RtmlibPoseLocator(probe_fps=5.0, mode='balanced', device='cpu', keypoint_confidence=0.3, min_keypoints=4, pose_estimator=None)*

no configuration, and the target a CLI
`--subject-locator paces.pose:rtmlib_pose` reference resolves to.

* **Type:**
  The ready-made locator
* **Return type:**
  [*SubjectObservation*](_autosummary/paces.html.md#paces.SubjectObservation) | *None*


# _autosummary/paces.projection.html.md

# paces.projection

The projection from analysis result to document: `to_document`.

A `Segmentation` is the *analysis result*; a
[`StepDocument`](_autosummary/paces.model.html.md#paces.model.StepDocument) is the *artifact* — committed, hand-edited,
rendered. Keeping them separate (one function between) is what lets the
segmenter re-run without touching hand-edited captions
(`docs/alignment/07 §9.1` decision 6).

### Module Attributes

| [`DECIMAL_PLACES`](_autosummary/paces.projection.html.md#paces.projection.DECIMAL_PLACES)   | Decimal places kept when converting computed seconds to wire decimals — matches the POC's 0.1 s working resolution with headroom.   |
|-------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------------------|

### Functions

| [`to_document`](_autosummary/paces.projection.html.md#paces.projection.to_document)(seg, \*[, doc_id, title, source, ...])   | Project a segmentation into a fresh step document.   |
|-------------------------------------------------------------------------------------------------------|------------------------------------------------------|

### paces.projection.DECIMAL_PLACES *= 3*

Decimal places kept when converting computed seconds to wire decimals —
matches the POC’s 0.1 s working resolution with headroom.

### paces.projection.to_document(seg, `*`, doc_id='guide', title='', source=None, domain='generic', lang='en')

Project a segmentation into a fresh step document.

*source* is the media the spans refer into: a URI string, a
[`Source`](_autosummary/paces.model.html.md#paces.model.Source), or a mapping. Hand edits belong on the
returned document, never back on the segmentation.

* **Return type:**
  [`StepDocument`](_autosummary/paces.model.html.md#paces.model.StepDocument)


# _autosummary/paces.render.html.md

# paces.render

Render a [`StepDocument`](_autosummary/paces.model.html.md#paces.model.StepDocument) into learning material.

The renderer depends on the document and [`resolve()`](_autosummary/paces.model.html.md#paces.model.resolve) — never
on the analyser. v1 ships one renderer: a self-contained HTML practice page
(steps, counts, captions, deep links into the sources, and — when the document
has a metric grid — a count-along transport that paces you through the
routine, which is the behaviour the package is named after).

### Module Attributes

| [`ROLE_LABELS`](_autosummary/paces.render.html.md#paces.render.ROLE_LABELS)   | Span roles shown as deep links, in display order.   |
|----------------------------------------------------------------|-----------------------------------------------------|

### Functions

| [`render_html`](_autosummary/paces.render.html.md#paces.render.render_html)(doc)   | The practice page: steps, counts, deep links, captions, and (with a grid) the count-along transport.   |
|---------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------|

### paces.render.ROLE_LABELS *= {'closeup': 'close-up', 'instruction': 'breakdown', 'performance': 'run-through'}*

Span roles shown as deep links, in display order.

### paces.render.render_html(doc)

The practice page: steps, counts, deep links, captions, and (with a
grid) the count-along transport. Self-contained; media-free by design —
derived clips arrive via `ArtifactRef` when the media layer exists.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)


# _autosummary/paces.render_card.html.md

# paces.render_card

The card renderer: one routine on a printable card, as HTML or PDF.

`render_card(doc)` returns a self-contained, print-styled HTML page: the
title, what you need, the structure with counts, and a row per step with its
poster, description, cues and cautions. It fits one or two sheets, A4 or
Letter (`@page` carries the paper size), and uses plain tables and no script
so even an old print engine lays it out. Posters are embedded as data URIs
when `media_from` is given, so the card is one file.

`write_card_pdf` turns that page into a PDF through the fleet’s converter,
`pdfdol`, an optional extra (`paces[pdf]`): the model and every renderer
stay pydantic-only (ADR-0004), and importing this module imports nothing
heavy. Without the extra, asking for a PDF says exactly what to install.

The card reads the document and one strings table; it never depends on the
analyser. “What you need” is the document’s `resources` and “Notes” its
`notes`; a cue’s `label` is printed beside it.

### Module Attributes

| [`MAX_EMBED_BYTES`](_autosummary/paces.render_card.html.md#paces.render_card.MAX_EMBED_BYTES)   | Posters bigger than this are not embedded (a card is a printout).   |
|--------------------------------------------------------------------|---------------------------------------------------------------------|
| [`PIC_MM`](_autosummary/paces.render_card.html.md#paces.render_card.PIC_MM)            | Width of one picture on the card, in mm.                            |
| [`PIC_H_MM`](_autosummary/paces.render_card.html.md#paces.render_card.PIC_H_MM)          | Height of the picture block, in mm.                                 |
| [`MAX_PICTURES`](_autosummary/paces.render_card.html.md#paces.render_card.MAX_PICTURES)      | the start and end of the main variant.                              |

### Functions

| [`group_cues`](_autosummary/paces.render_card.html.md#paces.render_card.group_cues)(cues, strings)                         | Cues grouped by kind, in reading order: the `kind_first` kinds (set-up), then the cautions, then every other kind in first-seen order.   |
|----------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------------------------------------|
| [`render_card`](_autosummary/paces.render_card.html.md#paces.render_card.render_card)(doc, \*[, paper, media_from, ...])    | The print-styled card page for `doc` (self-contained HTML).                                                                              |
| [`write_card_pdf`](_autosummary/paces.render_card.html.md#paces.render_card.write_card_pdf)(page, output, \*[, paper, engine]) | Convert a card page to a PDF at `output` through `pdfdol`.                                                                               |

### paces.render_card.MAX_EMBED_BYTES *= 400000*

Posters bigger than this are not embedded (a card is a printout).

### paces.render_card.MAX_PICTURES *= 2*

the start and end of the
main variant. Alternatives do not belong on a printed card.

* **Type:**
  A step’s picture block holds at most this many pictures

### paces.render_card.PIC_H_MM *= 26*

Height of the picture block, in mm. Pictures are fitted inside it (contain).

### paces.render_card.PIC_MM *= 21*

Width of one picture on the card, in mm.

### paces.render_card.group_cues(cues, strings)

Cues grouped by kind, in reading order: the `kind_first` kinds (set-up),
then the cautions, then every other kind in first-seen order.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)]]

### paces.render_card.render_card(doc, `*`, paper='a4', media_from=None, media_root=None, strings=None)

The print-styled card page for `doc` (self-contained HTML).

`paper` is `"a4"` or `"letter"`. `media_from` is the folder the
document’s relative poster uris are relative to; posters found there are
embedded. `strings` overrides entries of the default strings table.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### paces.render_card.write_card_pdf(page, output, `*`, paper='a4', engine=None)

Convert a card page to a PDF at `output` through `pdfdol`.

`engine=None` is pdfdol’s default (wkhtmltopdf); `engine="chromium"`
prints with headless Chromium (needs `pdfdol[chromium]`). Raises
`RuntimeError` naming exactly what to install when something is missing.

* **Return type:**
  [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)


# _autosummary/paces.render_flow.html.md

# paces.render_flow

The flow renderer: a static step-through player for any document.

`render_flow(doc, "out/")` writes a folder: the player (HTML, CSS and vanilla
JS shipped as package data under `paces/data/flow/`, no build step),
`document.json` (the document, loaded by the player at run time),
`strings.json` (every word the player says that the document does not), a
`data.js` copy of both for a folder opened straight from disk, and the media
the document’s artifacts point at. A second routine is a different
`document.json` and nothing else.

Like [`paces.render`](_autosummary/paces.render.html.md#module-paces.render), this depends on the document only, never on the
analyser, and on pydantic alone (ADR-0004): the player’s files are copied, not
generated.

### Module Attributes

| [`COMPANIONS_FILE`](_autosummary/paces.render_flow.html.md#paces.render_flow.COMPANIONS_FILE)   | The player's own files, copied verbatim from package data.   |
|--------------------------------------------------------------------|--------------------------------------------------------------|

### Functions

| [`default_strings`](_autosummary/paces.render_flow.html.md#paces.render_flow.default_strings)()                       | The player's one strings table, as shipped (English).              |
|------------------------------------------------------------------------------------------|--------------------------------------------------------------------|
| [`render_flow`](_autosummary/paces.render_flow.html.md#paces.render_flow.render_flow)(doc, output_dir, \*[, ...]) | Write the player folder for `doc` into `output_dir` and return it. |

### paces.render_flow.COMPANIONS_FILE *= 'companions.json'*

The player’s own files, copied verbatim from package data.

### paces.render_flow.default_strings()

The player’s one strings table, as shipped (English).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### paces.render_flow.render_flow(doc, output_dir, `*`, media_from=None, media_root=None, strings=None, voice=None, companions=None)

Write the player folder for `doc` into `output_dir` and return it.

`media_from` is the folder the document’s relative artifact uris are
relative to (usually the document’s own folder). Files are read only within
`media_root` (default `media_from`; widen it for media that lives beside
the document) and are copied to their path relative to that root, which is
where the shipped `document.json` points. `strings` overrides entries of the
default strings table (a translation, a different word for “Start”).
`voice` makes the player speak: `True` (or a mapping of
[`paces.voice.synthesize()`](_autosummary/paces.voice.html.md#paces.voice.synthesize) options: `backend`, `voice`, `speed`,
`tts`) generates the audio now, into `output_dir/voice/`, with free
local voices; the player then offers three switches (counts, names, cues).
`companions` names scripts (urls, absolute or relative to the folder) the
page loads after the player starts, to register a pace source or add
switches (`docs/flow-player/HOSTS.md`); none, and nothing extra is requested.
Warns, naming them, about artifacts whose files could not be found.

* **Return type:**
  [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)


# _autosummary/paces.schema.html.md

# paces.schema

The JSON Schema of a [`StepDocument`](_autosummary/paces.model.html.md#paces.model.StepDocument), for other languages.

A TypeScript form, a validator in another service or an agent checking a
document before it renders all need the wire shape without importing pydantic.
The schema is derived from the model (never hand-written), committed as package
data, and a test fails when the two drift; `paces schema` writes it.

Synthetic pass/fail fixture documents ship beside it, so another implementation
can test against the same files.

```pycon
>>> step_document_schema()["title"]
'StepDocument'
```

### Module Attributes

| [`JSON_SCHEMA_DRAFT`](_autosummary/paces.schema.html.md#paces.schema.JSON_SCHEMA_DRAFT)   | The draft the schema is written in (it uses `prefixItems`).                                                     |
|----------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------|
| [`SCHEMA_ID`](_autosummary/paces.schema.html.md#paces.schema.SCHEMA_ID)           | every version keeps the host the first one was published under, so that no schema version ever goes by two ids. |

### Functions

| [`dumps_schema`](_autosummary/paces.schema.html.md#paces.schema.dumps_schema)([schema])   | The canonical text of the schema file: 2-space indent, trailing newline.                                                          |
|---------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------------|
| [`fixture_paths`](_autosummary/paces.schema.html.md#paces.schema.fixture_paths)(kind)      | The shipped fixture documents.                                                                                                    |
| [`packaged_schema_text`](_autosummary/paces.schema.html.md#paces.schema.packaged_schema_text)()   | The committed copy of the schema that ships with the package.                                                                     |
| [`step_document_schema`](_autosummary/paces.schema.html.md#paces.schema.step_document_schema)()   | The JSON Schema of the document's wire form (camelCase keys; optional fields carry no `default: null`, they are simply optional). |

### paces.schema.JSON_SCHEMA_DRAFT *= 'https://json-schema.org/draft/2020-12/schema'*

The draft the schema is written in (it uses `prefixItems`).

### paces.schema.SCHEMA_ID *= 'https://thorwhalen.github.io/paces/schema/0.3.0/step-document.json'*

every version keeps the host the first one was
published under, so that no schema version ever goes by two ids.

* **Type:**
  An identifier, not a link

### paces.schema.dumps_schema(schema=None)

The canonical text of the schema file: 2-space indent, trailing newline.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### paces.schema.fixture_paths(kind)

The shipped fixture documents.

`"pass"` validate; `"fail"` are rejected by the JSON Schema itself (and
by pydantic); `"fail-python"` break rules a JSON Schema cannot express
(a positive tempo, an ISO lock time), so only the Python model rejects them.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)]

### paces.schema.packaged_schema_text()

The committed copy of the schema that ships with the package.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### paces.schema.step_document_schema()

The JSON Schema of the document’s wire form (camelCase keys; optional
fields carry no `default: null`, they are simply optional).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)


# _autosummary/paces.segmentation.html.md

# paces.segmentation

What a segmenter returns: [`Segmentation`](_autosummary/paces.segmentation.html.md#paces.segmentation.Segmentation), its [`SegStep`](_autosummary/paces.segmentation.html.md#paces.segmentation.SegStep) records and
the `Span` they cover — the analysis-result types, with nothing else.

They live apart from [`paces.segmenters`](_autosummary/paces.segmenters.html.md#module-paces.segmenters) (the registry and the
`segment()` facade) so a module that only consumes or reshapes a result —
[`paces.corrections`](_autosummary/paces.corrections.html.md#module-paces.corrections), [`paces.projection`](_autosummary/paces.projection.html.md#module-paces.projection), [`paces.ask`](_autosummary/paces.ask.html.md#module-paces.ask), the
evidence layer — depends on the types and not on the facade, and the facade
can import those modules without a cycle. [`paces.segmenters`](_autosummary/paces.segmenters.html.md#module-paces.segmenters) re-exports
every name here, so `from paces.segmenters import Segmentation` keeps
working.

### Module Attributes

| [`TIME_PLACES`](_autosummary/paces.segmentation.html.md#paces.segmentation.TIME_PLACES)   | milliseconds, the wire's resolution.   |
|----------------------------------------------------------------|----------------------------------------|

### Functions

| [`edges`](_autosummary/paces.segmentation.html.md#paces.segmentation.edges)(steps)                                  | Every span start and end of `steps` (top level).                                                                                                                                                                        |
|------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`inconsistencies`](_autosummary/paces.segmentation.html.md#paces.segmentation.inconsistencies)(seg, \*[, max_overlap_flags]) | What no segmentation may contain, as `inconsistent:` flags — never repaired, never raised: empty spans, spans of different steps that overlap, children outside their parent, and step edges missing from `boundaries`. |
| [`overlaps`](_autosummary/paces.segmentation.html.md#paces.segmentation.overlaps)(a, b)                                | True when the two spans share a positive length of time.                                                                                                                                                                |
| [`time_str`](_autosummary/paces.segmentation.html.md#paces.segmentation.time_str)(t)                                   | A time as paces' millisecond wire decimal — the one formatter every time producer shares (the ask page's `timeStr` mirrors it).                                                                                         |

### Classes

| [`SegStep`](_autosummary/paces.segmentation.html.md#paces.segmentation.SegStep)(\*, id[, name, spans, confidence, ...])   | One named piece of the media, as an analysis result.   |
|----------------------------------------------------------------------------------------------------|--------------------------------------------------------|
| [`Segmentation`](_autosummary/paces.segmentation.html.md#paces.segmentation.Segmentation)(\*[, steps, boundaries, unit, ...])  | What every segmenter returns.                          |

### *class* paces.segmentation.SegStep(`*`, id, name='', spans=(), confidence=0.0, children=(), source='', evidence=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One named piece of the media, as an analysis result.

`name=''` means “found, not named” — a VALID state, not an error.
`spans` is a tuple because a step legitimately appears in several places
(run-through AND breakdown).

### *class* paces.segmentation.Segmentation(`*`, steps=(), boundaries=(), unit='seconds', grid=None, confidence=0.0, method='', flags=(), elapsed_s=0.0, spent_usd=0.0)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

What every segmenter returns. Reviewable, re-runnable, arguable.

`boundaries` is separate from `steps` and populated even when naming
failed: nine excellent unnamed cuts are a useful, honest result. `steps`
may be empty while `boundaries` is not.

### paces.segmentation.TIME_PLACES *= 3*

milliseconds, the wire’s
resolution. Corrections round to it at construction, so their wire round trip
is lossless (`decimal_str` writes exactly this many).

* **Type:**
  Decimal places every computed time keeps (spans, boundaries, corrections)

### paces.segmentation.edges(steps)

Every span start and end of `steps` (top level).

* **Return type:**
  [`set`](https://docs.python.org/3/builtins/stdtypes.html#set)[[`float`](https://docs.python.org/3/builtins/functions.html#float)]

### paces.segmentation.inconsistencies(seg, `*`, max_overlap_flags=20)

What no segmentation may contain, as `inconsistent:` flags — never
repaired, never raised: empty spans, spans of different steps that
overlap, children outside their parent, and step edges missing from
`boundaries`. [`paces.segmenters.segment()`](_autosummary/paces.segmenters.html.md#paces.segmenters.segment) runs it on every result,
whichever segmenter produced it and whether or not a correction log ran.

```pycon
>>> inconsistencies(Segmentation(
...     steps=(SegStep(id="a", spans=((0.0, 10.0),)),
...            SegStep(id="b", spans=((8.0, 20.0),))),
...     boundaries=(0.0, 10.0, 20.0)))
("inconsistent: steps 'a' and 'b' overlap (8–10)", 'inconsistent: step edges not in boundaries: 8')
```

* **Return type:**
  [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis)]

### paces.segmentation.overlaps(a, b)

True when the two spans share a positive length of time.

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### paces.segmentation.time_str(t)

A time as paces’ millisecond wire decimal — the one formatter every
time producer shares (the ask page’s `timeStr` mirrors it).

```pycon
>>> time_str(95.80000001), time_str(10.0625)  # exact binary ties round half-even
('95.8', '10.062')
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)


# _autosummary/paces.segmenters.html.md

# paces.segmenters

Segmentation is a seam, not a stage (ADR-0003).

`segment(media, ...)` takes media plus a `segmenter=`, and the segmenter
is where the variation lives. Segmenters are *registered* capabilities —
adding one is a new file with one `register(Capability(...))` call; nothing
existing is edited. The default is selected from what is present (the facts),
reported in `Segmentation.method`, and overridable by the one keyword.

A segmenter’s information can be intrinsic (features of the media), external
explicit (coordinates handed over), external derived (computed from the
surrounding annotations), or mixed — mixed being the normal case. v1 ships the
two maximally different ones so the seam is shaped by both rather than by one:

- `grid-placed` (external, derived — the que-calor shape): an ordered step
  list with domain durations, placed on the timeline by a metric grid.
- `explicit` (external, explicit — “ask the user”, first-class): boundaries
  or spans supplied directly, named when names were supplied, honestly unnamed
  when not.

Plus `chapters` (external, explicit): author-supplied chapter metadata — a
yt-dlp info dict or ffprobe’s `-show_chapters` output — is a complete named
segmentation for ~0 cost, and most tutorial content on the web carries it.

Plus `subtitle-cues` and `transcript-cues` (`paces/cues.py`): proposers
that read step markers (“now”, “next”, “step two”) out of timed text — uploader
subtitles or any transcript — and return low-confidence, honestly flagged
spans. Like `grid-measured` (`paces/measure.py`) they register when
`paces` is imported — the package `__init__` imports their module, so
`from paces.segmenters import segment` sees them too.

Plus `known-k` (`paces/known_k.py`, the `[cpd]` extra): media and the
step count the ask page asked for, cut by kernel change-point detection over
the audio. Whatever runs, an answered `k` the result disagrees with is
flagged `k-mismatch`.

Honesty rules (`docs/alignment/07 §9.5`): a segmenter may never return a
step count it has no evidence for. Four legitimate return states — confident /
found-unnamed / proposed-uncertain / refused — all expressed by the type, none
by an exception.

### Module Attributes

| [`UNIT_PLACES`](_autosummary/paces.segmenters.html.md#paces.segmenters.UNIT_PLACES)   | Places a unit offset (cumulative eights, reps…) is rounded to before it becomes seconds: far below any real duration, far above float noise.   |
|----------------------------------------------------------------|------------------------------------------------------------------------------------------------------------------------------------------------|

### Functions

| [`capabilities`](_autosummary/paces.segmenters.html.md#paces.segmenters.capabilities)()                                  | The registered capability catalog (read-only view).                                                                                                                                                                                          |
|--------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`check_step_durations`](_autosummary/paces.segmenters.html.md#paces.segmenters.check_step_durations)(rows, \*[, who])           | Raise `ValueError` unless every (nested) row has a positive, finite duration — the precondition for placing a step list on a grid.                                                                                                           |
| [`place_on_grid`](_autosummary/paces.segmenters.html.md#paces.segmenters.place_on_grid)(steps, grid)                      | Place an ordered step list on the timeline using a metric grid.                                                                                                                                                                              |
| [`register`](_autosummary/paces.segmenters.html.md#paces.segmenters.register)(capability)                            | Register a segmentation capability; returns it for assignment.                                                                                                                                                                               |
| [`segment`](_autosummary/paces.segmenters.html.md#paces.segmenters.segment)([media, segmenter, steps, ...])         | Cut *media* into named steps, using whatever else is present.                                                                                                                                                                                |
| [`steps_on_boundaries`](_autosummary/paces.segmenters.html.md#paces.segmenters.steps_on_boundaries)(boundaries, step_rows, ...) | `(steps, flags)` for the spans between `boundaries`: the names of `step_rows` zipped on when there is one per span, else honestly unnamed (`seg-1`, ...) and flagged `naming-abstained` or, when the count disagrees, `step-count-mismatch`. |
| [`unique_slug_ids`](_autosummary/paces.segmenters.html.md#paces.segmenters.unique_slug_ids)(names, \*[, fallback, taken])   | One unique, git-readable id per name; unnamed ones get `{fallback}-{i}`.                                                                                                                                                                     |

### Classes

| [`Capability`](_autosummary/paces.segmenters.html.md#paces.segmenters.Capability)(\*, name, gives, summary, target)   | What one method needs, gives, and costs.   |
|-------------------------------------------------------------------------------------------------|--------------------------------------------|

### *class* paces.segmenters.Capability(`*`, name, gives, summary, target, needs=frozenset({}), reads=frozenset({}), boosts=dict(), requires=(), licence='MIT', base=0.0, s_per_min=0.0, usd_per_hour=0.0, device='cpu', fixed_s=0.0, resolution_s=1.0, calibrated_on=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

What one method needs, gives, and costs. Selection reads ONLY this.

The record from `docs/alignment/06 §1.2`, reused unchanged so the
eventual planner and the segmenter registry share one declaration format.
`target` is a lazy `"module:func"` ref — listing a heavy capability
must not import its dependencies.

### paces.segmenters.UNIT_PLACES *= 9*

Places a unit offset (cumulative eights, reps…) is rounded to before it
becomes seconds: far below any real duration, far above float noise.

### paces.segmenters.capabilities()

The registered capability catalog (read-only view).

* **Return type:**
  [`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Capability`](_autosummary/paces.segmenters.html.md#paces.segmenters.Capability)]

### paces.segmenters.check_step_durations(rows, `*`, who='place_on_grid')

Raise `ValueError` unless every (nested) row has a positive, finite
duration — the precondition for placing a step list on a grid. `rows`
are normalised step rows (what [`segment()`](_autosummary/paces.segmenters.html.md#paces.segmenters.segment) hands a segmenter in
`inputs["steps"]`), not the raw forms [`segment()`](_autosummary/paces.segmenters.html.md#paces.segmenters.segment) accepts.

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

### paces.segmenters.place_on_grid(steps, grid)

Place an ordered step list on the timeline using a metric grid.

The que-calor shape: cumulative domain durations from the grid’s origin,
`span = origin + cumulative_units * seconds_per_unit`. Children subdivide
their parent’s span the same way. `steps` takes any form
[`segment()`](_autosummary/paces.segmenters.html.md#paces.segmenters.segment) takes (`(name, duration)` pairs, mappings with
`children`); every step needs a positive duration, and the grid a tempo
and an origin — anything missing or invalid is a `ValueError` naming it.

```pycon
>>> seg = place_on_grid([("a", 1), ("b", 2)],
...                     {"unit": "eight", "subdivisions": 8,
...                      "tempoBpm": "120", "origin": "1"})
>>> [s.spans for s in seg.steps], seg.boundaries
([((1.0, 5.0),), ((5.0, 13.0),)], (1.0, 5.0, 13.0))
```

* **Return type:**
  [`Segmentation`](_autosummary/paces.segmentation.html.md#paces.segmentation.Segmentation)

### paces.segmenters.register(capability)

Register a segmentation capability; returns it for assignment.

* **Return type:**
  [`Capability`](_autosummary/paces.segmenters.html.md#paces.segmenters.Capability)

### paces.segmenters.segment(media=None, `*`, segmenter=None, steps=None, boundaries=None, grid=None, metadata=None, transcript=None, k=None, corrections=None, media_key=None, catalog=None)

Cut *media* into named steps, using whatever else is present.

Returns a `Segmentation` ALWAYS. A segmenter that cannot name the
steps returns `boundaries` and `steps=()`; when nothing applies the
result is the refused state (`flags=('no-signal', 'try: ...')`), not an
exception.

The seam: `segmenter=None` selects from what is present; a name pins it.

`corrections` is a human’s correction log ([`paces.corrections`](_autosummary/paces.corrections.html.md#module-paces.corrections)):
constraints that survive re-runs. A segmenter that lists
`"corrections"` in `reads` receives the log and honours it itself;
for any other, the log is replayed over its result, and every correction
that could not be honoured is flagged, never dropped. `media_key` names
the rendering of *media* being cut: a correction made against another one
is held back from both paths and flagged `correction-stale` until
[`paces.corrections.migrate_corrections()`](_autosummary/paces.corrections.html.md#paces.corrections.migrate_corrections) moves it (paces#34).

```pycon
>>> seg = segment(boundaries=[0, 10, 20], steps=['intro', 'verse'])
>>> [(s.name, s.spans) for s in seg.steps]
[('intro', ((0.0, 10.0),)), ('verse', ((10.0, 20.0),))]
```

* **Return type:**
  [`Segmentation`](_autosummary/paces.segmentation.html.md#paces.segmentation.Segmentation)

### paces.segmenters.steps_on_boundaries(boundaries, step_rows, `*`, confidence, source)

`(steps, flags)` for the spans between `boundaries`: the names of
`step_rows` zipped on when there is one per span, else honestly unnamed
(`seg-1`, …) and flagged `naming-abstained` or, when the count
disagrees, `step-count-mismatch`. Never invented.

```pycon
>>> steps, flags = steps_on_boundaries([0, 5, 9], [], confidence=0.5, source="x")
>>> [s.id for s in steps], flags
(['seg-1', 'seg-2'], ('naming-abstained',))
```

* **Return type:**
  [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`SegStep`](_autosummary/paces.segmentation.html.md#paces.segmentation.SegStep), [`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis)], [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis)]]

### paces.segmenters.unique_slug_ids(names, `*`, fallback='step', taken=())

One unique, git-readable id per name; unnamed ones get `{fallback}-{i}`.

An id already in `taken` (or produced earlier in this call) gets a
`-2`, `-3`… suffix — the first one free. `taken` is only read.

```pycon
>>> unique_slug_ids(["Turn", "", "Turn"], fallback="cue")
['turn', 'cue-2', 'turn-2']
>>> unique_slug_ids(["Turn", "Turn", "Turn 2"])
['turn', 'turn-2', 'turn-2-2']
>>> unique_slug_ids(["Turn"], taken={"turn"})
['turn-2']
```

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]


# _autosummary/paces.timed_text.html.md

# paces.timed_text

Timed-text normalisation: any subtitle/transcript shape → `{start, end, text}` rows.

Depends on nothing else in `paces` — it is the input boundary of the cue
segmenters (`paces/cues.py`) and of `segment(transcript=...)`.

Accepted shapes:

- SRT or WebVTT *text* (VTT when it starts with `WEBVTT`, after any BOM or
  whitespace; hour fields optional) — parsed by the fleet’s `mixing.srt`,
  which is an optional dependency here: only text parsing needs it.
- a path (`str` or [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)) to an `.srt`/`.vtt` file;
- cue mappings `{start, end, text}` or `(start, end, text)` triples (the
  shape `paces.evidence` takes for transcripts);
- a Whisper result `{"segments": [{start, end, text}, ...]}`.

Simple markup (`<i>..</i>`, VTT `<c>` and inline timestamp tags, ASS
overrides like `{\an8}`) is stripped from cue text.

### Functions

| [`normalize_timed_text`](_autosummary/paces.timed_text.html.md#paces.timed_text.normalize_timed_text)(source)   | Uniform, sorted `{start, end, text}` rows from any accepted timed text.   |
|---------------------------------------------------------------------------------|---------------------------------------------------------------------------|

### paces.timed_text.normalize_timed_text(source)

Uniform, sorted `{start, end, text}` rows from any accepted timed text.

```pycon
>>> normalize_timed_text([(1, 3, "<i>Now</i> we turn")])
[{'start': 1.0, 'end': 3.0, 'text': 'Now we turn'}]
>>> normalize_timed_text({"segments": [{"start": 0, "end": 2, "text": " Hi"}]})
[{'start': 0.0, 'end': 2.0, 'text': 'Hi'}]
>>> normalize_timed_text(None)
[]
```

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)]


# _autosummary/paces.tools.html.md

# paces.tools

Agent-callable tool surface over `paces` — plain functions with JSON-able
arguments returning JSON-ready values, deliberately CLI/MCP/HTTP-agnostic.

This module is the SSOT for “what paces can do”: every surface (the `cw`
CLI in `__main__.py` today; `py2mcp`/`qh` wrappers tomorrow) dispatches
over `_dispatch_funcs` and nothing else. Arguments that carry structure
(steps, grids, documents) accept a Python object, a JSON string, or a path to
a JSON file, so the same function serves the library, the shell, and an agent.

### Functions

| [`ask`](_autosummary/paces.tools.html.md#paces.tools.ask)(segmentation, \*[, media, title, author, ...])   | Write the page a human answers a segmentation on (the ask segmenter).                                        |
|-------------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------|
| [`derive`](_autosummary/paces.tools.html.md#paces.tools.derive)(document, \*, media[, output, ...])           | Derive real media (clip + gif + poster) for every excerpt-bearing span and write the refs into the document. |
| [`edit`](_autosummary/paces.tools.html.md#paces.tools.edit)(document, edits, \*, by[, reason, output])      | Apply typed patches to a document; every edit writes a Lock.                                                 |
| [`list_segmenters`](_autosummary/paces.tools.html.md#paces.tools.list_segmenters)()                                    | The registered segmentation capabilities: name → what it needs/gives.                                        |
| [`measure_grid`](_autosummary/paces.tools.html.md#paces.tools.measure_grid)(media, \*[, unit, subdivisions, ...])   | Measure a metric grid (tempo, macro-structure, estimated origin) from a local media file.                    |
| [`merge`](_autosummary/paces.tools.html.md#paces.tools.merge)(committed, fresh, \*[, output])                | Merge a fresh analysis projection against the committed document.                                            |
| [`render`](_autosummary/paces.tools.html.md#paces.tools.render)(document, \*[, output, renderer, ...])        | Render a step document into learning material.                                                               |
| [`resolve`](_autosummary/paces.tools.html.md#paces.tools.resolve)(document)                                    | Compute absolute offsets and wall-clock times for a document's steps.                                        |
| [`schema`](_autosummary/paces.tools.html.md#paces.tools.schema)(\*[, output])                                 | The JSON Schema of a step document (for other languages and agents).                                         |
| [`segment`](_autosummary/paces.tools.html.md#paces.tools.segment)([media, steps, boundaries, grid, ...])       | Cut media into steps using whatever else is present (ADR-0003).                                              |
| [`suggest_excerpts`](_autosummary/paces.tools.html.md#paces.tools.suggest_excerpts)(document, \*[, units, role, ...])   | Mark each step's loopable sub-window (the `excerpt` derive cuts).                                            |
| [`to_document`](_autosummary/paces.tools.html.md#paces.tools.to_document)(segmentation, \*[, doc_id, ...])         | Project a segmentation into a step document (the committed artifact).                                        |
| [`validate`](_autosummary/paces.tools.html.md#paces.tools.validate)(document)                                   | Schema + semantic check of a step document; returns `{"issues": [...]}`.                                     |

### paces.tools.ask(segmentation, `*`, media=None, title='', author='', output=None)

Write the page a human answers a segmentation on (the ask segmenter).

It asks how many steps there are (the machine’s guess pre-filled), lets
them tap along with the media to add cuts, strike wrong cuts and mark
steps that are not in the media, and exports `answers.json` for
`segment --answers`. `media` is what the page plays (a path relative
to the page, or a URL); without it the human opens the file on their
device. Returns the output path when `output=` is given, otherwise the
page itself.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### paces.tools.derive(document, `*`, media, output=None, subject_locator=None, roles='clip,gif,poster', aspect=None, pad=None)

Derive real media (clip + gif + poster) for every excerpt-bearing
span and write the refs into the document. Needs the [media] extra.

`document` must be a *path* here (the anchor for the `media/` dir
and the crop-recipes sidecar — ADR-0005 §1); library callers with an
in-memory document use [`paces.derivation.derive_document()`](_autosummary/paces.derivation.html.md#paces.derivation.derive_document) with an
explicit store. `media` is one local file, or `{"<source-id>":
"<path>"}` when several sources carry excerpts. `subject_locator` is
a lazy `"module:attr"` ref to an ADR-0005 §3 locator; the default is
no crop, and `paces.pose:rtmlib_pose` is the shipped pointable one
(rtmlib pose boxes, `pip install paces[pose]`). The updated document is written back to `output` (default:
the document path itself — derive’s media side effects and the refs
pointing at them must not go out of sync); the returned payload carries
`flags` — read them, they are the honesty report.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### paces.tools.edit(document, edits, `*`, by, reason=None, output=None)

Apply typed patches to a document; every edit writes a Lock.

`edits` is a list of `{"op": "set", "path": "/steps/b4/name",
"value": ...}` (JSON value, string, or file path). `by` identifies the
editor (“user:thor”, “agent:<model>”). Locked paths survive
regeneration (see `merge`).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### paces.tools.list_segmenters()

The registered segmentation capabilities: name → what it needs/gives.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### paces.tools.measure_grid(media, `*`, unit='eight', subdivisions=8, total_units=None, output=None)

Measure a metric grid (tempo, macro-structure, estimated origin) from
a local media file. Needs the [audio] extra.

Returns `{"grid", "confidence", "flags", "evidence"}` — origin is an
estimate (first beat of the music region) and the flags say so; override
with an explicit `grid=` on `segment` when it is wrong.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### paces.tools.merge(committed, fresh, `*`, output=None)

Merge a fresh analysis projection against the committed document.

Locked paths keep the committed value; everything else takes the fresh
value; protected committed-only steps survive. This is how re-running
analysis never eats a hand edit.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### paces.tools.render(document, `*`, output=None, renderer='html', paper=None, media_from=None, media_root=None, strings=None, voice=None, pdf_engine=None)

Render a step document into learning material.

`renderer='html'` produces the self-contained practice page.
`renderer='flow'` produces a folder: a static step-through player (manual
and timed), `document.json` and the document’s media; it needs
`output=` (the folder). `renderer='card'` produces a printable card
(one or two sheets): HTML, or a PDF when `output` ends in `.pdf` and
the `paces[pdf]` extra is installed; `paper` is `'a4'` (default) or
`'letter'`. Returns the output path when `output=` is given, otherwise
the rendered text itself.

`pdf_engine` (card, PDF output only) picks the print engine: the default
is pdfdol’s (wkhtmltopdf, whose upstream is archived); `'chromium'` is the
maintained one (extra `pdfdol[chromium]` and `playwright install chromium`).

`strings` overrides entries of the renderer’s strings table (a JSON object
or a path to one; flow and card): a translation, or “stations” for “steps”.

`voice` (flow only) makes the player speak its counts, names and cues:
`true` or a backend name (`kokoro`, `say`), or a JSON object of
options (`backend`, `voice`, `speed`). The audio is generated into
the output folder with free local voices (extra `paces[voice]`).

`media_from` is the folder the document’s relative artifact uris are
relative to (default: the document’s own folder), and `media_root` the
boundary media may be read from (default: `media_from`): widen it when the
media lives beside the document (`../media/a.mp4`). Both apply to `flow`
and `card`.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### paces.tools.resolve(document)

Compute absolute offsets and wall-clock times for a document’s steps.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### paces.tools.schema(`*`, output=None)

The JSON Schema of a step document (for other languages and agents).

Returns the schema text; with `output=` also writes it to that path and
returns the path. The same text is committed as package data and checked
against the model by the test suite.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### paces.tools.segment(media=None, `*`, steps=None, boundaries=None, grid=None, metadata=None, transcript=None, segmenter=None, k=None, corrections=None, rendering=None, answers=None, output=None)

Cut media into steps using whatever else is present (ADR-0003).

`steps`, `boundaries`, `grid` and `metadata` accept JSON values,
JSON strings, or paths to JSON files — `metadata` notably takes a
yt-dlp `.info.json` (its `chapters` become a named segmentation) or
`{"subtitles": <SRT text | .srt/.vtt path | cue list>}`. `transcript`
is timed text — SRT text, an `.srt`/`.vtt` path, or JSON cues
`[{"start", "end", "text"}]` — read for step markers (“now”, “next”).
`corrections` is a human’s correction log — a JSON list of
`{"verb": "split"|"merge"|"pin"|"forbid"|"absent", "anchorT": "95.8", ...}`
(inline, or a path) — replayed as constraints; any it could not honour
is reported in `flags`. `rendering` is the media key of the rendering
being cut (the `mediaKey` a correction records): a correction made
against another one is skipped and flagged `correction-stale`. (It is
not named after the media key because argparse would then take the media
option’s spelling as an abbreviation of it.) `answers` is the JSON the `ask` page exports
(inline, or a path): its step count fills `k` unless `k` is given, its
boundaries (tapped on a page that had no cuts to correct) fill
`boundaries` unless it is given, and its corrections run after
`corrections`. Returns the segmentation as a JSON-ready dict (also written to
`output=` when given) — honest about naming
(`flags: ['naming-abstained']`) and about refusal
(`flags: ['no-signal', 'try: ...']`); never a fabricated step list.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### paces.tools.suggest_excerpts(document, `*`, units=None, role='performance', overwrite=False, output=None)

Mark each step’s loopable sub-window (the `excerpt` derive cuts).

v1 heuristic (issue #3): the excerpt is the span’s whole grid window;
`units=N` takes the first N metric units instead. Never overwrites an
existing excerpt unless `overwrite` (and never a locked one). Returns
`{"document", "flags", "suggested"}`; writes to `output=` when given.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### paces.tools.to_document(segmentation, `*`, doc_id='guide', title='', source=None, domain='generic', lang='en', output=None)

Project a segmentation into a step document (the committed artifact).

`source` is the media URI the spans refer into. With `output=`, the
canonical wire form is also written to that path.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### paces.tools.validate(document)

Schema + semantic check of a step document; returns `{"issues": [...]}`.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)


# _autosummary/paces.voice.html.md

# paces.voice

Eyes-free voice for the flow player: what to say, and the audio for it.

A step document can be followed without looking at the screen when the player
speaks three things: the **counts** (numbers), the **names** (steps, rounds) and
the **cues** (the how-to-do-it-well text). The audio is generated when the
player folder is rendered, never at play time, and lives only in that folder
(`voice/` plus `voice/manifest.json`): it is routine data, not package data.

Two halves, so each can be used alone:

- [`voice_plan()`](_autosummary/paces.voice.html.md#paces.voice.voice_plan) is pure: the utterances (id, layer, text) a document needs.
  The ids are the ones `flow-voice.js` looks up, so the two files must agree.
- [`synthesize()`](_autosummary/paces.voice.html.md#paces.voice.synthesize) turns a plan into audio files and the manifest the player
  reads (each clip’s file and *measured* length; the player schedules from those
  lengths so voices never overlap).

Text to speech costs nothing by default: the fleet’s speech facade `voxy` with
its local `kokoro` voices, or the operating system’s own voice (`say`). A
paid service is reachable only by naming it in `backend=` (the premium tier,
`backend="elevenlabs"`): its audio is prepared once and kept as voxy *takes*
(`voxy.Takes`, a store shared by every document), so a line any routine has
already said in that voice is reused, never paid for twice, and
[`pending_characters()`](_autosummary/paces.voice.html.md#paces.voice.pending_characters) says what a render would bill before it runs. `voxy` is an
optional extra (`paces[voice]`) and imported only when audio is made;
`tts=` injects any `(text, path) -> None` writer, which is how the tests run
with no speech engine.

### Module Attributes

| [`AUTO_BACKENDS`](_autosummary/paces.voice.html.md#paces.voice.AUTO_BACKENDS)     | both are free and local.                                                                                                          |
|--------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------------|
| [`DEFAULT_VOICES`](_autosummary/paces.voice.html.md#paces.voice.DEFAULT_VOICES)    | Default voice per backend, for English documents; pass `voice=` for another language.                                             |
| [`PREPARED_BACKENDS`](_autosummary/paces.voice.html.md#paces.voice.PREPARED_BACKENDS) | never on the fly, always through a takes store, so each line is rendered once and reused across documents.                        |
| [`MIN_COUNT`](_autosummary/paces.voice.html.md#paces.voice.MIN_COUNT)         | The longest count a document asks for is bounded; the count-in and a timed step's last seconds always need the first few numbers. |

### Functions

| `count_id`(k)                                                                                 |                                                                                                                            |
|-----------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------------------|
| `cue_id`(cue)                                                                                 |                                                                                                                            |
| `name_id`(step)                                                                               |                                                                                                                            |
| [`pending_characters`](_autosummary/paces.voice.html.md#paces.voice.pending_characters)(plan, \*, backend[, ...]) | Characters a render with a paid `backend` would bill: the plan's texts with no take yet in `takes` (default voxy's store). |
| `round_id`(r, of)                                                                             |                                                                                                                            |
| [`synthesize`](_autosummary/paces.voice.html.md#paces.voice.synthesize)(plan, folder, \*[, backend, ...]) | Write one audio file per utterance into `folder/voice/` and the manifest.                                                  |
| [`voice_plan`](_autosummary/paces.voice.html.md#paces.voice.voice_plan)(doc, \*[, strings])               | The utterances `doc` needs, in speaking order and without duplicates.                                                      |

### Classes

| [`Utterance`](_autosummary/paces.voice.html.md#paces.voice.Utterance)(id, layer, text)   | One thing to say: `id` is the clip id the player looks up.   |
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

A paid backend (`"elevenlabs"`, see [`PREPARED_BACKENDS`](_autosummary/paces.voice.html.md#paces.voice.PREPARED_BACKENDS)) reads and
writes a takes store (`takes=`, default `voxy.Takes()`): a line with a
take is copied from it, only a new line is rendered (and billed), and each
clip’s manifest entry names its take (`take`). `model=` picks the
backend’s model (default the one in [`PREPARED_BACKENDS`](_autosummary/paces.voice.html.md#paces.voice.PREPARED_BACKENDS)).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### paces.voice.voice_plan(doc, `*`, strings=None)

The utterances `doc` needs, in speaking order and without duplicates.

Counts: the numbers `1..N` for the longest counted step (at least three,
for the count-in and a timed step’s last seconds). Names: every step with a
name, and “round r of n” for every repeating step that has children. Cues:
every cue anchored to a step (the player decides which are spoken, and when).

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Utterance`](_autosummary/paces.voice.html.md#paces.voice.Utterance)]


# ai-agents.html.md

# For AI agents

`paces` ships artifacts for coding agents alongside its code. This page lists
them, says where each lives in the repository, and points at the
machine-readable copies of this documentation.

## Skills

Skills are folders holding a `SKILL.md` (the [Agent Skills](https://agentskills.io) format): a description that tells an agent when to use it and a body with the procedure. Install one into your agent with `gh skill` (any host: `--agent claude-code`, `copilot`, `cursor`, `codex`, `gemini`), or use the copy bundled in the wheel.

### `paces`

Turn instructional media (a video of someone teaching a routine, a recipe, a workout, a kata) into a structured step document, then into learning material: a practice page, a step-through player (flow), or a printable card and PDF. Use when asked to “turn this video into steps”, “make a practice page / step-through / flow from a routine”, “make a printable card or PDF of this routine”, “segment a tutorial”, “add loop clips to the steps”, “export the step document’s JSON Schema”, or when a step document (StepDocument) already exists and needs rendering, editing or validating. Not for extracting poses or scoring movement, and not for editing video.

```bash
gh skill install reeleehq/paces paces --agent claude-code
```

Source: [`paces/data/skills/paces`](https://github.com/reeleehq/paces/tree/HEAD/paces/data/skills/paces) (bundled with the pip package).

The bundled skills are also on disk after `pip install paces`, under the package’s `data/skills/` directory; link them into an agent without network access with `skill link-skills <that directory>`.

## Instruction files

Files agents read before working in this repository.

- [`.claude/CLAUDE.md`](https://github.com/reeleehq/paces/tree/HEAD/.claude/CLAUDE.md): read by Claude Code

## Machine-readable documentation

This site publishes the same documentation in forms that fit an agent’s context window:

- [`llms.txt`](https://reeleehq.github.io/paces/llms.txt): an index of every page with a one-line description ([llms.txt](https://llmstxt.org) format)
- [`paces.md`](https://reeleehq.github.io/paces/paces.md): the whole documentation as one Markdown file
- `<page>.html.md`: a rendered Markdown twin of every page, advertised from each page’s `<head>` with `<link rel="alternate" type="text/markdown">`
- [`objects.inv`](https://reeleehq.github.io/paces/objects.inv): the Sphinx inventory: a symbol-to-URL index (`sphobjinv convert plain objects.inv -`)


# about-this-build.html.md

# About this build

This documentation was built on **2026-12-24 02:24 UTC** from commit 074bf94 on branch main, for **paces 0.0.65** (from pyproject.toml).

#### WARNING
The documentation and the package may be misaligned:

- The documented version (0.0.65) is ahead of the latest release on PyPI (0.0.64): these docs describe unreleased code.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 074bf945f9ca5dd7cd68453fddd4042795ca9999 |
| Branch              | main                                     |
| Tags at this commit | 0.0.65                                   |
| Working tree        | clean                                    |
| Remote              | https://github.com/reeleehq/paces        |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | reeleehq/paces                                                                |
| Run          | 51490503762                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | 6e963b0dae561ab7edf756dbd378c0295779d029 (in the history of the built commit) |

## Tools

|          |         |
|----------|---------|
| epythet  | 0.2.32  |
| Sphinx   | 9.1.1   |
| docutils | 0.22.4  |
| Python   | 3.12.16 |

## Configuration as resolved

|               |                             |
|---------------|-----------------------------|
| theme         | auto (Sphinx theme shibuya) |
| accent        | #923719                     |
| api_generator | autosummary                 |
| ignore        | tests/, scrap/, examples/   |
| agent_outputs | true                        |
| aggregates    | md                          |
| ai_artifacts  | true                        |

## Package on PyPI

Latest release: 0.0.64, older than the documented version (0.0.65).

## Reproduce

```bash
git clone https://github.com/reeleehq/paces && cd paces
git checkout 074bf945f9ca5dd7cd68453fddd4042795ca9999
pip install "epythet==0.2.32"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).


