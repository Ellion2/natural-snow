---
name: natural-snow
description: Add natural falling snow to a finished video clip with code (no generation credits), and hide the join between a clip and its AI extension. Use whenever snow disappears, stops or changes partway through a shot or after a video extension; when the user asks to add, match, thin out or fix snow (or ash, dust, light sleet) over footage; when added snow looks fake, "laid over", cartoony, too dense or all one size; or when a seam between a take and its extension is noticeable in colour, camera movement or sound. Not for prompting a video model to generate snow.
---

# Natural snow over finished footage

Made from the Shelosh "boots" shot: a 14 s take had light snow, its extension came back with none. Eight versions were needed. The lessons below are the notes that fixed it, so start from them instead of rediscovering them.

The goal is that nobody notices the snow. If a viewer notices it, there is too much.

## Needs

Python 3.10+ with `numpy` and `opencv-python`, and `ffmpeg` + `ffprobe` on the PATH. Check these before starting. If something is missing, say what it is and ask before installing it.

## Order of work

1. **Look at the real snow first.** If any part of the footage already has snow, study it at 1:1: how many flakes, how faint, how fast, which way, how blurred. That is the target. Match it, don't improve on it.
2. **Hide the join** if there is one (`scripts/join.py`), before adding any snow, so the snow runs unbroken across the seam.
3. **Describe the scene's depth** in a small JSON spec (format at the top of `scripts/snow.py`): horizon line, far bank or house walls as rough polygons, and the one subject snow must pass behind and in front of. Read a frame, note pixel coordinates.
4. **Preview a still:** `python snow.py spec.json --preview 3.0` (about 5 s). Look at all three pictures. `_depth.png`: is the subject cleanly red, are far things far? `_snow_only.png` (brightened ×3): sparse, mixed sizes, streaks in differing directions?
5. **Test 1-2 s** with `--range`, then render in full. About 0.4 s per frame at 1470×630 on a laptop, so run a full shot in the background.
6. **Check the printed line:** flakes leaping inside the picture should be 0; coverage about 0.1-0.3% for light snow. Then ask the user to play it. Stills cannot show whether the motion feels right, so say you haven't judged that.

Write each version to a new file name. Never overwrite the source clip.

## What makes snow look fake, and the fix

| The user says | Cause | Setting |
|---|---|---|
| "laid over", "stickers", "all circles" | No depth; one size; drawn on top | `regions`, `subject`, `horizon` |
| "nothing falls behind the boots" | Subject not cut out, or wrong distance | `subject` polygons or `mask`, `depth` |
| "straight diagonal line" | Constant wind | `wind` up, `drift` nearer 0 |
| "equally sharp everywhere" | No focus falloff | Built in; check `subject.depth` |
| "too dense" | Added snow always starts too dense | `density` down by half, then `close` |
| "too visible" | Brighter than the shot's own light | `strength` down; set `snow_color` |
| "flakes vanish halfway across" | A flake changed side of the subject | Built in: each flake keeps its side for life |
| "snow slides over the picture" | Camera sway not followed | `track: true` |
| "it starts at the cut" | Hard start | `start` ~0.5 s before the seam, `fade_in` ~1.1 |

When unsure, take snow away. Far flakes should be almost unnoticeable, near ones the rarest of all (`close` 4-6).

## Hiding the join

`python join.py A.mp4 B.mp4 joined.mp4 --bed 3.4 7.4`

Viewers catch a seam by four changes at once, so all four need carrying across:
- **Snow:** starts fading in before the seam, while the old snow is still falling.
- **Camera:** the first take's drift dies away over half a second; it must not stop dead.
- **Colour:** tones matched to A's last frame. The first frame of an extension is the same picture, so the difference can be measured exactly.
- **Sound:** wind arrives 1.5 s before the picture changes, and one steady bed runs under both. `--bed` must be ambience only: listen for speech first.

Use the seam time it prints for the spec's `start` (seam minus 0.5).

## Limits, to state plainly

- A subject that **moves** needs a video mask (`subject.mask`, white on black, same frame count) from a cut-out tool. A drawn outline only follows camera sway.
- Tracking handles sway and gentle pans, not strong zooms, orbits, or a clip with cuts in it. Do each shot separately.
- It adds falling snow only. It does not settle on the ground or on shoulders.
- Light snow only; a blizzard needs fog and lost contrast as well.

## Example

`examples/boots.json` is the spec that recreates the look of the approved shot. The film clip itself is not included, so use the file as a pattern for your own numbers.
