"""The head cover of the proof-of-concept stylizer, on drawn figures (no video, no models)."""

import importlib
import sys
from pathlib import Path

import numpy as np
import pytest

TOOLS = str(Path(__file__).parents[1] / "docs" / "poc-reference" / "tools")
SHAPE = (480, 854)

# A standing person in centimetres, y down, the middle of the hips at (0, 0). COCO-17 order.
BODY = np.array(
    [
        [0, -72], [-3, -75], [3, -75], [-7, -73], [7, -73],  # nose, eyes, ears
        [-19, -50], [19, -50], [-27, -23], [27, -23], [-30, 2], [30, 2],  # arms
        [-10, 0], [10, 0], [-12, 42], [12, 42], [-13, 84], [13, 84],  # legs
    ],
    dtype=float,
)
HEAD, HEAD_R = np.array([0.0, -74.0]), 12.0
BONES = [(5, 7), (7, 9), (6, 8), (8, 10), (11, 13), (13, 15), (12, 14), (14, 16)]


@pytest.fixture
def st(monkeypatch):
    pytest.importorskip("cv2")
    monkeypatch.syspath_prepend(TOOLS)
    names = ("stylize", "head_regions")
    for name in names:
        monkeypatch.delitem(sys.modules, name, raising=False)
    yield importlib.import_module("stylize")
    for name in names:
        sys.modules.pop(name, None)


def disc(at, r, shape=SHAPE):
    ys, xs = np.ogrid[: shape[0], : shape[1]]
    return (xs - at[0]) ** 2 + (ys - at[1]) ** 2 <= r * r


class Figure:
    """A drawn person: its mask, its keypoints and where its head really is."""

    def __init__(self, *, at=(427, 240), head_at=None, scale=1.5, turn=0, conf=0.9):
        a = np.deg2rad(turn)
        rot = np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]])

        if head_at is not None:
            at = np.asarray(head_at) - HEAD @ rot.T * scale

        def put(p):
            return np.asarray(p, float) @ rot.T * scale + at

        pts = put(BODY)
        self.pose = np.c_[pts, np.full(17, conf)]
        self.head = disc(put(HEAD), HEAD_R * scale)
        assert self.head.any(), "the head must be in the picture"
        self.torso_at = put([0, -20]).astype(int)
        self.mask = self.head.copy()
        for p, q, r in [((0, -45), (0, 0), 20), *((BODY[i], BODY[j], 7) for i, j in BONES)]:
            for t in np.linspace(0, 1, 40):
                self.mask |= disc(put(np.asarray(p) * (1 - t) + np.asarray(q) * t), r * scale)


class FakeTensor:
    def __init__(self, a):
        self.a = a

    def cpu(self):
        return self

    def numpy(self):
        return self.a


class FakeSeg:
    """Stands for the person segmentation: always the same masks."""

    def __init__(self, masks):
        self.masks = FakeMasks(masks) if masks else None

    def predict(self, frame, **kwargs):
        return [self]


class FakeMasks:
    def __init__(self, masks):
        self.data = FakeTensor(np.array(masks, np.float32))


class FakeFace:
    def __init__(self, *box):
        self.bbox = np.array(box, float)


class FakeDetector:
    def __init__(self, find=lambda frame: []):
        self.get = find


class FakeAnime:
    """Stands for the cartoon model: a flat grey tile."""

    def get_inputs(self):
        return [self]

    name = "x"

    def run(self, _, feed):
        return [np.zeros((1, 3, 512, 512), np.float32)]


def render(
    st, monkeypatch, frame, figs, *, poses=None, masks=None, flat_bg=True, faces=(), **kwargs
):
    """The frames ``stylize`` writes for two copies of ``frame``."""
    import cv2

    written = []

    class Capture:
        def __init__(self, path):
            self.at = 0

        def get(self, prop):
            return {
                cv2.CAP_PROP_FPS: 25.0,
                cv2.CAP_PROP_FRAME_COUNT: 2,
                cv2.CAP_PROP_FRAME_WIDTH: frame.shape[1],
                cv2.CAP_PROP_FRAME_HEIGHT: frame.shape[0],
            }[prop]

        def set(self, prop, value):
            self.at = value

        def read(self):
            self.at += 1
            return self.at <= 2, frame.copy()

        def release(self):
            pass

    class Pipe:
        stdin = property(lambda self: self)
        write = staticmethod(written.append)

        def __init__(self, *args, **kwargs):
            pass

        def close(self):
            pass

        def wait(self):
            pass

    monkeypatch.setattr(st.cv2, "VideoCapture", Capture)
    monkeypatch.setattr(st.subprocess, "Popen", Pipe)
    poses = [f.pose for f in figs] if poses is None else poses
    masks = [f.mask for f in figs] if masks is None else masks
    models = (
        FakeSeg(masks),
        None if kwargs.get("face") == "blur" else FakeAnime(),
        # the boxes lie in the frame as it is, not in its quarter turns
        FakeDetector(lambda fr: [FakeFace(*b) for b in faces] if np.array_equal(fr, frame) else []),
        lambda frame: np.array(poses).reshape(-1, 17, 3),
    )
    assert st.stylize(models, "in.mp4", "out.mp4", flat_bg=flat_bg, **kwargs) == 2
    return [np.frombuffer(b, np.uint8).reshape(frame.shape) for b in written]


def textured_frame():
    """Blocks of 12 px, dark and light: detail the painterly pass keeps and a blur removes."""
    ys, xs = np.mgrid[: SHAPE[0], : SHAPE[1]]
    return np.repeat((((xs // 12 + ys // 12) % 2) * 200 + 20).astype(np.uint8)[..., None], 3, 2)


def detail(frame, where):
    return float(frame[..., 0][where].std())


@pytest.mark.parametrize("flat_bg", [True, False])
@pytest.mark.parametrize("turn", [0, 90, 180])
def test_the_body_shows_and_the_head_does_not(st, monkeypatch, turn, flat_bg):
    fig = Figure(turn=turn)
    for out in render(st, monkeypatch, textured_frame(), [fig], flat_bg=flat_bg):
        assert detail(out, fig.head) < 12
        assert detail(out, disc(fig.torso_at, 12)) > 40


def test_the_arms_show_when_raised(st, monkeypatch):
    fig = Figure()
    fig.pose[[7, 8, 9, 10], :2] = [[375, 125], [479, 125], [360, 90], [494, 90]]
    for i, j in ((5, 7), (7, 9), (6, 8), (8, 10)):
        for t in np.linspace(0, 1, 40):
            at = fig.pose[i, :2] * (1 - t) + fig.pose[j, :2] * t
            fig.mask |= disc(at, 10)
    for out in render(st, monkeypatch, textured_frame(), [fig]):
        assert detail(out, fig.head) < 12
        for wrist in fig.pose[[9, 10], :2]:
            assert detail(out, disc(wrist, 8)) > 40


def test_a_close_up(st, monkeypatch):
    fig = Figure(head_at=(427, 240), scale=6)
    for out in render(st, monkeypatch, textured_frame(), [fig]):
        assert detail(out, fig.head) < 12


@pytest.mark.parametrize("flat_bg", [True, False])
def test_a_dancer_without_a_pose_does_not_show(st, monkeypatch, flat_bg):
    fig = Figure(turn=90)
    for out in render(
        st, monkeypatch, textured_frame(), [fig], poses=[], flat_bg=flat_bg
    ):
        assert detail(out, fig.mask) < 20


def test_nobody_found_in_a_kept_background_blurs_the_frame(st, monkeypatch):
    fig = Figure()
    for out in render(
        st, monkeypatch, textured_frame(), [fig], poses=[], masks=[], flat_bg=False
    ):
        assert detail(out, np.ones(SHAPE, bool)) < 20


@pytest.mark.parametrize("turn", range(4))
def test_faces_are_found_whichever_way_up(st, turn):
    """A detector that only knows upright faces, and a face drawn at each quarter turn."""
    upright = np.zeros((*SHAPE, 3), np.uint8)
    upright[100:140, 200:230, 2] = 255  # the face
    upright[90:100, 200:230, 1] = 255  # its hair, above when upright

    def find(frame):
        ys, xs = np.where(frame[..., 2] > 0)
        hy, hx = np.where(frame[..., 1] > 0)
        if hy.max() >= ys.min():
            return []
        return [FakeFace(xs.min(), ys.min(), xs.max() + 1, ys.max() + 1)]

    frame = np.ascontiguousarray(np.rot90(upright, turn))
    everywhere = np.ones(frame.shape[:2], np.uint8)
    boxes = st._faces_any_way_up(FakeDetector(find), frame, everywhere)
    ys, xs = np.where(frame[..., 2] > 0)
    assert boxes == [(xs.min(), ys.min(), xs.max() + 1, ys.max() + 1)]


@pytest.mark.parametrize("found", ["a chair", "the legs"])
def test_a_kept_background_is_blurred_whole_without_a_placed_head(st, monkeypatch, found):
    fig = Figure()
    mask = disc((100, 400), 40) if found == "a chair" else fig.mask & (np.mgrid[:480, :854][0] > 260)
    for out in render(
        st, monkeypatch, textured_frame(), [fig], poses=[], masks=[mask], flat_bg=False
    ):
        assert detail(out, np.ones(SHAPE, bool)) < 20


def test_a_face_in_a_kept_background_is_hidden(st, monkeypatch):
    fig, other = Figure(at=(230, 260)), Figure(at=(620, 260))
    x, y = other.pose[0, :2].astype(int)
    box = (x - 10, y - 13, x + 10, y + 13)
    for out in render(
        st, monkeypatch, textured_frame(), [fig], flat_bg=False, faces=[box]
    ):
        assert detail(out, disc((x, y), 14)) < 12
        assert detail(out, disc(fig.torso_at, 12)) > 40


def test_the_cartoon_face_lies_on_top_of_the_blur(st, monkeypatch):
    fig = Figure()
    x, y = fig.pose[0, :2].astype(int)
    for out in render(
        st, monkeypatch, textured_frame(), [fig], faces=[(x - 11, y - 11, x + 11, y + 11)]
    ):
        assert abs(out[..., 0][disc((x, y), 5)].mean() - 127) < 12  # the grey tile
        assert detail(out, fig.head & ~disc((x, y), 17)) < 20  # around it


@pytest.mark.parametrize("flat_bg", [True, False])
def test_a_mode_that_only_blurs(st, monkeypatch, flat_bg):
    """The same picture as with a cartoon face, without the tile (the fake one is flat grey)."""
    fig = Figure()
    x, y = fig.pose[0, :2].astype(int)
    box = (x - 11, y - 11, x + 11, y + 11)
    blurred, cartoon = (
        render(st, monkeypatch, textured_frame(), [fig], flat_bg=flat_bg, faces=[box], face=face)
        for face in ("blur", "cartoon")
    )
    tile = disc((x, y), 60)
    for only, both in zip(blurred, cartoon, strict=True):
        assert detail(only, fig.head) < 12
        assert detail(only, disc(fig.torso_at, 12)) > 40
        assert (only[~tile] == both[~tile]).all()
        assert (only[disc((x, y), 5)] != both[disc((x, y), 5)]).any()


@pytest.mark.parametrize("face", ["blur", "cartoon"])
def test_the_cartoon_model_is_loaded_when_it_is_used(st, monkeypatch, face):
    from unittest.mock import MagicMock

    fakes = {name: MagicMock() for name in ("ultralytics", "onnxruntime", "insightface.app", "rtmlib")}
    for name, fake in {"insightface": MagicMock(), **fakes}.items():
        monkeypatch.setitem(sys.modules, name, fake)
    _, anime, _, _ = st.load_models(face=face)
    assert fakes["onnxruntime"].InferenceSession.called == (face == "cartoon")
    assert (anime is None) == (face == "blur")


@pytest.mark.parametrize("args, face", [([], "cartoon"), (["--face", "blur"], "blur")])
def test_the_command_line_passes_the_face_on(st, monkeypatch, tmp_path, args, face):
    out = tmp_path / "out.mp4"
    got = []

    def stylize(*_, **kwargs):
        got.append(kwargs["face"])
        out.touch()
        return 1

    monkeypatch.setattr(st, "_cut", lambda *a: Path(a[-1]).touch())
    monkeypatch.setattr(st, "load_models", lambda *, face: got.append(face))
    monkeypatch.setattr(st, "stylize", stylize)
    monkeypatch.setattr(sys, "argv", ["stylize.py", "--out", str(out), *args])
    st.main()
    assert got == [face, face]


def test_the_face_is_one_of_two(st):
    with pytest.raises(ValueError, match="cartoon.*blur"):
        st.stylize((None,) * 4, "in.mp4", "out.mp4", face="none")
    with pytest.raises(ValueError, match="load_models"):
        st.stylize((None,) * 4, "in.mp4", "out.mp4", face="cartoon")


def test_the_cover_gets_the_closed_masks_and_the_upright_faces(st, monkeypatch):
    fig = Figure()
    x, y = fig.torso_at
    seen = []

    def spy(people, poses, faces, **kwargs):
        seen.append((faces, kwargs["area"]))
        return head_cover(people, poses, faces, **kwargs)

    head_cover = st.head_cover
    monkeypatch.setattr(st, "head_cover", spy)
    split = fig.mask.copy()
    split[200:203] = False
    box = (x - 9, y - 9, x + 9, y + 9)
    render(st, monkeypatch, textured_frame(), [fig], masks=[split], faces=[box])
    for faces, area in seen:
        assert faces == [box]
        assert area[200:203][fig.mask[200:203]].any()


def test_the_blur_on_a_cartoon_face_grows_with_the_face(st):
    ys, xs = np.mgrid[: SHAPE[0], : SHAPE[1]]
    stripes = np.repeat((((xs // 30) % 2) * 200 + 20).astype(np.uint8)[..., None], 3, 2)
    everywhere = np.ones(SHAPE, np.float32)
    left = [
        detail(st._blur_bands(stripes, everywhere, *SHAPE, faces), disc((400, 240), 80))
        for faces in ([], [(280, 120, 520, 360)])
    ]
    assert left[1] < 25 < left[0] < detail(stripes, disc((400, 240), 80))
