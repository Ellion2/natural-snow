# natural-snow

A Claude skill that adds falling snow to a finished video clip with code, and hides the join between a clip and its AI extension. It uses no video generation credits.

![The paths of the snowflakes in three versions](media/snow_paths.jpg)

*Half a second of falling snow, with the flakes brightened so you can see their paths. In the finished shot they're much fainter.*

I made it for a shot of a drowned man's boots in my film *Shelosh*. Halfway through, the AI's snow just stopped. The skill holds everything Claude and I learned getting it back.

## What it does

- **Depth:** every flake has a distance. Far ones pass behind your subject, near ones in front. The subject can be anything, still or moving.
- **Wind:** gusts, stalls and spirals, so nothing falls in one straight line.
- **Focus:** near your subject flakes are sharper, far away they blur.
- **Camera:** the snow follows handheld sway and gentle pans.
- **The join:** matches colour, eases the camera to a stop and brings the sound in early.

The main lesson: if you notice the snow, there's too much of it.

## Install

**Claude Code:** copy the `natural-snow` folder into your skills folder:

- Mac / Linux: `~/.claude/skills/`
- Windows: `C:\Users\YOU\.claude\skills\`

**Claude app:** download [natural-snow.skill](natural-snow.skill) and upload it where you manage your skills.

You also need Python 3.10 or newer, [ffmpeg](https://ffmpeg.org/download.html), and two Python packages:

```
pip install -r requirements.txt
```

## Use

Ask Claude something like:

> Add light falling snow to clip.mp4. Some should pass behind the man on the left. Show me a test frame first.

> This clip and its extension don't match at the cut. Hide the join, then carry the snow across it.

You can also run the scripts without Claude. The settings are explained at the top of [snow.py](natural-snow/scripts/snow.py), [mask.py](natural-snow/scripts/mask.py) and [join.py](natural-snow/scripts/join.py).

```
python natural-snow/scripts/join.py A.mp4 B.mp4 joined.mp4
python natural-snow/scripts/mask.py clip.mp4 outlines.json clip_mask.mp4
python natural-snow/scripts/snow.py spec.json --preview 3.0
python natural-snow/scripts/snow.py spec.json
```

## Limits

- It's an early version. So far it has been tested on four shots, all from the same film and on one Windows laptop: a pair of boots, a man poling a raft, a man walking through a village, and a wide view of the village.
- Someone who moves has to be cut out first. `mask.py` does that from a few rough outlines, which Claude can draw. Busy, dark backgrounds need more outlines than plain ones, and thin things like ropes and poles get missed.
- Snow barely shows against a pale sky. Wide views need more of it than close ones.
- It handles gentle camera movement, not fast zooms, orbits or clips with cuts in them.
- Light snow only. It doesn't settle on the ground or on people.

## License

[MIT](LICENSE). The code is free to use and change. The film images in `media` are not covered by that license.
