# Motion graphics recipes

Each was run and checked in EffectCraft 0.26. Put the steps in a JSON list and apply with `ec.py run F.ecproj steps.json`. Sizes assume 1920x1080; adjust positions to the composition.

## Animated title

```json
[{"command": "layer.newText", "params": {"text": "MAKE IT MOVE", "name": "Title", "size": 160, "style": "Bold", "fill": "#ffffff", "justify": "center", "position": [960, 590]}},
 {"command": "layer.applyTextPreset", "params": {"layer": "Title", "preset": "fadeUpCharacters"}}]
```

Presets: `typewriter`, `fadeUpCharacters`, `bounceInWords`, `trackingIn`, `scramble`, `blurIn`, `jitter`, `dropInLines`. Move the start with `layer.timing` `{"layers": ["Title"], "in": 0.5, "out": 4}`.

## Move something in, with easing

```json
[{"command": "prop.addKey", "params": {"layer": "Title", "path": "transform/position", "time": 0, "timeBase": "comp", "value": [960, 760]}},
 {"command": "prop.addKey", "params": {"layer": "Title", "path": "transform/position", "time": 0.5, "timeBase": "comp", "value": [960, 590]}},
 {"command": "keys.setEase", "params": {"layer": "Title", "path": "transform/position", "time": 0, "side": "out", "speed": 0, "influence": 30}},
 {"command": "keys.setEase", "params": {"layer": "Title", "path": "transform/position", "time": 0.5, "side": "in", "speed": 0, "influence": 75}}]
```

`keys.setEase` counts time from the start of the layer's source, not the composition. They are the same for a layer whose start is 0.

## Light sweep across text or a logo

Apply `ec.generate.cclightsweep`. Set `effects/#1/width` 90 and `effects/#1/sweepIntensity` 120, then key `effects/#1/center` from left of the object to right of it over about 1.5 s. It shows best on mid-tone colours; white text cannot get brighter.

## Glow pulse

Apply `ec.stylize.glow`, set `effects/#1/threshold` 20, and key `effects/#1/radius` 5 → 60 → 5 with `effects/#1/intensity` 0.5 → 1.5 → 0.5. Above about 2 the text burns out to white.

## Text filled with video

Put the video layer in the composition, add large bold text named `T`, then:

```json
[{"command": "layer.setTrackMatte", "params": {"layer": "clip.mp4", "matte": "T", "kind": "alpha"}}]
```

## Moving colour background

`layer.newSolid`, then `ec.generate.fourcolor` (set its four colours) and `ec.distort.turbulentdisplace` with `effects/#2/evolution` keyed 0 → 180 over the length. Send it behind with `layer.arrange` `{"layers": ["S"], "to": "back"}`.

## Swing a card in, in 3D

`layer.setSwitch` `{"layers": ["Card"], "switch": "threeD", "value": true}`, then key `transform/rotationY` from -60 to 0 and ease it.

## Shape or box behind text that follows its size

`layer.newShape` `{"kind": "rounded", "name": "Box", "fill": "#000000", "strokeWidth": 0}`, place it below the text, and set expressions with `prop.setExpression`:

- `contents/group/contents/rect/size`: `var r=thisComp.layer("Title").sourceRectAtTime(time,false); [r.width+80, r.height+50]`
- `transform/position`: `var l=thisComp.layer("Title"); var r=l.sourceRectAtTime(time,false); var p=l.toComp([r.left+r.width/2, r.top+r.height/2]); [p[0],p[1]]`

## Templates: change text and remove the background

`ec.py show` lists the layers. Text layers are named after their placeholder text.

```json
[{"command": "layer.setText", "params": {"layer": "Alex Rivera", "text": "Sara Ahmed"}},
 {"command": "layer.select", "params": {"layers": ["Preview Background (delete over footage)"]}},
 {"command": "edit.clear"}]
```

## Place a graphic over an edit

Run on the edit's project. The graphic keeps its transparency and stays editable. Lower thirds from templates sit where captions usually go, so check for overlap.

```json
[{"command": "file.importProject", "params": {"path": "/full/path/lower-third.ecproj"}},
 {"command": "layer.addItem", "params": {"item": "Lower Third", "time": 2.5, "in": 2.5, "out": 7, "index": 1}}]
```

`item` is the composition's name inside the graphic's project (shown by `ec.py show`).
