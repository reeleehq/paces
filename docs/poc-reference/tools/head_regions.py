"""Which pixels of a frame to hide so that no head shows, from body keypoints.

:func:`head_cover` takes what the models found in one frame (person masks, COCO-17
keypoints, face boxes) and returns the region to blur and how strongly. A head is
placed from the keypoints, so it is found whether the person stands, lies or is upside
down, and its size follows the person's size in the picture, so a close-up gets a
larger region and a stronger blur.

What cannot be placed is hidden, not guessed at. A pixel of a person stays visible only
when it lies along the torso or a limb of that same person, and only if their head was
placed; everything else that belongs to a person is covered. With fewer heads placed than
people expected, the people are covered whole for that frame.

It rests on the poses being roughly right, and cannot tell a sure pose that is not: a
skeleton placed upside down on a body, or two people in one mask of whom one has no pose
while a bystander of about their size has one, can leave a head visible. A face box still
covers it when the detector finds the face.

numpy only, no model and no OpenCV, so it is tested on drawn figures.
"""

from typing import NamedTuple

import numpy as np

# COCO-17 indices (kodokan.pose.COCO17_KEYPOINTS)
_HEAD = (0, 1, 2, 3, 4)
_EYES, _EARS, _SHOULDERS, _HIPS = (1, 2), (3, 4), (5, 6), (11, 12)
_LIMBS = ((5, 7), (7, 9), (6, 8), (8, 10), (11, 13), (13, 15), (12, 14), (14, 16))
_ENDS = (9, 10, 15, 16)  # wrists and ankles: the hand or foot goes on past the joint

#: A head keypoint this sure adds a region to hide (low: a doubtful head is hidden too).
HIDE_CONF = 0.1
#: A keypoint this sure may place a head, or keep the body around it visible.
SHOW_CONF = 0.5

#: Radius of the circle that holds a whole head with its hair, in centimetres, and the
#: body lengths that give the scale. Foreshortening only makes a length look shorter, so
#: the longest estimate wins.
_HEAD_CM = 18.0
_LENGTH_CM = {
    "eyes": 6.3,
    "ears": 15.0,
    "shoulders": 38.0,
    "torso": 50.0,
    (5, 7): 28.0,
    (6, 8): 28.0,
    (7, 9): 25.0,
    (8, 10): 25.0,
    (11, 13): 42.0,
    (12, 14): 42.0,
    (13, 15): 42.0,
    (14, 16): 42.0,
}
#: How far from a bone the body may stay visible, in head radii: torso, limb, hand/foot.
_TORSO_REACH, _LIMB_REACH, _END_REACH = 1.2, 0.8, 1.4
#: A head lies within this many head radii of the middle of the shoulders.
_NECK_REACH = 2.5
#: From the middle of the shoulders to the middle of the head: in head radii, and in torso
#: lengths, which hold when the body leans to or from the camera.
_NECK_TO_HEAD, _NECK_TO_HEAD_TORSOS = 1.3, 0.48
#: A head smaller than this part of the largest one is a bystander's, not one of the people.
_BYSTANDER = 0.5
#: A person mask is explained by a pose when it holds this part of the pose's keypoints.
_HOLDS = 0.8
#: Blur sigma in head radii: features the size of an eye or a mouth are gone.
_SIGMA = 0.4
#: A face box spans brow to chin; the head around it is this much larger (half side).
_FACE_TO_HEAD = 1.7


class Head(NamedTuple):
    """A circle that holds one head, in pixels."""

    x: float
    y: float
    r: float


class Cover(NamedTuple):
    """The region to hide in one frame, the blur sigma for it, and how many heads were placed."""

    mask: np.ndarray
    sigma: float
    n_heads: int


def _paint_capsule(mask, a, b, r):
    """Set the pixels of ``mask`` within ``r`` of the segment ``a``-``b``."""
    h, w = mask.shape
    x0, x1 = max(0, int(min(a[0], b[0]) - r)), min(w, int(max(a[0], b[0]) + r) + 2)
    y0, y1 = max(0, int(min(a[1], b[1]) - r)), min(h, int(max(a[1], b[1]) + r) + 2)
    if x0 >= x1 or y0 >= y1:
        return
    ys, xs = np.ogrid[y0:y1, x0:x1]
    dx, dy = b[0] - a[0], b[1] - a[1]
    length2 = dx * dx + dy * dy
    t = 0.0
    if length2 > 0:
        t = np.clip(((xs - a[0]) * dx + (ys - a[1]) * dy) / length2, 0, 1)
    mask[y0:y1, x0:x1] |= (xs - a[0] - t * dx) ** 2 + (ys - a[1] - t * dy) ** 2 <= r * r


def _middle(pose, pair, conf):
    """The midpoint of the ``pair`` of keypoints that are at least ``conf`` sure, or None."""
    ok = [i for i in pair if pose[i, 2] >= conf]
    return pose[ok, :2].mean(axis=0) if ok else None


def _head_radius(pose, conf):
    """The head radius in pixels that the body lengths seen in ``pose`` give, 0 if none."""

    def length(i, j):
        if min(pose[i, 2], pose[j, 2]) < conf:
            return 0.0
        return float(np.hypot(*(pose[i, :2] - pose[j, :2])))

    seen = {k: length(*k) for k in _LENGTH_CM if isinstance(k, tuple)}
    seen |= {
        "eyes": length(*_EYES),
        "ears": length(*_EARS),
        "shoulders": length(*_SHOULDERS),
    }
    neck, hips = _middle(pose, _SHOULDERS, conf), _middle(pose, _HIPS, conf)
    if neck is not None and hips is not None:
        seen["torso"] = float(np.hypot(*(neck - hips)))
    return max(px * _HEAD_CM / _LENGTH_CM[k] for k, px in seen.items())


def _place(pose, conf):
    """The head of ``pose`` from the keypoints at least ``conf`` sure, or None.

    None as well when the head keypoints are too far from the shoulders to be this
    person's: such a pose is not trusted.
    """
    pts = [i for i in _HEAD if pose[i, 2] >= conf]
    r = _head_radius(pose, conf)
    if len(pts) < 2 or r <= 0:
        return None
    x, y = pose[pts, :2].mean(axis=0)
    neck = _middle(pose, _SHOULDERS, conf)
    if neck is not None and np.hypot(x - neck[0], y - neck[1]) > _NECK_REACH * r:
        return None
    return Head(float(x), float(y), r)


def _above_neck(pose, r):
    """Where the spine of ``pose`` points to, as circles for a head of radius ``r``: the head
    is there unless the neck is bent."""
    neck, hips = _middle(pose, _SHOULDERS, SHOW_CONF), _middle(pose, _HIPS, SHOW_CONF)
    if neck is None or hips is None or not (length := np.hypot(*(neck - hips))):
        return []
    up = neck - hips
    return [
        Head(*(neck + up / length * _NECK_TO_HEAD * r), r),
        Head(*(neck + up * _NECK_TO_HEAD_TORSOS), 0.9 * r),
    ]


def _visible(shape, pose, r):
    """The pixels along the sure torso and limbs of ``pose``."""
    out = np.zeros(shape, bool)
    p = pose[:, :2]
    sure = pose[:, 2] >= SHOW_CONF
    neck, hips = _middle(pose, _SHOULDERS, SHOW_CONF), _middle(pose, _HIPS, SHOW_CONF)
    if neck is not None and hips is not None:
        # from below the neck, so that the round end does not reach over the head
        reach, length = _TORSO_REACH * r, np.hypot(*(hips - neck))
        if length > reach:
            _paint_capsule(out, neck + (hips - neck) * reach / length, hips, reach)
    for i, j in _LIMBS:
        if sure[i] and sure[j]:
            _paint_capsule(out, p[i], p[j], _LIMB_REACH * r)
    for i in _ENDS:
        if sure[i]:
            _paint_capsule(out, p[i], p[i], _END_REACH * r)
    return out


def _owned(pose, people):
    """The indices of the person masks that are masks of ``pose``: the one that holds most of
    its sure keypoints, and any other that holds nearly all of them."""
    if not people:
        return set()
    h, w = people[0].shape
    pts = pose[pose[:, 2] >= SHOW_CONF, :2].astype(int)
    pts = pts[(pts[:, 0] >= 0) & (pts[:, 0] < w) & (pts[:, 1] >= 0) & (pts[:, 1] < h)]
    if len(pts) == 0:
        return set()
    held = np.array([np.mean(m[pts[:, 1], pts[:, 0]]) for m in people])
    best = int(np.argmax(held))
    return (
        {best, *np.flatnonzero(held >= _HOLDS).tolist()} if held[best] >= 0.5 else set()
    )


def _count_people(placed):
    """How many people the ``placed`` ``(head, pose)`` pairs are, bystanders not counted.

    Two poses with the same head or the same shoulders are one person found twice. (The same
    hips are not enough: a hip throw brings those of two people together.)
    """

    def same(a, b):
        near = 0.5 * min(a[0].r, b[0].r)
        both = [i for i in _SHOULDERS if min(a[1][i, 2], b[1][i, 2]) >= SHOW_CONF]
        apart = [np.hypot(*(a[1][i, :2] - b[1][i, :2])) for i in both]
        return np.hypot(a[0].x - b[0].x, a[0].y - b[0].y) <= near or (
            bool(apart) and np.mean(apart) <= near
        )

    largest = max((head.r for head, _ in placed), default=0.0)
    out = []
    for one in placed:
        if one[0].r >= _BYSTANDER * largest and not any(
            same(one, other) for other in out
        ):
            out.append(one)
    return len(out)


def _short_side(mask):
    """The shorter side of the bounding box of ``mask``, 0 when it is empty."""
    ys, xs = np.where(mask.any(axis=1))[0], np.where(mask.any(axis=0))[0]
    return min(int(np.ptp(ys)), int(np.ptp(xs))) + 1 if len(ys) else 0


def head_cover(people, poses, faces, *, shape, n_people, area=None):
    """The region to hide in one frame so that no head of ``people`` shows.

    Args:
        people: One mask per person found, each of ``shape``.
        poses: ``(n, 17, 3)`` COCO-17 keypoints ``(x, y, confidence)``, one row per person.
        faces: Face boxes ``(x0, y0, x1, y1)``. A box only ever adds to the region.
        shape: ``(height, width)`` of the frame.
        n_people: How many people the clip shows. With fewer heads placed than this
            (one much smaller than the largest is a bystander's and does not count), all
            of ``area`` is covered. A mask without a placed head is always covered.
        area: The pixels where people are drawn, when that is more than the union of
            ``people`` (closed or widened masks).

    Returns:
        A :class:`Cover`.
    """
    people = [np.asarray(m, bool) for m in people]
    drawn = np.zeros(shape, bool) if area is None else np.array(area, bool)
    for m in people:
        drawn |= m
    poses = np.asarray(poses, float).reshape(-1, 17, 3)
    poses = np.where(np.isfinite(poses).all(axis=-1, keepdims=True), poses, 0.0)

    hidden = np.zeros(shape, bool)
    explained = [np.zeros(shape, bool) for _ in people]  # by the poses of that person
    radii, placed = [], []

    def hide(x, y, r):
        _paint_capsule(hidden, (x, y), (x, y), r)
        radii.append(r)

    for pose in poses:
        doubtful = _place(pose, HIDE_CONF)
        if doubtful:
            hide(*doubtful)
        # The head keypoints can be wrong while the shoulders are right: hide around the neck
        # too, or where the spine points to.
        neck, r = _middle(pose, _SHOULDERS, SHOW_CONF), _head_radius(pose, SHOW_CONF)
        head = _place(pose, SHOW_CONF)
        if neck is not None and r > 0 and head is None:
            hide(*neck, _NECK_REACH * r)
        if head is None:
            continue
        hide(*head)
        for above in _above_neck(pose, head.r):
            hide(*above)
        if owned := _owned(pose, people):
            placed.append((head, pose))
            along = _visible(shape, pose, head.r)
            for i in owned:
                explained[i] |= along
    for x0, y0, x1, y1 in faces:
        hide((x0 + x1) / 2, (y0 + y1) / 2, _FACE_TO_HEAD * max(x1 - x0, y1 - y0) / 2)

    n_heads = _count_people(placed)
    visible = np.zeros(shape, bool)
    if n_heads >= n_people:
        for along in explained:
            visible |= along
        for m, along in zip(people, explained):
            visible &= ~m | along
    unexplained = drawn & ~visible
    if unexplained.any():
        # Whose head this may be is not known, so neither is its size: at most the short side.
        radii.append(_short_side(unexplained) / 2)
    return Cover(hidden | unexplained, _SIGMA * max(radii, default=0.0), n_heads)
