# Edit plan format

JSON. Times are seconds, volumes are dB (0 = unchanged, negative = quieter). File paths are relative to the plan file. Unknown keys are errors, except keys starting with `_`, which you can use for notes.

```json
{
  "name": "Desert trip",
  "size": "vertical",
  "fps": 30,
  "fadeOut": 0.8,
  "clips": [
    {"file": "../drone.mp4", "in": 12.0, "out": 15.5, "focus": [0.6, 0.5]},
    {"file": "../camp.mov", "in": 3.2, "out": 6.0, "transition": "crossDissolve"},
    {"file": "../photo.jpg", "duration": 2.5, "zoom": [1, 1.08]}
  ],
  "audio": [{"file": "../music.mp3", "volume": -8, "fadeIn": 0.5, "fadeOut": 1.5}],
  "titles": [{"text": "Desert trip", "start": 0.3, "end": 2.8}],
  "captions": {"file": "captions.srt", "style": "box"},
  "grade": {"look": "warm film", "intensity": 50}
}
```

## Top level

| Key | Values |
|---|---|
| `name` | project and composition name; also the default file name |
| `size` | `horizontal` 1920x1080 (default), `vertical` 1080x1920, `square` 1080x1080, `portrait` 1080x1350, `4k`, or `[w, h]` |
| `fps` | default 30. Match the main footage: 24, 25, 30, 50, 60 |
| `background` | hex colour behind everything |
| `fadeIn`, `fadeOut` | seconds from/to black for the whole video, clip sound included. Fade music in its own `audio` entry |
| `overlays` | pictures and video on top of the edit, see below |
| `grade` | colour for the whole video, see below |

## `clips`: played in order

| Key | Meaning |
|---|---|
| `file` | video or image |
| `in`, `out` | part of the source to use, in source seconds (default: all of it). `duration` can replace `out` |
| `duration` | how long an image stays (default 4) |
| `speed` | 2 = twice as fast, 0.5 = half speed. `in`/`out` still mean source seconds |
| `reverse` | `true` plays it backwards |
| `fit` | `fill` crops to cover the frame (default), `fit` shows all with bars, `blur` shows all over a blurred copy |
| `focus` | `[x, y]` from 0 to 1: which part of the picture to keep when `fill` crops. `[0.5, 0.5]` is the centre, `[0, 0.5]` the left edge |
| `zoom` | `[from, to]` scale across the clip, 1 or more |
| `volume`, `mute` | the clip's own sound |
| `grade` | colour for this clip only |
| `transition` | how this clip arrives: a name, or `{"type", "duration", "direction"}` |

**Transitions.** `cut` (default), `crossDissolve`, `wipe`, `push`, `whip` (fast blurred push), `zoom`, `dipToBlack`, `dipToWhite`. `direction` is `left`, `right`, `up` or `down` for wipe, push and whip: the way the picture moves. Default durations: 0.5 s; whip 0.3, zoom 0.4. All except cuts and dips overlap the two clips, so each shortens the video by its duration. Clip sound crossfades with the picture. The first clip cannot have one; use `fadeIn`.

## `audio`: music, voice-over, effects

`file`; `start` and `end` in the video; `in` where to start in the file; `volume`; `fadeIn`, `fadeOut`; `loop: true` to repeat; `duck` to lower it under speech: `{"under": "captions", "by": 10}`, or `"under": [[start, end], ...]` in video seconds.

## `overlays`: b-roll, logos, transparent graphics

`file` (video or image; transparency is kept, e.g. PNG or ProRes 4444); `start` and `end` in the video; `in` where to start in the file. Size: `fit` `fill` (default, covers the frame) or `fit`, **or** `width` as a fraction of the frame (0.2 for a logo). `position` `[x, y]` of its centre, 0 to 1. `opacity` 0-100; `fadeIn`, `fadeOut`. Its sound is off unless you give `volume`.

Full-frame footage gets the overall grade; images and transparent graphics do not. `graded: true/false` overrides that. Later overlays sit on top; titles and captions stay above all of them.

## `titles`

`text`, optional `subtitle`, `start`, `end`; `style`: `center` (default), `top`, `lowerThird`; `size` in pixels; `font`, `fontStyle`, `color`, `accent` (lower-third bar); `animation`: `slide` (default), `fade`, `none`, or an EffectCraft text preset: `typewriter`, `fadeUpCharacters`, `bounceInWords`, `trackingIn`, `scramble`, `blurIn`, `jitter`, `dropInLines`. Arabic and Hebrew are laid out right to left, and their lower thirds sit on the right.

## `captions`

`file`: .srt, .vtt, or .json with word timing (Whisper output or Majed video's `caps.json`), timed to the finished video; `highlight`: a colour for the word being said (needs a .json file); `style`: `outline` (default), `shadow`, `box`; `maxWords` splits into short bursts (3-4 suits reels); `pop: true` for a small bounce on each; `size`; `y` height as a fraction of the frame (default 0.70 vertical, 0.86 horizontal); `font`, `fontStyle`, `color`; `offset` seconds to shift them all.

## `grade`

A look name, or an object with any of:

- `look`: `warm film`, `cool night`, `bleach bypass`, `teal & orange`, `faded matte`, `monochrome`; `intensity` 0-100
- `exposure` (stops, about -2 to 2); `contrast`, `highlights`, `shadows`, `whites`, `blacks`, `temperature`, `tint`, `vibrance` (-100 to 100); `saturation` (100 = unchanged)
- `fadedFilm`, `sharpen` (0-100); `vignette` (-5 to 5, negative darkens)
