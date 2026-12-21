# paces.tools

Agent-callable tool surface over `paces` — plain functions with JSON-able
arguments returning JSON-ready values, deliberately CLI/MCP/HTTP-agnostic.

This module is the SSOT for “what paces can do”: every surface (the `cw`
CLI in `__main__.py` today; `py2mcp`/`qh` wrappers tomorrow) dispatches
over `_dispatch_funcs` and nothing else. Arguments that carry structure
(steps, grids, documents) accept a Python object, a JSON string, or a path to
a JSON file, so the same function serves the library, the shell, and an agent.

### Functions

| [`ask`](#paces.tools.ask)(segmentation, \*[, media, title, author, ...])   | Write the page a human answers a segmentation on (the ask segmenter).                                        |
|-------------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------|
| [`derive`](#paces.tools.derive)(document, \*, media[, output, ...])           | Derive real media (clip + gif + poster) for every excerpt-bearing span and write the refs into the document. |
| [`edit`](#paces.tools.edit)(document, edits, \*, by[, reason, output])      | Apply typed patches to a document; every edit writes a Lock.                                                 |
| [`list_segmenters`](#paces.tools.list_segmenters)()                                    | The registered segmentation capabilities: name → what it needs/gives.                                        |
| [`measure_grid`](#paces.tools.measure_grid)(media, \*[, unit, subdivisions, ...])   | Measure a metric grid (tempo, macro-structure, estimated origin) from a local media file.                    |
| [`merge`](#paces.tools.merge)(committed, fresh, \*[, output])                | Merge a fresh analysis projection against the committed document.                                            |
| [`render`](#paces.tools.render)(document, \*[, output, renderer, ...])        | Render a step document into learning material.                                                               |
| [`resolve`](#paces.tools.resolve)(document)                                    | Compute absolute offsets and wall-clock times for a document's steps.                                        |
| [`schema`](#paces.tools.schema)(\*[, output])                                 | The JSON Schema of a step document (for other languages and agents).                                         |
| [`segment`](#paces.tools.segment)([media, steps, boundaries, grid, ...])       | Cut media into steps using whatever else is present (ADR-0003).                                              |
| [`suggest_excerpts`](#paces.tools.suggest_excerpts)(document, \*[, units, role, ...])   | Mark each step's loopable sub-window (the `excerpt` derive cuts).                                            |
| [`to_document`](#paces.tools.to_document)(segmentation, \*[, doc_id, ...])         | Project a segmentation into a step document (the committed artifact).                                        |
| [`validate`](#paces.tools.validate)(document)                                   | Schema + semantic check of a step document; returns `{"issues": [...]}`.                                     |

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
in-memory document use [`paces.derivation.derive_document()`](paces.derivation.html.md#paces.derivation.derive_document) with an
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
