---
name: color-and-effects
description: Colour grade footage and apply visual effects in EffectCraft - correct exposure and white balance, match shots, cinematic looks, film grain, glow, glitch, camera shake, speed ramps, freeze frames, green screen, stabilising shaky footage, and blurring a face, plate or logo. Use when the user wants a video to look better or different, asks for a specific effect, or wants part of the picture keyed, hidden or stabilised.
argument-hint: "[.ecproj or video] [look or effect]"
---

# Colour and effects with EffectCraft

Scripts are in `${CLAUDE_PLUGIN_ROOT}/scripts`. Read `${CLAUDE_PLUGIN_ROOT}/references/engine-notes.md` before writing commands. For a bare video, first make a one-clip project with an edit plan (the `edit-video` skill).

Always compare before and after at the same times with `ec.py frames`, and keep the original project: save trials with `--save-as`.

## Colour

1. **Correct each clip first**, using `grade` on the clip in the edit plan. Look at the frame, and read numbers with `ec.py levels F.ecproj 1 4 8`: a normal scene averages roughly 0.35-0.55, with dark near 0 and bright below 1. If one of red, green and blue is clearly off in something that should be grey or white, adjust `temperature` and `tint`.
2. **Match neighbouring shots.** Compare `levels` either side of each cut; bring brightness together with `exposure`, then colour.
3. **Then one look for everything**, in the plan's top-level `grade`. Start at `intensity` 40-60; 100 is heavy. Check skin first.

Small moves are enough: `exposure` ±0.3, others ±10-25. EffectCraft does not convert HDR phone footage (flagged by `probe.py`), so it looks washed out. Convert it first with `majed.py hdr plan.json` if the Majed video plugin is installed; do not try to fix it by grading.

## Effects

Find any effect with `ec.py effects NAME`, apply it with `effect.apply`, and read its settings with `ec.py props F.ecproj LAYER effects`. For an effect over everything below it, add an adjustment layer: `layer.newAdjustment` `{"name": "FX"}`, limited in time with `layer.timing` `{"layers": ["FX"], "in": 2, "out": 3}`.

These were run and checked in EffectCraft 0.26:

| Effect | How |
|---|---|
| Film look | adjustment layer; `ec.color.lumetri` with `effects/#1/creative/look` 2 and `effects/#1/vignette/vignetteAmount` -2; then `ec.noise.addgrain` with `effects/#2/preset` 1 |
| Camera shake | scale the clip up about 5% so edges stay hidden, then `prop.setExpression` on `transform/position`: `wiggle(8,14)` |
| Glitch | short adjustment layer with `ec.distort.wavewarp`: `waveType` 1, `direction` 0, `width` 60; expressions on `height` `posterizeTime(12); random(0,60)` and `phase` `posterizeTime(12); random(0,360)`. 0.2-0.4 s is plenty. It shows black at the sides, so scale the clip up or accept it |
| Blur a face, plate or logo | adjustment layer; `layer.addMask` `{"layer": "FX", "shape": "ellipse", "rect": [x, y, w, h]}`; `masks/#1/feather` `[30, 30]`; `ec.blur.gaussian` with `blurriness` 40 or more |
| Speed ramp | `layer.enableTimeRemap`, then key `timeRemap` (value = source second) with `"timeBase": "comp"` |
| Freeze frame | `time.set`, then `layer.freezeFrame` holds that frame for the whole layer. To freeze partway, `edit.splitLayer` at that time first and freeze the later part |
| Green screen | `ec.keying.keylight` with `effects/#1/screenColour` sampled from the actual backdrop; background on the layer below. Check edges and hair at full size |
| Stabilise | `track.warpStabilizer` `{"layer": NAME, "wait": true}`. It crops in; check the edges |

**Hiding someone's identity** needs care: the blurred area does not follow movement by itself. Key the adjustment layer's `transform/position` (which starts at the centre of the frame) so the area travels with them, then check frames through the entire time they are visible, at least two a second. Use a strong blur, and tell the user to watch that section themselves before publishing.

Effects add render time, colour grading most of all. Prefer one adjustment layer over the same effect on every clip.
