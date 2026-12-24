---
name: captions
description: Add subtitles or captions to a video with EffectCraft, from an SRT/VTT file, a transcript or the video's own speech, in any language including Arabic and other right-to-left scripts. Use when the user wants captions, subtitles, word-by-word or TikTok/Reels style text, burned-in text of what is said, or to fix caption timing, look or position.
argument-hint: "[video or .ecproj] [captions file]"
---

# Captions with EffectCraft

Scripts are in `${CLAUDE_PLUGIN_ROOT}/scripts`. Captions are part of the edit plan, so read `${CLAUDE_PLUGIN_ROOT}/skills/edit-video/references/edit-plan.md` for the format. They become **one text layer** with a keyframe per caption, so the user can restyle all of them at once in EffectCraft.

## 1. Get timed text

- **SRT or VTT file:** use it.
- **No file, speech in the video:** if the Majed video plugin is installed, follow "Someone talking" in `${CLAUDE_PLUGIN_ROOT}/skills/edit-video/references/majed-video.md`. It gives word timing and checks for Whisper's invented sentences. Otherwise look for a transcriber (`whisper`, `whisper-cli`, `mlx_whisper`, `whisperx`); if there is none, ask before installing one, or ask the user for an SRT. Never invent the words or guess timing from a plain transcript.
- **Cut first, transcribe after.** Captions follow the finished video, not the raw footage. Build the edit without captions, export its sound with `render.py F.ecproj --preset audio`, and transcribe that.
- Read the transcript and correct obvious mistakes in names and terms. Tell the user which words you were unsure of.

## 2. Check it

`captions.py FILE.srt` reports captions that overlap or go by too fast (over 20 characters a second). Fix by merging or extending captions, not by shortening what was said. `--max-words 4 -o short.srt` splits them for social video; it divides time by length. With word timing (a .json file) `maxWords` splits on the real words instead, and `highlight` can colour each word as it is said, right-to-left text included.

## 3. Add them

Just captioning a finished video? Make a plan with that video as the only clip, at its own size and frame rate (from `probe.py`):

```json
{"name": "Interview captioned", "size": [1920, 1080], "fps": 25,
 "clips": [{"file": "interview.mp4"}],
 "captions": {"file": "interview.srt", "style": "box"}}
```

| Where it goes | Good settings |
|---|---|
| Reels, TikTok, Shorts | `"maxWords": 4, "pop": true, "style": "outline"`, and `"highlight": "#ffd400"` with word timing |
| YouTube, interviews, courses | `"style": "box"` |
| Clean footage, film look | `"style": "shadow"` |

Then build, and look at several captions with `ec.py frames`, including the longest one and one over the brightest shot. Check they do not cover faces, titles or text in the footage; move them with `y`. On vertical video keep `y` between about 0.25 and 0.75, because apps draw buttons over the top and bottom.

## Right-to-left text

Direction is set automatically. If a file mixes languages, the whole layer is right to left; look at captions that contain Latin words or numbers. The default font falls back to a system Arabic face. For a specific look set `font` to an installed family, and check it is there with `ec.py fonts NAME`.

## Changing captions later

Change the SRT or plan and rebuild. If the project has hand edits, change the layer instead: `ec.py props F.ecproj Captions` shows its properties, and `layer.setText` with `{"layer": "Captions", "size": 80}` restyles it.
