# paces.landmarks

A `subject_locator` built from landmarks the caller already holds.

`paces.pose:rtmlib_pose` detects people from the video itself. A caller that
already has landmarks for the media (from its own pose pass, in its own store)
should not run detection twice: [`from_landmarks()`](#paces.landmarks.from_landmarks) turns what it has into a
locator that follows the ADR-0005 §3 contract, so `derive` crops without
re-detecting:

```default
derive_document(doc, media=..., doc_path=..., subject_locator=from_landmarks(samples))
```

The landmarks are *evidence*, never a crop: this module only boxes them (the
bounding box of each person’s points, plus an optional `margin`). Resolving
the one static box per excerpt window stays the core’s
[`resolve_crop_box()`](paces.derivation.html.md#paces.derivation.resolve_crop_box), exactly as for any locator.

Producing the landmarks is the caller’s analysis and out of scope here.

### Functions

| [`from_landmarks`](#paces.landmarks.from_landmarks)(landmarks, \*[, kind, margin, ...])   | A `subject_locator` that boxes landmarks the caller supplies.   |
|-------------------------------------------------------------------------------------------------------|-----------------------------------------------------------------|

### Classes

| [`LandmarkLocator`](#paces.landmarks.LandmarkLocator)(\*, landmarks[, kind, ...])   | The locator [`from_landmarks()`](#paces.landmarks.from_landmarks) returns: callable per the seam contract.   |
|------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------|

### *class* paces.landmarks.LandmarkLocator(`*`, landmarks, kind='points', margin=0.0, min_points=1)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

The locator [`from_landmarks()`](#paces.landmarks.from_landmarks) returns: callable per the seam contract.

`landmarks` is a `Landmarks` table, or a callable taking the
[`LocateQuery`](paces.derivation.html.md#paces.derivation.LocateQuery) and returning one (for landmarks the
caller reads lazily from its own store, one window at a time).

#### *property* locator_name *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)*

The policy identity the crop recipe records. A table’s content digest is
in it, so changed landmarks re-locate rather than silently reusing a box
measured from other data; a callable names itself.

### paces.landmarks.from_landmarks(landmarks, `*`, kind='points', margin=0.0, min_points=1)

A `subject_locator` that boxes landmarks the caller supplies.

* **Parameters:**
  * **landmarks** – `{t_s: persons}` or `[(t_s, persons), ...]` (see
    `Landmarks`), or a callable `LocateQuery -> that` for lazy
    lookup. Only samples inside the excerpt window are used.
  * **kind** ([`Literal`](https://docs.python.org/3/library/typing.html#typing.Literal)[`'points'`, `'boxes'`]) – `"points"` (each person is `(x, y)` landmark points, boxed by
    their extent) or `"boxes"` (each person is an `(x, y, w, h)`).
  * **margin** ([`float`](https://docs.python.org/3/builtins/functions.html#float)) – fraction of a person’s box added on every side; the core’s crop
    policy pads again, so the default is none.
  * **min_points** ([`int`](https://docs.python.org/3/builtins/functions.html#int)) – a person with fewer finite points is ignored.
* **Return type:**
  [`LandmarkLocator`](#paces.landmarks.LandmarkLocator)

Returns `None` (no crop, the honest answer) for a window with no usable
sample.

```pycon
>>> loc = from_landmarks({1.0: [[(10, 20), (30, 60)]]})
>>> q = LocateQuery("m.mp4", 0.0, 2.0, 100, 100, "s")
>>> loc(q).samples
((1.0, ((10, 20, 20, 40),)),)
```
