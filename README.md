# effectcraft-video

A Claude Code plugin that edits video with [EffectCraft](https://github.com/storytold/effectcraft). Describe the video you want; Claude looks at your footage, writes an edit plan, builds a real EffectCraft project, checks frames, and exports. You can open the project in EffectCraft and carry on by hand at any time.

> effectcraft-video is an independent plugin. It is not affiliated with or endorsed by EffectCraft, ArtCraft, Majed video, or Majed Alzaabi. All product and project names belong to their respective owners.

<div dir="rtl">

**بالعربي:** بلقن لـ Claude Code يمنتج الفيديو داخل EffectCraft. توصف الفيديو اللي تبيه، وكلود يشوف مقاطعك، يقص ويركّب الكابشن والعناوين والمؤثرات والألوان، ويصدّر. المشروع يبقى قابل للتعديل بيدك. يشتغل على الماك.

</div>

Also available free on [Agensi](https://www.agensi.io/skills/effectcraft-video-arabic-caption-video-editing).

## Install

In the Claude app: **Settings > Plugins > Add > Add marketplace**, paste `Mohammad-Abaalkhail/effectcraft-video`, then add **effectcraft-video**.

Or in a terminal:

```bash
claude plugin marketplace add Mohammad-Abaalkhail/effectcraft-video
claude plugin install effectcraft-video@effectcraft-video
```

Then open a new session and describe the video you want.

> Early version (0.3): tested end to end with generated clips, not yet with a wide range of real footage. Please open an issue if something looks wrong.

## Skills

| Skill | Ask for |
|---|---|
| `/effectcraft-video:edit-video` | "Make a 30-second vertical reel from these clips with this music" |
| `/effectcraft-video:captions` | "Add subtitles from this SRT", "TikTok-style captions" (Arabic and other right-to-left text included) |
| `/effectcraft-video:motion-graphics` | "Animated lower third for Sara Ahmed", "logo reveal", "transparent overlay" |
| `/effectcraft-video:color-and-effects` | "Give it a warm film look", "blur this licence plate", "stabilise this shot" |

Claude also picks the right one when you just describe what you want.

## Together with Majed video

If you also have [Majed video](https://github.com/majedphotos/video-ad-editor) (free, MIT, by Majed Alzaabi), the two work as one: its engine picks the best moments, finds the beat, transcribes Arabic speech and converts iPhone HDR, and the result opens as an EffectCraft project with colour, effects and word-by-word captions. `scripts/majed.py` finds the installed copy and runs it. Nothing is copied, so its updates keep reaching you. Without it everything else still works.

Cutting on the beat needs numpy and scipy; transcribing needs Whisper (its model is about 1.4 GB). Claude asks before installing them, into `~/.local/share/effectcraft-video`.

## You need

- **EffectCraft** with `effectcraft-cli` in `~/.local/bin`, on your PATH, or inside `/Applications/EffectCraft.app` (or set `EFFECTCRAFT_CLI`). Tested with 0.26 and 0.27 on macOS.
- **ffmpeg** (`brew install ffmpeg`) and **Python 3.9+**. No Python packages.
- For captions from speech, Whisper (see above). Not needed if you have an SRT.

EffectCraft's MCP server is optional. With it, Claude can also try things interactively; the plugin's own scripts do not depend on it.


## Layout

- `scripts/`: `probe.py` (look at footage), `build_edit.py` (plan to project), `ec.py` (preview, inspect, adjust), `captions.py`, `majed.py` (Majed video's engine), `render.py` (export and check)
- `skills/`: what Claude reads for each kind of request
- `references/engine-notes.md`: EffectCraft behaviour worth knowing
- `tests/smoke.py`: end-to-end check with generated clips, about 10 seconds. Run it after updating EffectCraft.

## Limits

- Silence detection finds pauses, not meaning. Check talking cuts by ear.
- Speed changes shift the pitch of a clip's sound.
- Graded or effect-heavy edits export slower than real time. Exports over 5 minutes are made in parts, so an interrupted one carries on where it stopped.

## Licence

MIT. EffectCraft, ffmpeg, Whisper and Majed video are separate projects with their own licences; this plugin runs them if you have them and includes none of their code.

Majed video, by Majed Alzaabi, is an optional external dependency licensed under MIT. This plugin does not include Majed video code; it only runs an installed copy when available. EffectCraft, ffmpeg, and Whisper are also separate projects with their own licences and are not included in this plugin.
