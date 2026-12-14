"""Agent-callable tool surface over ``paces`` — plain functions with JSON-able
arguments returning JSON-ready values, deliberately CLI/MCP/HTTP-agnostic.

This module is the SSOT for "what paces can do": every surface (the ``cw``
CLI in ``__main__.py`` today; ``py2mcp``/``qh`` wrappers tomorrow) dispatches
over ``_dispatch_funcs`` and nothing else. Arguments that carry structure
(steps, grids, documents) accept a Python object, a JSON string, or a path to
a JSON file, so the same function serves the library, the shell, and an agent.
"""

from __future__ import annotations

import json
from pathlib import Path

from paces import (
    ask as ask_module,
    edits as edits_module,
    excerpts as excerpts_module,
    model,
    projection,
    render as render_module,
    render_card as render_card_module,
    render_flow as render_flow_module,
    schema as schema_module,
    segmenters as segment_module,
)
from paces.corrections import normalize_corrections


def _structured(value, *, what: str = "argument"):
    """A mapping/list as-is; a str as a file path (if it exists) or JSON."""
    if value is None or not isinstance(value, str):
        return value
    path = Path(value)
    if path.exists():
        value = path.read_text(encoding="utf-8")
    try:
        return json.loads(value)
    except json.JSONDecodeError as error:
        raise ValueError(
            f"{what} must be a JSON value or a path to a JSON file; "
            f"got {value[:80]!r} ({error})"
        ) from None


def _timed_text(value):
    """JSON cues parsed when the string *is* JSON; anything else passes through
    (SRT/VTT text, or a path — even one like ``[draft].srt``)."""
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except ValueError:
            return value
        return parsed if isinstance(parsed, (list, dict)) else value
    return value


def _as_document(document) -> model.StepDocument:
    if isinstance(document, model.StepDocument):
        return document
    return model.StepDocument.model_validate(_structured(document, what="document"))


def _segmentation_to_dict(seg: segment_module.Segmentation) -> dict:
    def _step(s: segment_module.SegStep) -> dict:
        return {
            "id": s.id,
            "name": s.name,
            "spans": [list(span) for span in s.spans],
            "confidence": s.confidence,
            "children": [_step(c) for c in s.children],
            "source": s.source,
            "evidence": dict(s.evidence),
        }

    return {
        "steps": [_step(s) for s in seg.steps],
        "boundaries": list(seg.boundaries),
        "unit": seg.unit,
        "grid": (
            seg.grid.model_dump(mode="json", by_alias=True, exclude_none=True)
            if seg.grid is not None
            else None
        ),
        "confidence": seg.confidence,
        "method": seg.method,
        "flags": list(seg.flags),
        "elapsed_s": seg.elapsed_s,
        "spent_usd": seg.spent_usd,
    }


def _segmentation_from_dict(payload) -> segment_module.Segmentation:
    if isinstance(payload, segment_module.Segmentation):
        return payload
    payload = _structured(payload, what="segmentation")

    def _step(row: dict) -> segment_module.SegStep:
        return segment_module.SegStep(
            id=row["id"],
            name=row.get("name", ""),
            spans=tuple(tuple(span) for span in row.get("spans", ())),
            confidence=row.get("confidence", 0.0),
            children=tuple(_step(c) for c in row.get("children", ())),
            source=row.get("source", ""),
            evidence=row.get("evidence", {}),
        )

    grid = payload.get("grid")
    return segment_module.Segmentation(
        steps=tuple(_step(row) for row in payload.get("steps", ())),
        boundaries=tuple(payload.get("boundaries", ())),
        unit=payload.get("unit", "seconds"),
        grid=model.MetricGrid.model_validate(grid) if grid else None,
        confidence=payload.get("confidence", 0.0),
        method=payload.get("method", ""),
        flags=tuple(payload.get("flags", ())),
        elapsed_s=payload.get("elapsed_s", 0.0),
        spent_usd=payload.get("spent_usd", 0.0),
    )


# ── the verbs ───────────────────────────────────────────────────────────────


def segment(
    media: str | None = None,
    *,
    steps=None,
    boundaries=None,
    grid=None,
    metadata=None,
    transcript=None,
    segmenter: str | None = None,
    k: int | None = None,
    corrections=None,
    rendering: str | None = None,
    answers=None,
    output: str | None = None,
) -> dict:
    """Cut media into steps using whatever else is present (ADR-0003).

    ``steps``, ``boundaries``, ``grid`` and ``metadata`` accept JSON values,
    JSON strings, or paths to JSON files — ``metadata`` notably takes a
    yt-dlp ``.info.json`` (its ``chapters`` become a named segmentation) or
    ``{"subtitles": <SRT text | .srt/.vtt path | cue list>}``. ``transcript``
    is timed text — SRT text, an ``.srt``/``.vtt`` path, or JSON cues
    ``[{"start", "end", "text"}]`` — read for step markers ("now", "next").
    ``corrections`` is a human's correction log — a JSON list of
    ``{"verb": "split"|"merge"|"pin"|"forbid"|"absent", "anchorT": "95.8", ...}``
    (inline, or a path) — replayed as constraints; any it could not honour
    is reported in ``flags``. ``rendering`` is the media key of the rendering
    being cut (the ``mediaKey`` a correction records): a correction made
    against another one is skipped and flagged ``correction-stale``. (It is
    not named after the media key because argparse would then take the media
    option's spelling as an abbreviation of it.) ``answers`` is the JSON the ``ask`` page exports
    (inline, or a path): its step count fills ``k`` unless ``k`` is given, its
    boundaries (tapped on a page that had no cuts to correct) fill
    ``boundaries`` unless it is given, and its corrections run after
    ``corrections``. Returns the segmentation as a JSON-ready dict (also written to
    ``output=`` when given) — honest about naming
    (``flags: ['naming-abstained']``) and about refusal
    (``flags: ['no-signal', 'try: ...']``); never a fabricated step list.
    """
    log = _structured(corrections, what="corrections")
    boundaries = _structured(boundaries, what="boundaries")
    if answers is not None:
        answered = ask_module.load_answers(_structured(answers, what="answers"))
        k = answered.k if k is None else k
        if boundaries is None and answered.boundaries is not None:
            boundaries = list(answered.boundaries)
        log = normalize_corrections(log) + answered.corrections
    result = segment_module.segment(
        media,
        segmenter=segmenter,
        steps=_structured(steps, what="steps"),
        boundaries=boundaries,
        grid=_structured(grid, what="grid"),
        metadata=_structured(metadata, what="metadata"),
        transcript=_timed_text(transcript),
        k=k,
        corrections=log,
        media_key=rendering,
    )
    payload = _segmentation_to_dict(result)
    if output:
        Path(output).write_text(
            json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
    return payload


def to_document(
    segmentation,
    *,
    doc_id: str = "guide",
    title: str = "",
    source: str | None = None,
    domain: str = "generic",
    lang: str = "en",
    output: str | None = None,
) -> dict:
    """Project a segmentation into a step document (the committed artifact).

    ``source`` is the media URI the spans refer into. With ``output=``, the
    canonical wire form is also written to that path.
    """
    # A source is usually a plain URI; a JSON object (inline or in a file)
    # gives the full Source record (title, attribution, rights, ...).
    if isinstance(source, str) and (
        source.lstrip().startswith("{") or source.endswith(".json")
    ):
        source = _structured(source, what="source")
    doc = projection.to_document(
        _segmentation_from_dict(segmentation),
        doc_id=doc_id,
        title=title,
        source=source,
        domain=domain,
        lang=lang,
    )
    text = model.dumps_document(doc)
    if output:
        Path(output).write_text(text, encoding="utf-8")
    return json.loads(text)


def _render_html_page(doc, output, media_from, options):
    """The ``html`` renderer: returns the page text; writes it to ``output``."""
    text = render_module.render_html(doc)
    if output:
        _warn_if_page_leaves_media_behind(doc, options.get("document"), output)
        Path(output).write_text(text, encoding="utf-8")
    return text


def _voice_option(value):
    """``voice=`` for the flow renderer: off, on (``true`` / ``auto``), a backend
    name, or a JSON object of synthesis options."""
    if value is None or value is False:
        return None
    if isinstance(value, str) and value.strip() and not value.lstrip().startswith("{"):
        text = value.strip().lower()
        if text in ("1", "true", "yes", "on", "auto"):
            return {}
        if text in ("0", "false", "no", "off"):
            return None
        return {"backend": value.strip()}
    return _structured(value, what="voice") if value is not True else {}


def _render_flow_folder(doc, output, media_from, options):
    """The ``flow`` renderer: writes a player folder at ``output``."""
    render_flow_module.render_flow(
        doc,
        output,
        media_from=options.get("media_from") or media_from,
        media_root=options.get("media_root"),
        strings=_structured(options.get("strings"), what="strings"),
        voice=_voice_option(options.get("voice")),
    )


def _render_card(doc, output, media_from, options):
    """The ``card`` renderer: print HTML, or a PDF when ``output`` ends in .pdf."""
    paper = options.get("paper") or render_card_module.DFLT_PAPER
    page = render_card_module.render_card(
        doc,
        paper=paper,
        media_from=options.get("media_from") or media_from,
        media_root=options.get("media_root"),
        strings=_structured(options.get("strings"), what="strings"),
    )
    if output and str(output).lower().endswith(".pdf"):
        render_card_module.write_card_pdf(
            page, output, paper=paper, engine=options.get("pdf_engine")
        )
    elif output:
        Path(output).write_text(page, encoding="utf-8")
    return page


_MEDIA_OPTIONS = frozenset({"media_from", "media_root", "strings"})

#: name -> (run(doc, output, media_from, options), needs_output, accepted options). Every renderer takes the
#: same arguments, so a new one (a card, a deck) is one more row here and no
#: change to ``render`` or its callers. A renderer that writes returns None
#: (or, for text, its text); ``render`` answers with ``output`` when given.
_RENDERERS = {
    "html": (_render_html_page, False, frozenset()),
    "flow": (_render_flow_folder, True, _MEDIA_OPTIONS | {"voice"}),
    "card": (_render_card, False, _MEDIA_OPTIONS | {"paper", "pdf_engine"}),
}


def render(
    document,
    *,
    output: str | None = None,
    renderer: str = "html",
    paper: str | None = None,
    media_from: str | None = None,
    media_root: str | None = None,
    strings=None,
    voice=None,
    pdf_engine: str | None = None,
) -> str:
    """Render a step document into learning material.

    ``renderer='html'`` produces the self-contained practice page.
    ``renderer='flow'`` produces a folder: a static step-through player (manual
    and timed), ``document.json`` and the document's media; it needs
    ``output=`` (the folder). ``renderer='card'`` produces a printable card
    (one or two sheets): HTML, or a PDF when ``output`` ends in ``.pdf`` and
    the ``paces[pdf]`` extra is installed; ``paper`` is ``'a4'`` (default) or
    ``'letter'``. Returns the output path when ``output=`` is given, otherwise
    the rendered text itself.

    ``pdf_engine`` (card, PDF output only) picks the print engine: the default
    is pdfdol's (wkhtmltopdf, whose upstream is archived); ``'chromium'`` is the
    maintained one (extra ``pdfdol[chromium]`` and ``playwright install chromium``).

    ``strings`` overrides entries of the renderer's strings table (a JSON object
    or a path to one; flow and card): a translation, or "stations" for "steps".

    ``voice`` (flow only) makes the player speak its counts, names and cues:
    ``true`` or a backend name (``kokoro``, ``say``), or a JSON object of
    options (``backend``, ``voice``, ``speed``). The audio is generated into
    the output folder with free local voices (extra ``paces[voice]``).

    ``media_from`` is the folder the document's relative artifact uris are
    relative to (default: the document's own folder), and ``media_root`` the
    boundary media may be read from (default: ``media_from``): widen it when the
    media lives beside the document (``../media/a.mp4``). Both apply to ``flow``
    and ``card``.
    """
    if renderer not in _RENDERERS:
        raise ValueError(
            f"unknown renderer {renderer!r}; available: {sorted(_RENDERERS)}"
        )
    run, needs_output, accepted = _RENDERERS[renderer]
    if (
        media_root is not None
        and media_from is None
        and not (isinstance(document, str) and Path(document).is_file())
    ):
        raise ValueError(
            "media_root needs media_from when the document is not a file "
            "(there is no folder its relative uris are relative to)"
        )
    given = {
        "paper": paper,
        "media_from": media_from,
        "media_root": media_root,
        "strings": strings,
        "voice": voice,
        "pdf_engine": pdf_engine,
    }
    for name, value in given.items():
        if value is not None and name not in accepted:
            raise ValueError(f"the {renderer!r} renderer does not take {name}=")
    if needs_output and not output:
        raise ValueError(f"the {renderer!r} renderer writes files: pass output=<path>")
    doc = _as_document(document)
    from_a_file = isinstance(document, str) and Path(document).is_file()
    media_from = Path(document).resolve().parent if from_a_file else None
    text = run(doc, output, media_from, {**given, "document": document})
    return output if output else text


def ask(
    segmentation,
    *,
    media: str | None = None,
    title: str = "",
    author: str = "",
    output: str | None = None,
) -> str:
    """Write the page a human answers a segmentation on (the ask segmenter).

    It asks how many steps there are (the machine's guess pre-filled), lets
    them tap along with the media to add cuts, strike wrong cuts and mark
    steps that are not in the media, and exports ``answers.json`` for
    ``segment --answers``. ``media`` is what the page plays (a path relative
    to the page, or a URL); without it the human opens the file on their
    device. Returns the output path when ``output=`` is given, otherwise the
    page itself.
    """
    proposal = ask_module.propose(
        _segmentation_from_dict(segmentation), media=media, title=title
    )
    text = ask_module.render_ask_page(proposal, author=author)
    if output:
        Path(output).write_text(text, encoding="utf-8")
        return output
    return text


def _warn_if_page_leaves_media_behind(doc, document, output) -> None:
    """A page rendered away from the document's directory shows dead clips:
    ``ArtifactRef.uri`` is document-relative (ADR-0005 §1). Warn, loudly."""
    import warnings

    def _steps(steps):
        for step in steps:
            yield step
            yield from _steps(step.steps)

    has_relative_media = any(
        not artifact.uri.startswith(("http://", "https://", "/"))
        for step in _steps(doc.steps)
        for artifact in step.artifacts
    )
    if not has_relative_media:
        return
    if not (isinstance(document, str) and Path(document).is_file()):
        return
    doc_dir = Path(document).resolve().parent
    out_dir = Path(output).resolve().parent
    if doc_dir != out_dir:
        warnings.warn(
            f"rendering to {out_dir} but the document (and its media/) live "
            f"in {doc_dir} — the page's relative media uris will not "
            "resolve there",
            stacklevel=3,
        )


def resolve(document) -> dict:
    """Compute absolute offsets and wall-clock times for a document's steps."""
    return model.resolve(_as_document(document))


def validate(document) -> dict:
    """Schema + semantic check of a step document; returns ``{"issues": [...]}``."""
    return {"issues": model.validate_document(_as_document(document))}


def edit(
    document,
    edits,
    *,
    by: str,
    reason: str | None = None,
    output: str | None = None,
) -> dict:
    """Apply typed patches to a document; every edit writes a Lock.

    ``edits`` is a list of ``{"op": "set", "path": "/steps/b4/name",
    "value": ...}`` (JSON value, string, or file path). ``by`` identifies the
    editor ("user:thor", "agent:<model>"). Locked paths survive
    regeneration (see ``merge``).
    """
    doc = edits_module.apply_edits(
        _as_document(document),
        _structured(edits, what="edits"),
        by=by,
        reason=reason,
    )
    text = model.dumps_document(doc)
    if output:
        Path(output).write_text(text, encoding="utf-8")
    return json.loads(text)


def merge(committed, fresh, *, output: str | None = None) -> dict:
    """Merge a fresh analysis projection against the committed document.

    Locked paths keep the committed value; everything else takes the fresh
    value; protected committed-only steps survive. This is how re-running
    analysis never eats a hand edit.
    """
    doc = edits_module.merge_regenerated(_as_document(committed), _as_document(fresh))
    text = model.dumps_document(doc)
    if output:
        Path(output).write_text(text, encoding="utf-8")
    return json.loads(text)


def measure_grid(
    media: str,
    *,
    unit: str = "eight",
    subdivisions: int = 8,
    total_units: float | None = None,
    output: str | None = None,
) -> dict:
    """Measure a metric grid (tempo, macro-structure, estimated origin) from
    a local media file. Needs the [audio] extra.

    Returns ``{"grid", "confidence", "flags", "evidence"}`` — origin is an
    estimate (first beat of the music region) and the flags say so; override
    with an explicit ``grid=`` on ``segment`` when it is wrong.
    """
    from paces.measure import measure_grid as _measure_grid

    measurement = _measure_grid(
        media, unit=unit, subdivisions=subdivisions, total_units=total_units
    )
    payload = {
        "grid": measurement.grid.model_dump(
            mode="json", by_alias=True, exclude_none=True
        ),
        "confidence": measurement.confidence,
        "flags": list(measurement.flags),
        "evidence": dict(measurement.evidence),
    }
    if output:
        Path(output).write_text(
            json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
    return payload


def derive(
    document,
    *,
    media,
    output: str | None = None,
    subject_locator: str | None = None,
    roles: str = "clip,gif,poster",
    aspect: float | None = None,
    pad: float | None = None,
) -> dict:
    """Derive real media (clip + gif + poster) for every excerpt-bearing
    span and write the refs into the document. Needs the [media] extra.

    ``document`` must be a *path* here (the anchor for the ``media/`` dir
    and the crop-recipes sidecar — ADR-0005 §1); library callers with an
    in-memory document use :func:`paces.derivation.derive_document` with an
    explicit store. ``media`` is one local file, or ``{"<source-id>":
    "<path>"}`` when several sources carry excerpts. ``subject_locator`` is
    a lazy ``"module:attr"`` ref to an ADR-0005 §3 locator; the default is
    no crop, and ``paces.pose:rtmlib_pose`` is the shipped pointable one
    (rtmlib pose boxes, ``pip install paces[pose]``). The updated document is written back to ``output`` (default:
    the document path itself — derive's media side effects and the refs
    pointing at them must not go out of sync); the returned payload carries
    ``flags`` — read them, they are the honesty report.
    """
    from paces import derivation

    if not isinstance(document, str) or not Path(document).is_file():
        raise ValueError(
            "derive takes the document as a file path — the document's "
            "directory anchors media/ and the recipes sidecar (ADR-0005); "
            "for in-memory documents use paces.derivation.derive_document "
            "with media_store= and recipes_path="
        )
    locator = None
    if subject_locator is not None:
        import importlib

        module_name, _, attr = subject_locator.partition(":")
        if not module_name or not attr:
            raise ValueError(
                f"subject_locator must be a 'module:attr' ref, got {subject_locator!r}"
            )
        locator = getattr(importlib.import_module(module_name), attr)
    # media: a dict passes through; a string is a JSON mapping (inline or
    # .json file) or, most commonly, the media file's own path.
    if isinstance(media, str) and (
        media.lstrip().startswith("{") or media.endswith(".json")
    ):
        media = _structured(media, what="media")
        if not isinstance(media, dict):
            raise ValueError(
                "a JSON media argument must be a mapping "
                '{"<source-id>": "<path>"}; got '
                f"{type(media).__name__}"
            )
    doc_path = Path(document)
    result = derivation.derive_document(
        model.loads_document(doc_path.read_text(encoding="utf-8")),
        media=media,
        doc_path=doc_path,
        subject_locator=locator,
        aspect=derivation.DFLT_ASPECT if aspect is None else aspect,
        pad=derivation.DFLT_PAD if pad is None else pad,
        roles=tuple(role.strip() for role in roles.split(",") if role.strip()),
    )
    text = model.dumps_document(result.document)
    out_path = Path(output or doc_path)
    if out_path.resolve().parent != doc_path.resolve().parent:
        import warnings

        warnings.warn(
            f"writing the derived document to {out_path.parent} while its "
            f"media/ and recipes sidecar stay in {doc_path.parent} — the "
            "written document's relative media uris will not resolve there",
            stacklevel=2,
        )
    out_path.write_text(text, encoding="utf-8")
    return {
        "document": json.loads(text),
        "flags": result.flags,
        "derived": result.derived,
    }


def suggest_excerpts(
    document,
    *,
    units: float | None = None,
    role: str = excerpts_module.DFLT_EXCERPT_ROLE,
    overwrite: bool = False,
    output: str | None = None,
) -> dict:
    """Mark each step's loopable sub-window (the ``excerpt`` derive cuts).

    v1 heuristic (issue #3): the excerpt is the span's whole grid window;
    ``units=N`` takes the first N metric units instead. Never overwrites an
    existing excerpt unless ``overwrite`` (and never a locked one). Returns
    ``{"document", "flags", "suggested"}``; writes to ``output=`` when given.
    """
    result = excerpts_module.suggest_excerpts(
        _as_document(document),
        # a caller (or an older CLI) may hand numbers over as strings
        units=None if units is None else float(units),
        role=role,
        overwrite=overwrite,
    )
    text = model.dumps_document(result.document)
    if output:
        Path(output).write_text(text, encoding="utf-8")
    return {
        "document": json.loads(text),
        "flags": result.flags,
        "suggested": result.suggested,
    }


def schema(*, output: str | None = None) -> str:
    """The JSON Schema of a step document (for other languages and agents).

    Returns the schema text; with ``output=`` also writes it to that path and
    returns the path. The same text is committed as package data and checked
    against the model by the test suite.
    """
    text = schema_module.dumps_schema()
    if output:
        Path(output).write_text(text, encoding="utf-8")
        return output
    return text


def list_segmenters() -> dict:
    """The registered segmentation capabilities: name → what it needs/gives."""
    return {
        name: {
            "summary": cap.summary,
            "gives": cap.gives,
            "needs": sorted(cap.needs),
            "requires": list(cap.requires),
            "licence": cap.licence,
        }
        for name, cap in segment_module.capabilities().items()
    }


_dispatch_funcs = [
    segment,
    ask,
    to_document,
    render,
    suggest_excerpts,
    derive,
    edit,
    merge,
    resolve,
    validate,
    schema,
    measure_grid,
    list_segmenters,
]
