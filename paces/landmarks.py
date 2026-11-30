"""A ``subject_locator`` built from landmarks the caller already holds.

``paces.pose:rtmlib_pose`` detects people from the video itself. A caller that
already has landmarks for the media (from its own pose pass, in its own store)
should not run detection twice: :func:`from_landmarks` turns what it has into a
locator that follows the ADR-0005 §3 contract, so ``derive`` crops without
re-detecting::

    derive_document(doc, media=..., doc_path=..., subject_locator=from_landmarks(samples))

The landmarks are *evidence*, never a crop: this module only boxes them (the
bounding box of each person's points, plus an optional ``margin``). Resolving
the one static box per excerpt window stays the core's
:func:`~paces.derivation.resolve_crop_box`, exactly as for any locator.

Producing the landmarks is the caller's analysis and out of scope here.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from paces.derivation import Box, LocateQuery, SubjectObservation

#: ``[(t_s, persons), ...]`` or ``{t_s: persons}``; ``persons`` is one entry per
#: person in frame, each a sequence of ``(x, y)`` points (``kind="points"``) or
#: one ``(x, y, w, h)`` box (``kind="boxes"``). Times are seconds in the source,
#: like :class:`~paces.derivation.LocateQuery`'s window; pixels are frame pixels.
Landmarks = "Mapping[float, Sequence] | Iterable[tuple[float, Sequence]]"

LOCATOR_STEM = "landmarks"
DFLT_MARGIN = 0.0
DFLT_MIN_POINTS = 1


def _finite(value: Any) -> bool:
    return isinstance(value, (int, float)) and math.isfinite(value)


def _person_box(
    person: Sequence,
    *,
    kind: str,
    margin: float,
    min_points: int,
    frame: tuple[int, int],
) -> Box | None:
    """One person's landmarks as a clamped pixel box, or ``None`` if unusable."""
    if kind == "boxes":
        if len(person) != 4 or not all(_finite(v) for v in person):
            return None
        x, y, w, h = person
        left, top, right, bottom = x, y, x + w, y + h
    else:
        points = [
            (p[0], p[1])
            for p in person
            if p is not None and len(p) >= 2 and _finite(p[0]) and _finite(p[1])
        ]
        if len(points) < min_points:
            return None
        xs, ys = [p[0] for p in points], [p[1] for p in points]
        left, top, right, bottom = min(xs), min(ys), max(xs), max(ys)
    pad_x, pad_y = (right - left) * margin, (bottom - top) * margin
    left, top = max(0, math.floor(left - pad_x)), max(0, math.floor(top - pad_y))
    right = min(frame[0], math.ceil(right + pad_x))
    bottom = min(frame[1], math.ceil(bottom + pad_y))
    if right - left < 1 or bottom - top < 1:
        return None
    return (left, top, right - left, bottom - top)


def _samples(landmarks) -> list[tuple[float, Sequence]]:
    pairs = landmarks.items() if isinstance(landmarks, Mapping) else landmarks
    return sorted(((float(t), persons) for t, persons in pairs), key=lambda s: s[0])


def _digest(samples: list[tuple[float, Sequence]]) -> str:
    payload = json.dumps(samples, default=list, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:12]


@dataclass(frozen=True, kw_only=True)
class LandmarkLocator:
    """The locator :func:`from_landmarks` returns: callable per the seam contract.

    ``landmarks`` is a :data:`Landmarks` table, or a callable taking the
    :class:`~paces.derivation.LocateQuery` and returning one (for landmarks the
    caller reads lazily from its own store, one window at a time).
    """

    landmarks: Any
    kind: Literal["points", "boxes"] = "points"
    margin: float = DFLT_MARGIN
    min_points: int = DFLT_MIN_POINTS

    def __post_init__(self):
        if self.kind not in ("points", "boxes"):
            raise ValueError(f"kind must be 'points' or 'boxes', got {self.kind!r}")
        if self.margin < 0:
            raise ValueError(f"margin must be >= 0, got {self.margin!r}")
        if callable(self.landmarks):
            return
        # a table is normalised once, and its content fingerprinted once
        samples = _samples(self.landmarks)
        object.__setattr__(self, "_table", samples)
        object.__setattr__(self, "_fingerprint", _digest(samples))

    @property
    def locator_name(self) -> str:
        """The policy identity the crop recipe records. A table's content digest is
        in it, so changed landmarks re-locate rather than silently reusing a box
        measured from other data; a callable names itself."""
        if callable(self.landmarks):
            source = f"custom:{getattr(self.landmarks, '__module__', '?')}." + getattr(
                self.landmarks, "__qualname__", "callable"
            )
        else:
            source = self._fingerprint
        return (
            f"{LOCATOR_STEM}@{source};kind={self.kind};margin={self.margin:g};"
            f"minpts={self.min_points}"
        )

    def __call__(self, query: LocateQuery) -> SubjectObservation | None:
        table = (
            _samples(self.landmarks(query) or ())
            if callable(self.landmarks)
            else self._table
        )
        frame = (query.frame_width, query.frame_height)
        observed = []
        for t, persons in table:
            if not query.start_s <= t <= query.end_s:
                continue
            boxes = tuple(
                box
                for person in persons
                if (
                    box := _person_box(
                        person,
                        kind=self.kind,
                        margin=self.margin,
                        min_points=self.min_points,
                        frame=frame,
                    )
                )
            )
            if boxes:
                observed.append((t, boxes))
        return SubjectObservation(samples=tuple(observed)) if observed else None


def from_landmarks(
    landmarks,
    *,
    kind: Literal["points", "boxes"] = "points",
    margin: float = DFLT_MARGIN,
    min_points: int = DFLT_MIN_POINTS,
) -> LandmarkLocator:
    """A ``subject_locator`` that boxes landmarks the caller supplies.

    Args:
        landmarks: ``{t_s: persons}`` or ``[(t_s, persons), ...]`` (see
            :data:`Landmarks`), or a callable ``LocateQuery -> that`` for lazy
            lookup. Only samples inside the excerpt window are used.
        kind: ``"points"`` (each person is ``(x, y)`` landmark points, boxed by
            their extent) or ``"boxes"`` (each person is an ``(x, y, w, h)``).
        margin: fraction of a person's box added on every side; the core's crop
            policy pads again, so the default is none.
        min_points: a person with fewer finite points is ignored.

    Returns ``None`` (no crop, the honest answer) for a window with no usable
    sample.

    >>> loc = from_landmarks({1.0: [[(10, 20), (30, 60)]]})
    >>> q = LocateQuery("m.mp4", 0.0, 2.0, 100, 100, "s")
    >>> loc(q).samples
    ((1.0, ((10, 20, 20, 40),)),)
    """
    return LandmarkLocator(
        landmarks=landmarks, kind=kind, margin=margin, min_points=min_points
    )


__all__ = ["LandmarkLocator", "from_landmarks"]
