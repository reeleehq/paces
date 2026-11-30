"""Span ``marks``: derive cuts a loop of exactly one repetition (issue #88, part 2)."""

from __future__ import annotations

import pytest
from video_synth import practice_video

from paces.derivation import _one_repetition, derive_document, load_recipes
from paces.model import Measure, Source, SourceSpan, Step, StepDocument


def _span(**kw):
    return SourceSpan(source="perf", start="0.2", excerpt=("0.2", "1.6"), **kw)


def test_the_first_mark_to_the_next_is_one_repetition():
    assert _one_repetition(_span(marks=["0.4", "1.0", "1.6"]), ("0.2", "1.6")) == (
        "0.4",
        "1.0",
    )


@pytest.mark.parametrize(
    "marks", [None, [], ["0.4"], ["1.0", "0.4"], ["0.1", "0.8"], ["0.4", "2.0"]]
)
def test_absent_or_untrustworthy_marks_mean_no_repetition(marks):
    assert _one_repetition(_span(marks=marks), ("0.2", "1.6")) is None


def test_marks_are_a_declared_wire_field():
    span = SourceSpan.model_validate({"source": "p", "start": "0", "marks": ["1", "2"]})
    assert span.model_dump(by_alias=True, mode="json", exclude_none=True)["marks"] == ["1", "2"]


@pytest.fixture(scope="module")
def video(tmp_path_factory):
    return practice_video(tmp_path_factory.mktemp("mk") / "practice.mp4")


def _derive(tmp_path, video, marks):
    doc = StepDocument(
        id="routine",
        title="Routine",
        sources=[Source(id="perf", kind="video", uri="https://example.com/v")],
        steps=[
            Step(
                id="b4",
                name="Step",
                duration=Measure(value="4", unit="eight"),
                spans=[_span(marks=marks)],
            )
        ],
    )
    path = tmp_path / "routine.json"
    path.write_text("{}", encoding="utf-8")
    result = derive_document(
        doc, media={"perf": str(video)}, doc_path=path, roles=("poster",)
    )
    return result, load_recipes(tmp_path / "routine.recipes.json")


def test_derive_records_the_marked_window_in_the_recipe(tmp_path, video):
    result, recipes = _derive(tmp_path, video, ["0.4", "1.0"])
    assert "marks-used:b4/perf/performance/0.2" in result.flags
    assert tuple(recipes.entries["b4/perf/performance/0.2"].window) == ("0.4", "1.0")


def test_derive_flags_bad_marks_and_cuts_the_excerpt(tmp_path, video):
    result, recipes = _derive(tmp_path, video, ["1.0", "0.4"])
    assert "invalid-marks:b4/perf/performance/0.2" in result.flags
    assert tuple(recipes.entries["b4/perf/performance/0.2"].window) == ("0.2", "1.6")
