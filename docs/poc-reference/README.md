# POC reference code and artifacts

*What this is: scripts and data from the session that built the first prototype. **This is not a library and must not be treated as
one** — it is a pile of session tooling, written to be thrown away, kept because the
parameters in it were expensive to find. Read it for the recipes, not the structure.
`../02-technical-recipes.md` explains every one of them.*

Everything ran under `~/.pyenv/versions/3.12.12/envs/p12/bin/python`, from a working directory
containing `source.mp4`.

## `tools/` — the pipeline

| file | what it does | worth keeping? |
|---|---|---|
| `sheet.py` | Labelled contact sheet over a time window — `sheet.py START END STEP OUT.jpg [COLS]`. Every tile stamped with its absolute timestamp. | **Yes.** This is how an LLM looks at video. The timestamps are the whole point. |
| `zsheet.py`, `sheet_crop.py` | Same, cropped to the subject. Written by subagents mid-session to judge a wide shot. | Merge into one tool. |
| `mkclip.py` | Cut + auto-crop + encode one clip as gif/mp4/webp. Holds `crop_box()`: YOLO person boxes → robust percentile envelope → forced aspect → clamp. | **Yes** — `crop_box()` especially. |
| `track.py` | Whole-video person tracking at 5 fps into `boxes.npz`. | **No.** Abandoned: far too slow (>45 min on CPU). Kept as a record of the dead end. |
| `bg.py` | Empty-room plate as an 88th-percentile-per-pixel composite. | Only for *compositing*. Do not use it to *find* the subject — see `../02-technical-recipes.md §7`. |
| `stylize.py` | The anonymisation pipeline, adapted from kodokan and made streaming. Heads are placed from body keypoints by `head_regions.py`. | **Yes**, with the licensing caveat. |
| `build_media.py` / `build_media_styl.py` / `restyle_clips.py` | Batch drivers: manifest → mp4 + gif + poster for every clip. Three generations of the same script. | As a spec for what the render stage does. |
| `shot.py` | Playwright screenshot + console/HTTP error capture. | **Yes.** Verification, and image generation from the page's own CSS. |

## The intermediate representation

| file | what it is |
|---|---|
| `tests/data/clips.json` | The shape of the POC's AST, with invented rows. 15 entries. `src: "RT" \| "BD"` is run-through vs breakdown — the two-passes-over-the-same-material idea in its crudest form. Analysed in `../07-annotation-model.md`. |

The rendered page, its pictures and the media are not part of this repository.
