"""The paces intermediate representation: the ``StepDocument``.

This is the contract between *analysis* (segment media into steps) and
*rendering* (emit a practice page, a PDF, a deck). Renderers depend on this
document and never on the analyser — the parse → AST → render split the whole
package is organised around (``docs/03-design-brief.md §1``).

Design decisions, each argued in ``docs/07-annotation-model.md``:

- **A step has SEVERAL source spans.** The at-tempo run-through and the slow
  explanation are the same step seen twice; ``Step.spans`` is a list and a
  one-span model is wrong on day one.
- **Duration is domain-specific.** A dance counts 8-counts, a workout counts
  reps; ``Measure(value, unit)`` stores the unit the learner actually counts,
  and wall-clock seconds are *derived* via the optional ``MetricGrid``.
- **No floats on the wire.** Times are decimal strings (``"231.3"``) — exact,
  diffable as one token. Absolute positions are computed by :func:`resolve`,
  never stored.
- **camelCase on the wire, snake_case in Python** (the walkthru convention).
- **Uncertainty is content.** The POC's ``note`` fields are promoted to
  :class:`OpenQuestion`; human decisions regeneration must not overwrite are
  :class:`Lock` records.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from datetime import datetime
from fractions import Fraction
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator
from pydantic.alias_generators import to_camel

#: 0.3.0 (paces#112): a note may be an object (:class:`Note`) saying whose words it is;
#: plain-string notes keep their meaning. Additive for writers, but a 0.2.0 reader
#: (schema or player) sees a note that is no longer always a string.
#: 0.2.0 (paces#75): additive — ``StepDocument.notes``, ``StepDocument.resources``
#: and ``Cue.label``, all optional with defaults; every 0.1.0 document is valid.
SCHEMA_VERSION = "0.3.0"

#: Git-readable stable identifier — deliberately NOT a uuid4.
Slug = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9._-]*$")]

#: Exact decimal number as a string ("231.3") — no float representation drift.
Decimal = Annotated[str, Field(pattern=r"^-?\d+(\.\d+)?$")]


class _Base(BaseModel):
    """Shared model config: camelCase wire, strict fields."""

    model_config = ConfigDict(
        alias_generator=to_camel, populate_by_name=True, extra="forbid"
    )


# ── identity & units ────────────────────────────────────────────────────────


class Measure(_Base):
    """A duration in the DOMAIN's own unit — never seconds unless the domain's
    unit is seconds."""

    value: Decimal
    unit: Slug  # "eight" | "bar" | "rep" | "second" | "minute" | ...


class MetricGrid(_Base):
    """How the domain unit relates to wall-clock time, when it does at all.

    Optional by design: a "reps" domain has no grid; a dance routine does —
    and the grid is what drives the metronome and :func:`resolve`.

    A non-positive tempo or subdivision count is unrepresentable, not merely
    discouraged: a zero tempo makes every duration infinite and every
    ``seconds_per_unit`` division a crash, so "tempo unknown" is spelled
    ``tempo_bpm=None``, never ``"0"``.
    """

    unit: Slug  # "eight"
    subdivisions: int = Field(default=1, ge=1)  # beats per unit (8 for an 8-count)
    tempo_bpm: Decimal | None = None  # "129.2"
    origin: Decimal | None = None  # seconds into origin_source where unit 0 starts
    origin_source: Slug | None = None

    @field_validator("tempo_bpm")
    @classmethod
    def _tempo_must_be_positive(cls, value: str | None) -> str | None:
        if value is not None and Fraction(value) <= 0:
            raise ValueError(
                "tempo_bpm must be positive; spell 'tempo unknown' as None"
            )
        return value


# ── sources & spans ─────────────────────────────────────────────────────────


class Source(_Base):
    """One input the document's spans refer into (a video, a notes doc, ...)."""

    id: Slug
    kind: Literal["video", "audio", "image", "document", "url"]
    uri: str
    asset_id: str | None = None  # content hash of a local copy, if any
    duration_s: Decimal | None = None
    title: str | None = None
    attribution: str | None = None
    rights: str | None = None  # rights are content in this domain (docs/07 §3)
    attrs: dict[str, Any] = Field(default_factory=dict)


class SourceSpan(_Base):
    """ONE step's presence in ONE source, in ONE role. A step has a LIST of
    these — several roles is the norm, not the exception.

    ``end=None`` means "starts here, extent not recorded" (a deep link is a
    point of entry, not an interval; recording an end it does not know would
    be invention, not data).
    """

    source: Slug
    role: Slug = "performance"  # open vocab: performance|instruction|closeup|...
    start: Decimal
    end: Decimal | None = None
    excerpt: tuple[Decimal, Decimal] | None = None  # loopable sub-window
    # The start of each repetition inside the excerpt, as source seconds (the
    # caller's analysis; paces never produces them). ``derive`` then cuts the
    # loop from the first mark to the next: exactly one repetition.
    marks: list[Decimal] | None = None
    label: str | None = None
    caption: str | None = None  # prose about THIS span, not the step
    confidence: float | None = None
    attrs: dict[str, Any] = Field(default_factory=dict)


# ── derived artifacts ───────────────────────────────────────────────────────


class ArtifactRef(_Base):
    """WHAT a derived file is, never HOW it was made — the recipe lives in the
    evidence layer (``paces.evidence``, tier ``derivation``) and in the
    committed span-address-keyed ``<stem>.recipes.json`` sidecar (ADR-0005 §3),
    which stay in step: both are keyed by the same span address."""

    role: Slug  # clip | gif | poster | thumbnail | waveform | audio
    uri: str  # relative to the document — deploy-portable
    asset_id: str | None = None  # 64-hex SHA-256, the durable identity
    mime: str | None = None
    width: int | None = None
    height: int | None = None
    duration_s: Decimal | None = None
    derived_from: Slug | None = None  # which SourceSpan.role it came from
    attrs: dict[str, Any] = Field(default_factory=dict)


# ── cues: their own track, anchored by step id ──────────────────────────────


class Anchor(_Base):
    """Where a cue attaches: a step, plus an optional relative offset in the
    domain unit. NEVER an absolute time."""

    step: Slug
    offset: Measure | None = None


class Cue(_Base):
    """A landmark the learner can hear or watch for (a lyric, a count, ...)."""

    id: Slug
    kind: Slug  # lyric | count | audio-landmark | caption | warning
    text: str
    anchor: Anchor
    duration: Measure | None = None
    source: Slug | None = None
    at_s: Decimal | None = None  # optional resolved time in that source
    label: str | None = None  # short readable label shown beside the cue ("Lowering")
    attrs: dict[str, Any] = Field(default_factory=dict)


# ── resources: what you need ────────────────────────────────────────────────


class Resource(_Base):
    """One thing the routine needs (an item, a tool, a space, an ingredient).

    The document-level half of the resource track docs/09 names: the printed
    "what you need" list. A step does not reference it yet (additive later).
    ``quantity`` is a :class:`Measure` in the domain's own unit, so there is no
    second number format."""

    id: Slug
    name: str
    kind: Slug = "item"  # open vocab: item | tool | space | ingredient | ...
    quantity: Measure | None = None
    optional: bool = False
    note: str | None = None


# ── notes: prose about the whole routine, with whose words it is ────────────


#: Whose words a quote is; the same four values the fleet's score format uses.
QuoteBy = Literal["teacher", "reference", "learner", "agent"]

#: How a note relates to the words behind it: ``said`` (the quoted words, about this),
#: ``applied`` (a quoted general rule applied to something its author did not name),
#: ``drafted`` (written by an agent, to confirm). The same three the fleet's score format uses.
Authority = Literal["said", "applied", "drafted"]


class NoteQuote(_Base):
    """Verbatim words behind a note, whose they are, and (optionally) where they sit in
    a source. The same shape as a score's quote (``span`` here is a paces
    :class:`SourceSpan`; a locator into written text is a later, additive step)."""

    text: str
    by: QuoteBy | None = None
    span: SourceSpan | None = None


class Note(_Base):
    """A document-level note that says whose words it is.

    A plain string note is the document's own words; a ``Note`` adds the ``quote``
    behind it (with ``quote.by``: who said it) and ``authority``, so a renderer can label
    it ("Your coach") the way it labels a cue (paces#112). ``attrs`` is the open bag."""

    text: str
    quote: NoteQuote | None = None
    authority: Authority | None = None
    attrs: dict[str, Any] = Field(default_factory=dict)


# ── provenance & edit protection ────────────────────────────────────────────


#: ``Lock.at`` is always written by :func:`paces.edits._now_iso`; this is that
#: same format, enforced on the way in so a hand-authored ``at`` can't smuggle
#: an unparseable timestamp onto the wire.
_LOCK_AT_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


class Lock(_Base):
    """A human (or approved-AI) decision that regeneration MUST NOT overwrite."""

    path: str  # JSON pointer relative to the node: "/name", "/spans/1/caption"
    by: str  # "user:thor" | "agent:<model>@<hash>"
    at: str  # ISO-8601 UTC, second resolution
    was: Any | None = None  # the pre-edit value — makes the edit reversible
    reason: str | None = None

    @field_validator("by")
    @classmethod
    def _by_must_be_attributed(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Lock.by must not be empty — who made this edit?")
        return value

    @field_validator("at")
    @classmethod
    def _at_must_be_iso_utc(cls, value: str) -> str:
        try:
            datetime.strptime(value, _LOCK_AT_FORMAT)
        except ValueError as e:
            raise ValueError(
                f"Lock.at must be ISO-8601 UTC, second resolution "
                f"('2026-08-30T00:00:00Z'); got {value!r}"
            ) from e
        return value


class Origin(_Base):
    """Back-reference into the evidence layer: why this node says what it says,
    and what a regeneration may replace."""

    annotation_id: str | None = None
    value_digest: str | None = None
    generated_by: str | None = None  # "segmenter:grid-placed" | "user:thor"
    confidence: float | None = None


class OpenQuestion(_Base):
    """The POC's ``note`` fields, promoted: uncertainty and its resolution are
    first-class content, not scratch."""

    id: Slug
    text: str
    status: Literal["open", "settled", "dropped"] = "open"
    resolution: str | None = None
    evidence: list[SourceSpan] = Field(default_factory=list)


# ── the step ────────────────────────────────────────────────────────────────


class Step(_Base):
    """One named piece of the routine — the unit a learner practises.

    A step is a step: sub-steps are ``Step``s in ``steps``. ``repeat`` says the
    children cycle N times (the POC's block 9 is ``repeat=4`` over two
    sub-steps — structure, where the original hand-wrote a display override).
    """

    id: Slug  # stable across re-runs, human-meaningful ("b4")
    name: str
    duration: Measure
    description: str = ""
    spans: list[SourceSpan] = Field(default_factory=list)
    artifacts: list[ArtifactRef] = Field(default_factory=list)
    steps: list["Step"] = Field(default_factory=list)
    repeat: int = 1
    optional: bool = False
    variant_of: Slug | None = None
    tags: list[Slug] = Field(default_factory=list)
    questions: list[OpenQuestion] = Field(default_factory=list)
    origin: Origin | None = None
    locks: list[Lock] = Field(default_factory=list)
    attrs: dict[str, Any] = Field(default_factory=dict)


# ── the document ────────────────────────────────────────────────────────────


class StepDocument(_Base):
    """The committed, hand-editable, git-diffable step document — the AST."""

    kind: Literal["StepDocument"] = "StepDocument"
    schema_version: str = SCHEMA_VERSION
    id: Slug
    title: str
    lang: str = "en"  # BCP-47
    domain: Slug = "generic"  # "dance" | "recipe" | "workout" | ...
    metric: MetricGrid | None = None
    sources: list[Source] = Field(default_factory=list)
    steps: list[Step] = Field(default_factory=list)  # ORDER IS SEMANTIC
    cues: list[Cue] = Field(default_factory=list)
    resources: list[Resource] = Field(default_factory=list)  # what you need
    notes: list[str | Note] = Field(
        default_factory=list
    )  # prose about the whole routine (a string, or a Note saying whose words)
    questions: list[OpenQuestion] = Field(default_factory=list)
    credits: str | None = None
    locks: list[Lock] = Field(default_factory=list)  # document-level fields
    attrs: dict[str, Any] = Field(default_factory=dict)


def decimal_str(value: float, *, places: int = 3) -> str:
    """A clean wire decimal from a number ('95.78', never '95.78000000001').

    The one shared serialisation helper for computed values entering the
    document's no-floats wire format.

    >>> decimal_str(72.60000000000001, places=3)
    '72.6'
    >>> decimal_str(-0.0004, places=3)  # rounds to zero: no sign
    '0'
    """
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"no decimal string for a non-finite value: {value!r}")
    text = f"{number:.{places}f}"
    if "." in text:  # places=0 has no fraction to trim
        text = text.rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


# ── serialisation (the git rules of docs/07 §6.5) ───────────────────────────


def dumps_document(doc: StepDocument) -> str:
    """Serialise a document to its canonical wire form.

    camelCase keys in declaration order, 2-space indent, UTF-8 readable
    (``ensure_ascii=False`` equivalent), trailing newline.
    """
    import json

    payload = doc.model_dump(mode="json", by_alias=True, exclude_none=True)
    # 0.2.0 additions are omitted while empty, so a document that never used
    # them keeps its 0.1.0 canonical form (and still passes the 0.1.0 schema)
    for key in ("notes", "resources"):
        if not payload.get(key):
            payload.pop(key, None)
    return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"


def loads_document(text: str) -> StepDocument:
    """Parse a document from its wire form (accepts camelCase or snake_case)."""
    return StepDocument.model_validate_json(text)


# ── resolution: absolute positions are computed, never stored ───────────────


def seconds_per_unit(grid: MetricGrid) -> float | None:
    """Seconds one domain unit lasts under *grid*, or None without a tempo.

    >>> seconds_per_unit(MetricGrid(unit='eight', subdivisions=8, tempo_bpm='129.2'))
    3.7151702786377707
    """
    if grid.tempo_bpm is None:
        return None
    return float(grid.subdivisions * 60 / Fraction(grid.tempo_bpm))


def resolve(doc: StepDocument) -> dict:
    """Compute absolute metric offsets (and wall-clock times, when the grid
    allows) for every step. Pure; the analogue of walkthru's
    ``resolve_timeline``.

    Returns a JSON-able dict: ``{"unit", "seconds_per_unit", "origin_s",
    "total_units", "steps": [{"id", "name", "offset", "duration", "start_s",
    "end_s", "repeat", "children": [...]}, ...]}``. Times are floats — this is
    a computed view, not the stored document.
    """
    grid = doc.metric
    spu = seconds_per_unit(grid) if grid is not None else None
    origin = (
        float(Fraction(grid.origin))
        if grid is not None and grid.origin is not None
        else None
    )

    def _wall(offset_units: float) -> float | None:
        if spu is None or origin is None:
            return None
        return origin + offset_units * spu

    def _resolve_steps(steps: list[Step], at: float) -> tuple[list[dict], float]:
        rows = []
        for step in steps:
            dur = float(Fraction(step.duration.value))
            children, _ = _resolve_steps(step.steps, at)
            rows.append(
                {
                    "id": step.id,
                    "name": step.name,
                    "offset": at,
                    "duration": dur,
                    "start_s": _wall(at),
                    "end_s": _wall(at + dur),
                    "repeat": step.repeat,
                    "children": children,
                }
            )
            at += dur
        return rows, at

    rows, total = _resolve_steps(doc.steps, 0.0)
    return {
        "unit": grid.unit if grid else None,
        "seconds_per_unit": spu,
        "origin_s": origin,
        "total_units": total,
        "steps": rows,
    }


#: Field names whose schema type is deliberately ``float`` (``docs/07 §6.5``
#: accepts this as a pre-existing hole in the no-floats-on-the-wire rule) —
#: everywhere else, a Python ``float`` reaching the wire (typically through an
#: ``attrs`` bag or a ``Lock.was``, both typed ``Any``) is a leak. (A float
#: under an ``attrs`` key that happens to be literally named ``confidence``
#: slips through this same allowlist — a narrow, accepted gap: distinguishing
#: it would mean knowing ``attrs`` is user data everywhere it appears.)
_FLOAT_TYPED_KEYS = frozenset({"confidence"})

#: The keys a ``Lock`` always dumps as (``model_dump(mode="python")``, no
#: ``exclude_none``) — used to recognise a Lock structurally so ``was`` can be
#: checked against what ``path`` says it actually holds, not the literal key
#: name ``"was"`` (a ``Lock`` locking a ``confidence`` field legitimately
#: carries a float in ``was``).
_LOCK_DUMP_KEYS = frozenset({"path", "by", "at", "was", "reason"})


def _scan_floats(node: Any, path: str, *, key: str | None = None) -> list[str]:
    """Paths where a raw ``float`` reaches the wire outside a typed field."""
    if isinstance(node, float):
        if key in _FLOAT_TYPED_KEYS:
            return []
        return [
            f"{path}: float value {node!r} on the no-floats wire (use a decimal string)"
        ]
    if isinstance(node, Mapping):
        if set(node) == _LOCK_DUMP_KEYS and isinstance(node.get("path"), str):
            was_key = node["path"].rsplit("/", 1)[-1]
            return [
                issue
                for k, v in node.items()
                for issue in _scan_floats(
                    v, f"{path}/{k}", key=was_key if k == "was" else k
                )
            ]
        return [
            issue
            for k, v in node.items()
            for issue in _scan_floats(v, f"{path}/{k}", key=k)
        ]
    if isinstance(node, (list, tuple)):
        return [
            issue
            for i, v in enumerate(node)
            for issue in _scan_floats(
                v,
                f"{path}/{v['id']}"
                if isinstance(v, Mapping) and "id" in v
                else f"{path}/{i}",
                key=key,
            )
        ]
    return []


def _note_issues(note: "Note", path: str, source_ids: set[str]) -> list[str]:
    """A note's ``authority`` must fit its ``quote`` (the rules a score applies to its
    notes), and a quote's span must point at a source the document has."""
    by = note.quote.by if note.quote else None
    out: list[str] = []
    if note.authority == "said" and (note.quote is None or by == "agent"):
        out.append(f"{path}/authority: said means a quote not by an agent")
    if note.authority == "applied" and (
        note.quote is None or by not in ("teacher", "reference")
    ):
        out.append(f"{path}/authority: applied means a teacher's or reference's rule")
    if note.authority == "drafted" and note.quote is not None and by != "agent":
        out.append(
            f"{path}/authority: drafted means an agent's words, quoting no one else"
        )
    if note.quote and note.quote.span and note.quote.span.source not in source_ids:
        out.append(f"{path}/quote/span: unknown source {note.quote.span.source!r}")
    return out


def _version_tuple(version: str) -> tuple[int, ...] | None:
    """``"0.3"`` as ``(0, 3, 0)``; ``None`` for a version that is not dotted numbers."""
    try:
        parts = tuple(int(part) for part in version.split("."))
    except ValueError:
        return None
    return parts + (0,) * (3 - len(parts))


def required_schema_version(doc: StepDocument) -> str:
    """The oldest schema version that can hold ``doc``: 0.3.0 for a note that is a
    :class:`Note`, 0.2.0 for notes, resources or a cue label, else 0.1.0 (paces#115)."""
    if any(not isinstance(n, str) for n in doc.notes):
        return "0.3.0"
    if doc.notes or doc.resources or any(c.label for c in doc.cues):
        return "0.2.0"
    return "0.1.0"


def schema_version_needed(doc: StepDocument) -> str | None:
    """The version ``doc`` needs when it declares an older one (or ``None``): a document
    must not use a feature of a schema newer than the one it declares (paces#115)."""
    needed = required_schema_version(doc)
    declared = _version_tuple(doc.schema_version)
    if declared is not None and declared < (_version_tuple(needed) or ()):
        return needed
    return None


def validate_document(doc: StepDocument) -> list[str]:
    """Semantic checks beyond the schema. Returns human-readable issues
    (empty list = clean); never raises.

    Checks: children durations account for the parent's (``repeat`` included;
    only when the children count in the parent's own unit),
    span sources exist, cue anchors point at real steps, step ids are unique
    (id-addressed edits and the regeneration merge both key on them — a
    duplicate makes those silently ambiguous), and no raw ``float`` has
    leaked onto the no-floats wire through an ``attrs`` bag or a ``Lock.was``
    (both typed ``Any``, so the schema alone cannot catch this).
    """
    issues: list[str] = _scan_floats(doc.model_dump(mode="python", by_alias=False), "")
    if (needed := schema_version_needed(doc)) is not None:
        issues.append(
            f"/schemaVersion: {doc.schema_version!r} cannot hold this document's "
            f"content (it needs {needed} or later)"
        )
    source_ids = {s.id for s in doc.sources}
    step_ids: set[str] = set()

    def _walk(step: Step, path: str) -> None:
        if step.id in step_ids:
            issues.append(f"{path}: duplicate step id {step.id!r}")
        step_ids.add(step.id)
        seen_spans: set[tuple[str, str, str]] = set()
        for i, span in enumerate(step.spans):
            if span.source not in source_ids:
                issues.append(f"{path}/spans/{i}: unknown source {span.source!r}")
            identity = (span.source, span.role, span.start)
            if identity in seen_spans:
                issues.append(
                    f"{path}/spans/{i}: duplicate span identity "
                    f"(source, role, start) = {identity} — lock "
                    "re-application and media derivation cannot tell "
                    "these spans apart"
                )
            seen_spans.add(identity)
        if step.steps:
            child_sum = sum(Fraction(c.duration.value) for c in step.steps)
            expected = Fraction(step.duration.value)
            optional_present = any(c.optional or c.variant_of for c in step.steps)
            # Values in different units are not summable (5 reps + 30 seconds
            # is not 35 of anything): the check only means something when
            # every child counts in the parent's own unit.
            same_unit = all(c.duration.unit == step.duration.unit for c in step.steps)
            if (
                same_unit
                and step.repeat * child_sum != expected
                and not optional_present
            ):
                issues.append(
                    f"{path}: children sum to {step.repeat} x {child_sum} "
                    f"!= duration {expected}"
                )
        for child in step.steps:
            _walk(child, f"{path}/steps/{child.id}")

    for step in doc.steps:
        _walk(step, f"/steps/{step.id}")
    for i, note in enumerate(doc.notes):
        if isinstance(note, str):
            continue
        issues.extend(_note_issues(note, f"/notes/{i}", source_ids))
    for cue in doc.cues:
        if cue.anchor.step not in step_ids:
            issues.append(f"/cues/{cue.id}: anchor step {cue.anchor.step!r} not found")
    return issues
