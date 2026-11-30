"""``from_landmarks``: a subject locator from landmarks the caller supplies (issue #88)."""

from __future__ import annotations

import pytest
from video_synth import practice_video

from paces.derivation import LocateQuery, derive_document, load_recipes, resolve_crop_box
from paces.model import Measure, Source, SourceSpan, Step, StepDocument
from paces.landmarks import from_landmarks


def _q(start=0.0, end=4.0, size=(200, 100)):
    return LocateQuery("m.mp4", start, end, size[0], size[1], "s")


def test_points_are_boxed_and_only_the_window_is_used():
    loc = from_landmarks({1.0: [[(10, 20), (30, 60)]], 9.0: [[(0, 0), (5, 5)]]})
    assert loc(_q()).samples == ((1.0, ((10, 20, 20, 40),)),)


def test_boxes_kind_margin_and_clamp_to_the_frame():
    loc = from_landmarks([(1.0, [(0, 0, 100, 50)])], kind="boxes", margin=0.5)
    assert loc(_q()).samples == ((1.0, ((0, 0, 150, 75),)),)


def test_no_usable_sample_is_no_crop():
    assert from_landmarks({}) (_q()) is None
    assert from_landmarks({1.0: [[(float("nan"), 1)]]})(_q()) is None
    assert from_landmarks({1.0: [[(5, 5)]]}, min_points=2)(_q()) is None


def test_the_core_policy_resolves_the_observation():
    loc = from_landmarks({1.0: [[(40, 20), (60, 80)]]})
    box = resolve_crop_box(loc(_q()), frame_size=(200, 100), pad=0.0, aspect=0.5)
    assert box == (40, 20, 20, 60) or box[2] / box[3] == pytest.approx(0.5, abs=0.05)


def test_a_callable_is_asked_per_window():
    seen = []

    def lookup(query):
        seen.append(query.start_s)
        return [(query.start_s, [[(1, 1), (9, 9)]])]

    loc = from_landmarks(lookup)
    assert loc(_q(start=2.0)).samples == ((2.0, ((1, 1, 8, 8),)),)
    assert seen == [2.0]
    assert "custom:" in loc.locator_name


def test_changed_landmarks_change_the_recipe_identity():
    a = from_landmarks({1.0: [[(1, 1), (9, 9)]]}).locator_name
    b = from_landmarks({1.0: [[(1, 1), (9, 10)]]}).locator_name
    assert a != b and a == from_landmarks({1.0: [[(1, 1), (9, 9)]]}).locator_name


def test_bad_arguments_fail_early():
    with pytest.raises(ValueError):
        from_landmarks({}, kind="hands")
    with pytest.raises(ValueError):
        from_landmarks({}, margin=-1)


@pytest.fixture(scope="module")
def video(tmp_path_factory):
    return practice_video(tmp_path_factory.mktemp("lm") / "practice.mp4")


def test_derive_crops_from_supplied_landmarks_without_detecting(tmp_path, video):
    document = StepDocument(
        id="routine",
        title="Routine",
        sources=[Source(id="perf", kind="video", uri="https://example.com/v")],
        steps=[
            Step(
                id="b4",
                name="Step",
                duration=Measure(value="4", unit="eight"),
                spans=[
                    SourceSpan(
                        source="perf",
                        role="performance",
                        start="0.4",
                        excerpt=("0.4", "1.2"),
                    )
                ],
            )
        ],
    )
    doc_path = tmp_path / "routine.json"
    doc_path.write_text("{}", encoding="utf-8")
    samples = {0.5: [[(60, 40), (160, 120)]], 0.9: [[(60, 40), (160, 120)]]}
    locator = from_landmarks(samples)
    result = derive_document(
        document,
        media={"perf": str(video)},
        doc_path=doc_path,
        subject_locator=locator,
        pad=0.0,
        aspect=1.0,
        roles=("poster",),
    )
    entry = load_recipes(tmp_path / "routine.recipes.json").entries[
        "b4/perf/performance/0.4"
    ]
    assert entry.locator == locator.locator_name
    assert entry.box == (60, 30, 100, 100)
    assert result.document.steps[0].artifacts
