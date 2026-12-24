"""Stylize a clip into the anime/cartoon look, so the dancer is not recognisable.

Same pipeline as kodokan's `examples/generate_stylized_clips.py` (issue #39 + its
face-privacy ADR), adapted to this project: one dancer, arbitrary crop, and a
STREAMING frame loop so the 2:46 run-through doesn't have to fit in RAM.

    painterly       cv2.stylization(sigma_s=60, sigma_r=.45) at half res
    background      YOLO11n-seg person mask -> two flat colours (wall / floor)   [--bg flat]
    face            RetinaFace (gated to the person mask, 6-frame hold)
                    -> AnimeGANv2 face_paint_512_v2 in a feathered ellipse
                    -> plus a soft blur on top  (BLUR=1: AnimeGAN alone leaks identity)
                    [--face blur: heads are only blurred, no AnimeGAN]
    head cover      body keypoints (RTMPose) + faces found any way up -> head_regions.py:
                    every head is blurred under its anime face, and so is any part of
                    the dancer that the keypoints do not account for
"""

import argparse, os, subprocess, sys
from pathlib import Path

os.environ.setdefault("YOLO_VERBOSE", "False")
os.environ.setdefault("GLOG_minloglevel", "3")
import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling module
from head_regions import head_cover  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
ANIMEGAN = Path.home() / "kodokan_data" / "style_models" / "face_paint_512_v2_0.onnx"
YOLOSEG = Path.home() / "Dropbox/py/proj/t/kodokan/yolo11n-seg.pt"
FF = "ffmpeg"
DEVICE = "mps"
ORT_PROVIDERS = ["CoreMLExecutionProvider", "CPUExecutionProvider"]
BLUR_ANIME_FACES = os.environ.get("BLUR_ANIME_FACES", "1") == "1"
ANIME_EVERY, SEG_EVERY = 12, 2
FACES = "cartoon", "blur"  # AnimeGAN on top of the head cover, or the head cover alone
N_PEOPLE = (
    1  # with fewer heads placed: the dancer blurred whole, or the frame (--bg keep)
)


def _check_face(face):
    if face not in FACES:
        raise ValueError(f"face must be one of {FACES}, not {face!r}")


def load_models(*, face="cartoon"):
    """The models of ``stylize``. With ``face="blur"`` AnimeGAN is not loaded (``None``)."""
    _check_face(face)
    from ultralytics import YOLO
    import onnxruntime as ort
    from insightface.app import FaceAnalysis
    from rtmlib import Body

    seg = YOLO(str(YOLOSEG))
    anime = (
        ort.InferenceSession(str(ANIMEGAN), providers=ORT_PROVIDERS)
        if face == "cartoon"
        else None
    )
    det = FaceAnalysis(
        name="buffalo_l", allowed_modules=["detection"], providers=ORT_PROVIDERS
    )
    det.prepare(ctx_id=0, det_size=(640, 640), det_thresh=0.35)
    body = Body(mode="balanced", backend="onnxruntime", device="cpu")

    def pose(frame):
        """COCO-17 keypoints ``(n, 17, 3)``: x, y, confidence."""
        kpts, scores = body(frame)
        if kpts is None or len(kpts) == 0:
            return np.zeros((0, 17, 3), np.float32)
        return np.concatenate([kpts, scores[..., None]], axis=-1).astype(np.float32)

    return seg, anime, det, pose


# ── per-frame ops (from kodokan) ──────────────────────────────────
def _b1(frame):
    h, w = frame.shape[:2]
    small = cv2.resize(frame, (w // 2, h // 2), interpolation=cv2.INTER_AREA)
    return cv2.resize(
        cv2.stylization(small, sigma_s=60, sigma_r=0.45),
        (w, h),
        interpolation=cv2.INTER_LINEAR,
    )


def _person_instances(fr, seg):
    r = seg.predict(fr, classes=[0], device=DEVICE, verbose=False)[0]
    h, w = fr.shape[:2]
    if r.masks is None:
        z = np.zeros((h, w), np.uint8)
        return z, []
    inst = [
        cv2.resize((m > 0.5).astype(np.uint8), (w, h), interpolation=cv2.INTER_NEAREST)
        for m in r.masks.data.cpu().numpy()
    ]
    union = (
        np.clip(np.sum(inst, axis=0), 0, 1).astype(np.uint8)
        if inst
        else np.zeros((h, w), np.uint8)
    )
    return union, inst


def _flat_bg(frames, seg):
    h, w = frames[0].shape[:2]
    acc = np.zeros((h, w, 3), np.float32)
    cnt = np.zeros((h, w), np.float32)
    for f in frames:
        bgm = _person_instances(f, seg)[0] == 0
        acc[bgm] += f[bgm]
        cnt[bgm] += 1
    cnt[cnt == 0] = 1
    bg = acc / cnt[..., None]
    rowcol = np.median(bg, axis=1)
    lo, hi = int(h * 0.30), int(h * 0.78)
    hy = lo + int(np.argmax(np.linalg.norm(np.diff(rowcol, axis=0), axis=1)[lo:hi]))
    wall = np.median(rowcol[int(h * 0.05) : int(h * 0.25)], axis=0)
    floor = np.median(rowcol[int(h * 0.82) : int(h * 0.97)], axis=0)
    flat = np.empty((h, w, 3), np.float32)
    flat[:hy] = wall
    flat[hy:] = floor
    return flat.astype(np.uint8)


def _faces(det, fr, pm):
    h, w = fr.shape[:2]
    big = cv2.dilate(pm, np.ones((25, 25), np.uint8))
    out = []
    for f in det.get(fr):
        x0, y0, x1, y1 = f.bbox.astype(int)
        cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
        if 0 <= cy < h and 0 <= cx < w and big[cy, cx]:
            out.append((x0, y0, x1, y1))
    return out


def _faces_any_way_up(det, fr, pm, upright=None):
    """The boxes of `_faces` on the frame (or `upright`, when they are known) and on its
    three quarter turns, in frame coordinates: the detector is made for upright faces, and a dancer may be lying or
    upside down."""
    h, w = fr.shape[:2]
    back = (  # a point of the frame after k quarter turns (np.rot90) -> where it was
        lambda x, y: (x, y),
        lambda x, y: (w - y, x),
        lambda x, y: (w - x, h - y),
        lambda x, y: (y, h - x),
    )
    out = []
    for k, undo in enumerate(back):
        if k == 0 and upright is not None:
            out += upright
            continue
        turned = [np.ascontiguousarray(np.rot90(a, k)) for a in (fr, pm)]
        for x0, y0, x1, y1 in _faces(det, *turned):
            (ax, ay), (bx, by) = undo(x0, y0), undo(x1, y1)
            out.append((min(ax, bx), min(ay, by), max(ax, bx), max(ay, by)))
    return out


def _anime_face(anime):
    iname = anime.get_inputs()[0].name

    def run(bgr):
        rgb = cv2.cvtColor(cv2.resize(bgr, (512, 512)), cv2.COLOR_BGR2RGB).astype(
            np.float32
        )
        x = (rgb / 127.5 - 1.0).transpose(2, 0, 1)[None]
        y = anime.run(None, {iname: x})[0][0]
        return cv2.cvtColor(
            ((y.transpose(1, 2, 0) + 1.0) * 127.5).clip(0, 255).astype(np.uint8),
            cv2.COLOR_RGB2BGR,
        )

    return run


def _ellipse(shape, box, pad=0.12, feather=0.14):
    h, w = shape
    x0, y0, x1, y1 = box
    m = np.zeros((h, w), np.float32)
    cv2.ellipse(
        m,
        ((x0 + x1) // 2, (y0 + y1) // 2),
        (int((x1 - x0) / 2 * (1 + pad)), int((y1 - y0) / 2 * (1 + pad))),
        0,
        0,
        360,
        1.0,
        -1,
    )
    return cv2.GaussianBlur(m, (0, 0), max(1.0, feather * (x1 - x0)))


def _clamp(box, w, h, pad):
    x0, y0, x1, y1 = box
    bw, bh = x1 - x0, y1 - y0
    return (
        max(0, int(x0 - bw * pad)),
        max(0, int(y0 - bh * pad)),
        min(w, int(x1 + bw * pad)),
        min(h, int(y1 + bh * pad)),
    )


def _blur_bands(comp, bands, h, w, faces=()):
    if bands.max() <= 0:
        return comp
    m = cv2.GaussianBlur(bands, (0, 0), 4)[..., None]
    widest = max((x1 - x0 for x0, _, x1, _ in faces), default=0)
    k = max(9, int(max(min(h, w) * 0.05, widest * 0.6)) | 1)
    return (comp * (1 - m) + cv2.GaussianBlur(comp, (k, k), 0) * m).astype(np.uint8)


def _hide(comp, mask, sigma):
    """Blur the pixels of `mask` with `sigma`; the soft edge lies outside of it."""
    if not mask.any():
        return comp
    feather = 3
    wide = cv2.dilate(mask.astype(np.uint8), np.ones((6 * feather + 1,) * 2, np.uint8))
    m = cv2.GaussianBlur(wide.astype(np.float32), (0, 0), feather)[..., None]
    blurred = cv2.GaussianBlur(comp, (0, 0), max(4.0, sigma))
    return (comp * (1 - m) + blurred * m).astype(np.uint8)


# ── driver ────────────────────────────────────────────────────────────────
def _cut(src, start, dur, vf, out, crf="18"):
    cmd = [FF, "-y"]
    if start is not None:
        cmd += ["-ss", f"{start:.2f}", "-t", f"{dur:.2f}"]
    cmd += ["-i", str(src), "-an"]
    if vf:
        cmd += ["-vf", vf]
    cmd += [
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-crf",
        crf,
        "-preset",
        "veryfast",
        str(out),
    ]
    subprocess.run(
        cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True
    )


def stylize(
    models,
    tmp_src,
    out_path,
    flat_bg=True,
    audio_from=None,
    crf="26",
    *,
    face="cartoon",
):
    """Write the stylized ``tmp_src`` to ``out_path``; the number of frames written.

    ``face`` is what goes on a head: ``"cartoon"`` (AnimeGAN on top of the head cover) or
    ``"blur"`` (the head cover alone).
    """
    _check_face(face)
    seg, anime_sess, det, pose = models
    if face == "cartoon":
        if anime_sess is None:
            raise ValueError('face="cartoon" needs load_models(face="cartoon")')
        anime = _anime_face(anime_sess)
    cap = cv2.VideoCapture(str(tmp_src))
    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

    flat = None
    if flat_bg:
        samples = []
        for i in np.linspace(0, max(0, n - 1), 8).astype(int):
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(i))
            ok, f = cap.read()
            if ok:
                samples.append(f)
        flat = _flat_bg(samples, seg)
        cap.set(cv2.CAP_PROP_POS_FRAMES, 0)

    enc = [
        FF,
        "-y",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "bgr24",
        "-s",
        f"{w}x{h}",
        "-r",
        f"{fps}",
        "-i",
        "-",
    ]
    if audio_from:
        enc += [
            "-i",
            str(audio_from),
            "-map",
            "0:v",
            "-map",
            "1:a?",
            "-c:a",
            "aac",
            "-b:a",
            "96k",
            "-shortest",
        ]
    else:
        enc += ["-an"]
    enc += [
        "-c:v",
        "libx264",
        "-profile:v",
        "main",
        "-pix_fmt",
        "yuv420p",
        "-crf",
        crf,
        "-preset",
        "veryfast",
        "-movflags",
        "+faststart",
        str(out_path),
    ]
    proc = subprocess.Popen(
        enc, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )

    ker = np.ones((7, 7), np.uint8)
    everywhere = np.ones((h, w), np.uint8)
    slot_cache, pm, insts, faces, hold, fi = {}, None, [], [], 0, 0
    while True:
        ok, f = cap.read()
        if not ok:
            break
        if pm is None or fi % SEG_EVERY == 0:
            union, insts = _person_instances(f, seg)
            pm = cv2.morphologyEx(union, cv2.MORPH_CLOSE, ker)
        pmf = cv2.GaussianBlur(pm.astype(np.float32), (0, 0), 2)[..., None]
        styl = _b1(f)
        comp = (
            (styl * pmf + flat * (1 - pmf)).astype(np.uint8)
            if flat is not None
            else styl
        )

        d = _faces(det, f, pm)
        if flat is not None:
            faces_to_hide = _faces_any_way_up(det, f, pm, upright=d)
        else:  # the background is kept: whoever stands in it shows
            faces_to_hide = _faces_any_way_up(det, f, everywhere)
        cover = head_cover(
            insts, pose(f), faces_to_hide, shape=(h, w), n_people=N_PEOPLE, area=pm
        )
        if flat is None and cover.n_heads < N_PEOPLE:
            # The dancer's head was not placed, so it could be anywhere in the frame.
            cover = head_cover([everywhere], [], [], shape=(h, w), n_people=N_PEOPLE)
        # The cartoon face goes on top of the blur, so that its soft rim shows no more of
        # the head than the blur does.
        comp = _hide(comp, cover.mask, cover.sigma)
        fi += 1
        if face == "blur":
            proc.stdin.write(np.ascontiguousarray(comp).tobytes())
            continue
        if d:
            faces, hold = d, 0
        elif hold < 6:
            hold += 1
        else:
            faces = []
        anime_cov = np.zeros((h, w), np.float32)
        for slot, box in enumerate(sorted(faces, key=lambda b: b[0])):
            cx0, cy0, cx1, cy1 = _clamp(box, w, h, 0.6)
            if cx1 - cx0 < 8 or cy1 - cy0 < 8:
                continue
            tile, age = slot_cache.get(slot, (None, 999))
            if tile is None or age >= ANIME_EVERY:
                tile = anime(f[cy0:cy1, cx0:cx1])
                slot_cache[slot] = (tile, 0)
            else:
                slot_cache[slot] = (tile, age + 1)
            a = cv2.resize(tile, (cx1 - cx0, cy1 - cy0))
            ell = _ellipse((h, w), box)
            m = ell[cy0:cy1, cx0:cx1, None]
            comp[cy0:cy1, cx0:cx1] = (a * m + comp[cy0:cy1, cx0:cx1] * (1 - m)).astype(
                np.uint8
            )
            anime_cov = np.maximum(anime_cov, ell)
        if BLUR_ANIME_FACES:
            comp = _blur_bands(comp, anime_cov, h, w, faces)
        proc.stdin.write(np.ascontiguousarray(comp).tobytes())
    cap.release()
    proc.stdin.close()
    proc.wait()
    return fi


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--video")
    ap.add_argument("--start", type=float)
    ap.add_argument("--dur", type=float)
    ap.add_argument("--vf", default="")
    ap.add_argument("--out", required=True)
    ap.add_argument("--bg", default="flat", choices=["flat", "keep"])
    ap.add_argument(
        "--face",
        default="cartoon",
        choices=FACES,
        help="blur: heads are only blurred, without a cartoon face",
    )
    ap.add_argument("--audio", action="store_true")
    ap.add_argument("--crf", default="26")
    a = ap.parse_args()
    tmp = a.out + ".src.mp4"
    _cut(a.video, a.start, a.dur, a.vf, tmp)
    models = load_models(face=a.face)
    n = stylize(
        models,
        tmp,
        a.out,
        flat_bg=(a.bg == "flat"),
        audio_from=tmp if a.audio else None,
        crf=a.crf,
        face=a.face,
    )
    os.remove(tmp)
    print(f"{a.out}  {n} frames  {os.path.getsize(a.out) / 1024:.0f} KB")


if __name__ == "__main__":
    main()
