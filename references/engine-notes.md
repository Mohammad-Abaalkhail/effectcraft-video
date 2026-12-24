# EffectCraft notes

EffectCraft works like After Effects: compositions, layers, keyframes, effects, expressions. It is young software (its own estimate is about 45% ready for real work), so **look at frames after every change** instead of trusting that a command did what its name says. Checked on 0.26 and 0.27.

## Running commands

Everything in the app is a command with an id and JSON parameters. `ec.py run F.ecproj steps.json` runs a list in order and saves; if one fails, nothing is saved.

- Find commands and their parameters: `ec.py commands layer.new`. Unknown parameters are rejected with the accepted list.
- Refer to a layer by name, by id (a number), or `"#1"` for the top one. Two layers from the same file get names like `clip.mp4` and `clip.mp4 2`, so use ids or rename them.
- `ec.py show` lists layers. `ec.py props F.ecproj LAYER [filter]` lists every property path with its value.

## Traps

- **Menus take a number**, not the label: `effects/#1/creative/look` is `5`, not `"EC Teal & Orange"`. `ec.py props` prints the numbers.
- **Keyframe time is layer time** unless you pass `"timeBase": "comp"`. They differ when the layer does not start at 0 or its speed changed. `keys.setEase` only takes layer time: read it from `prop.get` as `layerTime`.
- **`layer.timing`** `in`/`out` trim; `start` is where second 0 of the source would sit, so `start = in - source_in / speed`. `layer.timeStretch` `percent` is duration: 50 = twice as fast.
- **Vertical video in a horizontal frame** (and the reverse): `layer.transform` with `op` `fitWidth` or `fitHeight`; there is no "fill". The larger scale of the two covers the frame.
- Effects are numbered in the order applied: `effects/#1/...`, `effects/#2/...`.
- New layers go above the selected layer. Set the order with `layer.arrange` `{"layers": [...], "to": "front"}`.
- Positions are pixels from the top left. Point text sits on its baseline.
- Sound level is `audio/levels` `[left, right]` in dB. Speed changes also shift pitch.
- An effect that blurs or shifts a whole-frame adjustment layer pulls black in from the edges. Put `ec.stylize.motiontile` first with `mirrorEdges` true and `outputWidth` or `outputHeight` 130.

## Using EffectCraft's MCP tools as well

If tools such as `render_preview` and `set_property` are connected, they are handy for experiments. They hold their own copy of the project in memory: open the file, work, and **save before** running any script on it; reopen it after a script changed it.

On EffectCraft 0.27 and later, a session without the app window cannot open or save files unless the server was started with `--automation-read-root` and `--automation-write-root`. If you see "outside the automation roots", use the scripts. To work in the user's open window on 0.27, they allow it under Settings > AI Agents; older versions used `--bridge`.

Do not have the app and a script change the same file at once. Ask the user to save and close it first, or write to a new file with `--save-as`.
