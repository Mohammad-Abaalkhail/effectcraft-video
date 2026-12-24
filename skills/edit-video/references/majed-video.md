# Working with the Majed video engine

`majed.py` (in `${CLAUDE_PLUGIN_ROOT}/scripts`) finds the installed Majed video plugin and runs its scripts. Start with `majed.py status`. Its messages are in Arabic. WORK is a working folder you create beside the footage; never point it at the footage folder itself.

If a feature is `MISSING`, tell the user in one sentence what would be installed, its size (beats: about 100 MB; speech: a few hundred MB, plus a 1.4 GB model on first use) and why, and wait for a yes before `majed.py setup beats` or `setup speech`.

## Who does the job?

| The user wants | Do |
|---|---|
| A finished Arabic talking reel, with drawn motion scenes and their saved brand look | Hand over to Majed's `video-ad-editor` skill |
| A podcast from several cameras, a motion film from text, a DaVinci or CapCut project | Majed's own skill for it |
| A cover or YouTube thumbnail, including for a video made here | Majed's `thumbnail-video` skill, on the exported file |
| An editable EffectCraft project, colour, effects, keying, stabilising, speed changes | This plugin, using the engine as below |
| Effects or colour on a reel Majed's plugin already made | This plugin, with that file as the only clip |

Say which one you are using in a short sentence. Do not ask the user to choose between plugins.

## Clips without speech, cut to a song

```bash
majed.py run 12_montage.py WORK scan CLIPS_FOLDER --shot 1.5
majed.py run 12_montage.py WORK sheet                        # numbered picture of the chosen moments: view it, show it
majed.py run 12_montage.py WORK drop 4 11                    # or keep 1 2 5, or undo
majed.py run beat.py SONG --out WORK/beats.json --click      # needs setup beats
majed.py run 12_montage.py WORK plan --dur 30 --shot 1.5 --beats WORK/beats.json
majed.py montage WORK --out WORK/plan.json --music SONG --transition whip
```

- Without the beat tools, `plan --bpm 96` works if the user knows the tempo. Without any music, leave both out.
- `--on accents` in the `plan` step cuts on strong beats only. Ask the user to listen to the `--click` file when the tempo looks doubled or halved.
- `montage` puts the transition only on cuts that land on a strong beat, centred on it; `--everywhere` puts it on all. Fewer is usually better.
- The timing now sits on the beat. In `plan.json` you can freely change `focus`, `fit`, `grade`, titles and captions. Changing `in`, `out`, `speed`, the order, or adding a transition moves every later cut off the beat; change it in the `plan` step instead.

## Someone talking

```bash
majed.py transcribe WORK --video VIDEO                       # needs setup speech; minutes long, run in the background
majed.py run 02a_whisper_check.py WORK                       # add --fix if it reports invented or missing speech
# correct WORK/fixes.json: spelling and names only, and keep the number of words in every line
majed.py run 02_captions.py WORK
majed.py run 10_script_edit.py WORK show                     # show the user all of it; ask what to remove
majed.py run 10_script_edit.py WORK drop 3 7                 # repeated takes: usually the first is the mistake
majed.py talk WORK --out EDIT/plan.json --highlight "#ffd400"
```

- `talk` makes one clip per sentence, alternates the framing slightly (`--punch 1.08`, `--punch 1` turns it off) so cuts look intended, and brings captions with word timing.
- Add b-roll or graphics with `overlays`, music with `duck`, then build as usual. Do not add overlapping transitions between sentences: they shorten the video and the captions would drift. Use `dipToBlack` or none.
- To remove a sentence later, go back to `10_script_edit.py`, then run `talk` again with `--force`. That rewrites the plan, so keep a note of what you added.
- For `--size vertical` from landscape footage, set `focus` on the speaker.

## iPhone HDR

`build_edit.py` warns about HDR clips. Run `majed.py hdr plan.json`, then build again: it uses the converted copies in `sdr/` beside the plan. The originals are not changed.

## Transparent graphics from Majed's plugin

A transparent `.mov` it renders (a hook card, CapCut motion layer) goes into `overlays` at the time it belongs.
