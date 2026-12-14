"""The card renderer: print HTML for any document, and the optional PDF."""

from __future__ import annotations

import builtins
import shutil
import subprocess
import sys

import pytest

from conftest import importorskip_pdf, pdf_engine, pdf_engine_available, pdf_required
from paces import render_card as card
from paces.model import (
    Anchor,
    ArtifactRef,
    Cue,
    Measure,
    Step,
    StepDocument,
    dumps_document,
)
from paces.tools import render


def _doc(**extra) -> StepDocument:
    return StepDocument(
        id="circuit",
        title="Bodyweight <circuit>",
        steps=[
            Step(id="warm", name="Warm-up", duration=Measure(value="30", unit="second")),
            Step(
                id="round",
                name="Round",
                duration=Measure(value="33", unit="rep"),
                repeat=3,
                steps=[
                    Step(
                        id="squat",
                        name="Squat",
                        duration=Measure(value="10", unit="rep"),
                        description="Sit back.",
                        artifacts=[ArtifactRef(role="poster", uri="media/squat.jpg")],
                    ),
                    Step(
                        id="push",
                        name="Push-up",
                        duration=Measure(value="1", unit="rep"),
                        optional=True,
                    ),
                ],
            ),
        ],
        cues=[
            Cue(id="k", kind="warning", text="Knees out.", anchor=Anchor(step="squat")),
            Cue(id="b", kind="count", text="Breathe.", anchor=Anchor(step="round")),
        ],
        **extra,
    )


def test_card_is_print_html_with_the_structure_and_the_steps():
    page = card.render_card(_doc())
    assert "@page { size: A4;" in page
    assert "<script" not in page
    assert "Bodyweight &lt;circuit&gt;" in page  # escaped
    assert "3 × Round" in page and "(3 rounds · 33 reps in all)" in page
    assert "10 reps" in page and "1 rep<" in page and "30 seconds" in page
    assert page.index("Warm-up") < page.index("Squat") < page.index("Push-up")
    assert 'class="cue caution"' in page and "Knees out." in page
    assert "<span>Careful</span>" in page
    assert "Breathe." in page  # the group's own cue
    assert "optional" in page


def test_letter_paper_and_a_bad_paper():
    assert "size: Letter" in card.render_card(_doc(), paper="letter")
    with pytest.raises(ValueError, match="paper"):
        card.render_card(_doc(), paper="tabloid")


def test_resources_and_notes_are_printed_and_omitted_without():
    from paces.model import Resource

    bare = card.render_card(_doc())
    assert "What you need" not in bare and "Notes" not in bare
    page = card.render_card(
        _doc(
            resources=[
                Resource(id="mat", name="A mat", optional=True),
                Resource(
                    id="w", name="<b>x</b>", quantity=Measure(value="8", unit="kg"), note="each"
                ),
            ],
            notes=["Do one round first.", "Stop if it hurts."],
        )
    )
    assert "What you need" in page and "A mat" in page and "(optional)" in page
    assert "8 kg · &lt;b&gt;x&lt;/b&gt;" in page and "— each" in page
    assert "Notes" in page and "Do one round first." in page


def test_a_cue_label_is_printed_beside_the_cue():
    doc = _doc()
    doc.cues[0].label = "Lowering"
    assert "<b>Lowering</b>" in card.render_card(doc)


def test_posters_are_embedded_and_the_column_exists_only_with_one(tmp_path):
    (tmp_path / "media").mkdir()
    (tmp_path / "media" / "squat.jpg").write_bytes(b"\xff\xd8\xff")
    with_pic = card.render_card(_doc(), media_from=tmp_path)
    assert "data:image/jpeg;base64," in with_pic and 'class="pic"' in with_pic
    without = card.render_card(_doc())
    assert 'class="pic"' not in without and "<img" not in without


def test_posters_cannot_be_read_from_outside_the_media_root(tmp_path):
    (tmp_path / "secret.jpg").write_bytes(b"x")
    doc = _doc()
    doc.steps[1].steps[0].artifacts = [ArtifactRef(role="poster", uri="../secret.jpg")]
    sub = tmp_path / "doc"
    sub.mkdir()
    with pytest.raises(ValueError, match="media root"):
        card.render_card(doc, media_from=sub)
    # widening the root on purpose reads it
    assert "data:image/jpeg;base64," in card.render_card(doc, media_from=sub, media_root=tmp_path)


def _two_posters(tmp_path, names=("start.jpg", "end.jpg")):
    (tmp_path / "media").mkdir(exist_ok=True)
    for n in names:
        (tmp_path / "media" / n).write_bytes(b"\xff\xd8\xff" + n.encode())
    doc = _doc()
    doc.steps[1].steps[0].artifacts = [
        ArtifactRef(role="poster", uri=f"media/{n}") for n in names
    ]
    return doc


def test_two_posters_are_a_start_and_end_pair(tmp_path):
    page = card.render_card(_two_posters(tmp_path), media_from=tmp_path)
    assert page.count("<img") == 2
    assert page.index("Start") < page.index("End")
    assert "width:50mm" in page  # a fixed block, the same for every step


def test_one_poster_has_no_pair_labels_and_three_are_cut_to_two(tmp_path):
    one = card.render_card(_two_posters(tmp_path, ("a.jpg",)), media_from=tmp_path)
    assert one.count("<img") == 1 and ">Start<" not in one
    three = card.render_card(_two_posters(tmp_path, ("a.jpg", "b.jpg", "c.jpg")), media_from=tmp_path)
    assert three.count("<img") == 2  # a printed card keeps the start and the end only


def test_media_root_flag_reaches_the_card(tmp_path):
    import sys

    (tmp_path / "media").mkdir()
    (tmp_path / "media" / "p.jpg").write_bytes(b"\xff\xd8\xff")
    (tmp_path / "doc").mkdir()
    doc = _doc()
    doc.steps[1].steps[0].artifacts = [ArtifactRef(role="poster", uri="../media/p.jpg")]
    path = tmp_path / "doc" / "d.json"
    path.write_text(dumps_document(doc), encoding="utf-8")
    result = subprocess.run(
        [sys.executable, "-m", "paces", "render", str(path), "--renderer", "card",
         "--output", str(tmp_path / "c.html"), "--media-root", str(tmp_path)],
        capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr
    assert "data:image/jpeg;base64," in (tmp_path / "c.html").read_text(encoding="utf-8")


def test_strings_override():
    page = card.render_card(
        _doc(), strings={"steps": "Étapes", "units": {"rep": ["répétition", "répétitions"]}}
    )
    assert "Étapes" in page and "10 répétitions" in page


def test_render_tool_writes_html_and_returns_text_without_output(tmp_path):
    out = tmp_path / "c.html"
    assert render(_doc(), renderer="card", output=str(out), paper="letter") == str(out)
    assert "size: Letter" in out.read_text(encoding="utf-8")
    assert render(_doc(), renderer="card").startswith("<!doctype html>")


def test_pdf_without_the_extra_says_what_to_install(monkeypatch, tmp_path):
    real_import = builtins.__import__

    def refuse(name, *a, **k):
        if name == "pdfdol":
            raise ImportError("no pdfdol")
        return real_import(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", refuse)
    with pytest.raises(RuntimeError, match=r"paces\[pdf\]"):
        render(_doc(), renderer="card", output=str(tmp_path / "c.pdf"))
    assert not (tmp_path / "c.pdf").exists()


def test_pdf_without_wkhtmltopdf_says_what_to_install(monkeypatch, tmp_path):
    importorskip_pdf("pdfdol")
    monkeypatch.setattr(shutil, "which", lambda name: None)
    with pytest.raises(RuntimeError, match="wkhtmltopdf"):
        render(_doc(), renderer="card", output=str(tmp_path / "c.pdf"))


needs_pdf = pytest.mark.skipif(
    not pdf_engine_available() and not pdf_required(),
    reason="the PDF print engine is not installed",
)


@needs_pdf
def test_pdf_is_a_real_pdf_on_the_chosen_paper(tmp_path):
    importorskip_pdf("pdfdol")
    out = tmp_path / "c.pdf"
    assert render(_doc(), renderer="card", output=str(out), paper="letter",
                  pdf_engine=pdf_engine()) == str(out)
    data = out.read_bytes()
    assert data.startswith(b"%PDF")
    pypdf = importorskip_pdf("pypdf")
    reader = pypdf.PdfReader(str(out))
    assert 1 <= len(reader.pages) <= 2
    width = float(reader.pages[0].mediabox.width)
    assert abs(width - 612) < 2  # Letter, in points
    assert "Squat" in reader.pages[0].extract_text()


@needs_pdf
def test_cli_renders_a_pdf(tmp_path):
    importorskip_pdf("pdfdol")
    doc = tmp_path / "d.json"
    doc.write_text(dumps_document(_doc()), encoding="utf-8")
    result = subprocess.run(
        [sys.executable, "-m", "paces", "render", str(doc), "--renderer", "card",
         "--output", str(tmp_path / "c.pdf"),
         *(["--pdf-engine", pdf_engine()] if pdf_engine() else [])],
        capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr
    assert (tmp_path / "c.pdf").read_bytes().startswith(b"%PDF")


def test_the_fixture_is_a_valid_document():
    from paces.model import validate_document

    assert validate_document(_doc()) == []


def test_remote_posters_are_not_fetched_at_print_time():
    doc = _doc()
    doc.steps[1].steps[0].artifacts = [ArtifactRef(role="poster", uri="https://example.com/p.jpg")]
    page = card.render_card(doc)
    assert "example.com" not in page and "<img" not in page


def test_paper_is_refused_where_it_means_nothing():
    with pytest.raises(ValueError, match="paper"):
        render(_doc(), renderer="html", paper="a4")


def test_the_older_attrs_needs_list_is_still_read_when_there_are_no_resources():
    old = card.render_card(_doc(attrs={"render.card": {"needs": ["A mat"]}}))
    assert "What you need" in old and "<li>A mat</li>" in old
    assert "<li>A mat</li>" in card.render_card(_doc(attrs={"render.card": {"needs": "A mat"}}))
    card.render_card(_doc(attrs={"render.card": "nope"}))  # odd values never crash


def _cues_doc(kinds):
    doc = _doc()
    doc.cues = [
        Cue(id=f"c{i}", kind=k, text=f"{k} text", anchor=Anchor(step="squat"))
        for i, k in enumerate(kinds)
    ]
    return doc


def test_cues_are_grouped_by_kind_setup_first_then_cautions_then_the_rest():
    page = card.render_card(_cues_doc(["technique", "fault", "setup", "breath", "technique"]))
    order = [page.index(f"<span>{label}</span>") for label in ("Set-up", "Avoid", "Technique", "Breathing")]
    assert order == sorted(order)
    assert page.count("<span>Technique</span>") == 1  # one heading for both technique cues
    assert page.index("technique text") < page.index("<span>Breathing</span>")


def test_an_unknown_cue_kind_is_labelled_with_its_own_name():
    page = card.render_card(_cues_doc(["pace-note"]))
    assert "<span>pace-note</span>" in page


def test_cue_headings_come_from_the_strings_table():
    page = card.render_card(_cues_doc(["setup"]), strings={"cue_kinds": {"setup": "Mise en place"}})
    assert "<span>Mise en place</span>" in page and "Set-up" not in page


def test_a_group_total_is_not_multiplied_again():
    page = card.render_card(_doc())
    assert "3 rounds · 33 reps in all" in page
    assert "3 × 33" not in page  # 33 is already the total


def test_a_learner_led_step_reads_as_needed_not_as_a_count():
    doc = _doc()
    doc.steps[0].tags = ["learner-led"]
    page = card.render_card(doc)
    assert page.count("as needed") == 2  # outline and row
    assert "30 seconds" not in page


def test_a_between_passes_child_is_listed_once_and_marked():
    doc = _doc()
    doc.steps[1].steps.append(
        Step(id="rest", name="Rest", duration=Measure(value="1", unit="rep"), tags=["between-passes"])
    )
    page = card.render_card(doc)
    assert page.count("(between rounds)") == 1 and page.count("between rounds</div>") == 1


def test_posters_follow_their_position_and_carry_their_label(tmp_path):
    (tmp_path / "media").mkdir()
    for n in ("a.jpg", "b.jpg"):
        (tmp_path / "media" / n).write_bytes(b"\xff\xd8\xff" + n.encode())
    doc = _doc()
    doc.steps[1].steps[0].artifacts = [
        ArtifactRef(role="poster", uri="media/a.jpg", attrs={"position": "end", "label": "Top"}),
        ArtifactRef(role="poster", uri="media/b.jpg", attrs={"position": "start"}),
    ]
    page = card.render_card(doc, media_from=tmp_path)
    import base64 as b64

    first = b64.b64encode(b"\xff\xd8\xffb.jpg").decode()
    assert page.index(first) < page.index(b64.b64encode(b"\xff\xd8\xffa.jpg").decode())
    assert "<span>End</span>" in page and "<span>Start</span>" in page
    assert "Top" not in page  # the variant label is not the reader's concern


def test_the_card_reports_steps_whose_artifacts_it_cannot_show():
    doc = _doc()
    doc.steps[0].artifacts = [ArtifactRef(role="loop-video", uri="m/a.mp4")]
    with pytest.warns(UserWarning, match=r"warm \(loop-video\)"):
        card.render_card(doc)


def _step_with_variants(i, tmp_path):
    base = f"s{i}"
    arts = []
    for variant, main in (("full", True), ("pose", False)):
        for position in ("start", "end"):
            name = f"{base}-{variant}-{position}.jpg"
            (tmp_path / "media").mkdir(exist_ok=True)
            (tmp_path / "media" / name).write_bytes(_JPEG)
            arts.append(
                ArtifactRef(
                    role="poster",
                    uri=f"media/{name}",
                    attrs={"variant": variant, "position": position, "main": main and position == "start"},
                )
            )
    return Step(
        id=base,
        name=f"Station {i}",
        duration=Measure(value="7", unit="rep"),
        description="Sit back and stand tall, keeping the chest up through the whole movement.",
        artifacts=arts,
    )


def _jpeg_bytes():
    pil = pytest.importorskip("PIL.Image")
    import io

    buffer = io.BytesIO()
    pil.new("RGB", (300, 380), (190, 120, 150)).save(buffer, format="JPEG")
    return buffer.getvalue()


def test_only_the_main_variants_start_and_end_are_printed(tmp_path):
    global _JPEG
    _JPEG = _jpeg_bytes()
    doc = StepDocument(id="six", title="Six", steps=[_step_with_variants(1, tmp_path)])
    page = card.render_card(doc, media_from=tmp_path)
    assert page.count("<img") == 2 and "Start" in page and "End" in page


_JPEG = b""


@needs_pdf
def test_six_steps_with_four_posters_each_fit_on_one_or_two_pages(tmp_path):
    importorskip_pdf("pdfdol")
    pypdf = importorskip_pdf("pypdf")
    global _JPEG
    _JPEG = _jpeg_bytes()
    doc = StepDocument(
        id="six", title="Six stations", steps=[_step_with_variants(i, tmp_path) for i in range(1, 7)]
    )
    out = tmp_path / "six.pdf"
    path = tmp_path / "six.json"
    path.write_text(dumps_document(doc), encoding="utf-8")
    render(str(path), renderer="card", output=str(out), paper="a4",
           pdf_engine=pdf_engine())
    reader = pypdf.PdfReader(str(out))
    assert 1 <= len(reader.pages) <= 2, f"{len(reader.pages)} pages"
    text = " ".join(page.extract_text() for page in reader.pages)
    assert all(f"Station {i}" in text for i in range(1, 7))


def test_consecutive_cues_with_one_label_print_it_once():
    doc = _doc()
    doc.cues = [
        Cue(id=f"c{i}", kind="technique", text=f"t{i}", label=label, anchor=Anchor(step="squat"))
        for i, label in enumerate(["Lowering", "Lowering", "Lifting"])
    ]
    page = card.render_card(doc)
    assert page.count("<b>Lowering</b>") == 1 and page.count("<b>Lifting</b>") == 1


def test_a_rest_between_rounds_is_not_marked_optional():
    doc = _doc()
    doc.steps[1].steps.append(
        Step(id="rest", name="Rest as needed", duration=Measure(value="0", unit="second"),
             tags=["learner-led", "between-passes"], optional=True)
    )
    page = card.render_card(doc)
    assert "<b>Rest as needed</b>" in page and "between rounds" in page
    assert page.count("optional") == 1  # the push-up's own mark; the rest has none
    assert "Rest as needed — as needed" not in page


def test_a_notice_is_plain_information_not_a_cue():
    doc = _doc()
    doc.cues = [
        Cue(id="n", kind="notice", text="No demonstration yet.", anchor=Anchor(step="squat")),
        Cue(id="s", kind="setup", text="Stand tall.", anchor=Anchor(step="squat")),
    ]
    page = card.render_card(doc)
    assert '<p class="notice">No demonstration yet.</p>' in page
    assert "<span>Notice</span>" not in page and page.count('class="cuegroup"') == 1


# ── aspect ratio (#91) ─────────────────────────────────────────────────────


def _poster_png(path, size):
    pil = pytest.importorskip("PIL.Image")
    pil.new("RGB", size, (190, 120, 150)).save(path)


def _two_ratio_doc(tmp_path):
    (tmp_path / "media").mkdir(exist_ok=True)
    _poster_png(tmp_path / "media" / "tall.png", (270, 480))  # 9:16
    _poster_png(tmp_path / "media" / "wide.png", (480, 270))  # 16:9
    step = Step(
        id="s",
        name="Station",
        duration=Measure(value="7", unit="rep"),
        artifacts=[
            ArtifactRef(role="poster", uri="media/tall.png", attrs={"position": "start"}),
            ArtifactRef(role="poster", uri="media/wide.png", attrs={"position": "end"}),
        ],
    )
    return StepDocument(id="d", title="D", steps=[step])


def test_a_picture_keeps_its_aspect_ratio_inside_the_block(tmp_path):
    import re

    page = card.render_card(_two_ratio_doc(tmp_path), media_from=tmp_path)
    boxes = [
        (float(w), float(h))
        for w, h in re.findall(r"<img[^>]*style=\"width:([\d.]+)mm;height:([\d.]+)mm\"", page)
    ]
    assert len(boxes) == 2
    (tw, th), (ww, wh) = boxes
    assert abs(tw / th - 9 / 16) < 0.01 and abs(ww / wh - 16 / 9) < 0.01  # not stretched
    for w, h in boxes:  # and both fit inside the block
        assert w <= card.PIC_MM + 0.01 and h <= card.PIC_H_MM + 0.01


@pytest.mark.parametrize(
    "fmt, size", [("PNG", (90, 160)), ("JPEG", (320, 180)), ("GIF", (50, 70))]
)
def test_natural_sizes_are_read_from_the_headers(fmt, size):
    import io

    pil = pytest.importorskip("PIL.Image")
    buffer = io.BytesIO()
    pil.new("RGB", size, (10, 20, 30)).save(buffer, format=fmt)
    assert card._image_size(buffer.getvalue()) == size
    assert card._image_size(b"not an image") is None


@needs_pdf
def test_the_pdf_draws_each_picture_at_its_natural_ratio(tmp_path):
    importorskip_pdf("pdfdol")
    fitz = importorskip_pdf("fitz")
    doc = _two_ratio_doc(tmp_path)
    path = tmp_path / "d.json"
    path.write_text(dumps_document(doc), encoding="utf-8")
    out = tmp_path / "d.pdf"
    render(str(path), renderer="card", output=str(out), pdf_engine=pdf_engine())
    page = fitz.open(str(out))[0]
    ratios = sorted(
        round(rect.width / rect.height, 2)
        for info in page.get_image_info()
        for rect in [fitz.Rect(info["bbox"])]
    )
    assert len(ratios) == 2
    # chromium snaps a picture to whole CSS pixels (80x44 for a 16:9 at this
    # size, ratio 1.82), a ~2% rounding wobble that is not a layout error.
    tol = 0.05 if pdf_engine() == "chromium" else 0.03
    assert abs(ratios[0] - 9 / 16) < tol and abs(ratios[1] - 16 / 9) < tol


def test_one_strings_object_serves_flow_and_card():
    page = card.render_card(_doc(), strings={"stepsCount": "{n} stations"})
    assert "<h2>Stations</h2>" in page
    explicit = card.render_card(_doc(), strings={"stepsCount": "{n} stations", "steps": "Moves"})
    assert "<h2>Moves</h2>" in explicit


def test_a_note_can_say_whose_words_it_is_and_round_trips():
    from paces.model import Note, NoteQuote, loads_document

    doc = _doc(
        notes=[
            "Own words.",
            Note(text="Brace first.", quote=NoteQuote(text="brace <hard>", by="teacher"), authority="said"),
        ]
    )
    again = loads_document(dumps_document(doc))
    assert again.notes[0] == "Own words."
    assert again.notes[1] == doc.notes[1]
    page = card.render_card(again)
    assert '<p class="note">Own words.</p>' in page
    assert "<span>Your coach</span> Brace first." in page
    assert "brace &lt;hard&gt;" in page


def test_note_labels_follow_authority_and_a_bad_strings_table_does_not_crash():
    from paces.model import Note, NoteQuote, validate_document

    applied = Note(text="Rule.", quote=NoteQuote(text="q", by="teacher"), authority="applied")
    drafted = Note(text="Draft.", authority="drafted")
    doc = _doc(notes=[applied, drafted])
    page = card.render_card(doc)
    assert "<span>Your coach, general rule</span>" in page and "<span>Drafted</span>" in page
    assert "<span>" not in card.render_card(doc, strings={"noteBy": "Coach"}).split("Notes")[1].split("Rule.")[0]
    bad = _doc(notes=[Note(text="x", authority="said"), Note(text="y", quote=NoteQuote(text="q", by="teacher"), authority="drafted")])
    assert len([i for i in validate_document(bad) if "/authority" in i]) == 2
