---
name: edit-video
description: "Edit video with EffectCraft - cut, trim, reorder and join clips, change speed, reframe to vertical/square, add transitions, music, titles and captions, then export and check the file. Use when the user wants to edit a video, make a reel, short, ad, montage, trailer or slideshow from clips or photos, combine or trim footage, resize a video for social media, put music under a video, or continue an EffectCraft (.ecproj) edit. Also: مونتاج بإفكت كرافت، مشروع قابل للتعديل، مونتاج على الإيقاع مع مؤثرات وألوان."
argument-hint: "[footage folder or files] [what to make]"
---

# Edit video with EffectCraft

You write a short **edit plan** (JSON). A script turns it into a real EffectCraft project, you look at frames, adjust, and export. The user can open the project in EffectCraft at any point and carry on by hand.

Tools, all in `${CLAUDE_PLUGIN_ROOT}/scripts` (quote the path; use `python3`):

| Script | Does |
|---|---|
| `probe.py PATH... --sheets DIR` | facts and a contact sheet for each clip; `--speech` adds non-silent ranges |
| `build_edit.py plan.json` | plan → `.ecproj`; `--check` only validates and prints the timeline |
| `ec.py frames F.ecproj 1 2.5 4` | one image of the edit at those times |
| `ec.py run F.ecproj steps.json` | finishing touches the plan cannot express |
| `render.py F.ecproj` | export, then check the exported file |

## With the Majed video plugin

If the user has it (`majed.py status`), its engine does what EffectCraft cannot: it scores the best moment of each silent clip, finds the beats of a song, transcribes Arabic word by word, and converts iPhone HDR. `scripts/majed.py` turns those results into an edit plan, and you carry on from step 4 below. **Read `references/majed-video.md` when the request involves** clips cut to music, someone talking, iPhone footage flagged HDR, or a cover. It also says when to hand the whole job to Majed's own skill instead.

## Steps

1. **Check the setup** once per session: `ec.py doctor`. If EffectCraft or ffmpeg is missing, say what to install and stop.

2. **Watch the footage.** Run `probe.py` with `--sheets`, then open every sheet image. Pick moments from what you see, never from file names. Frames in a sheet are evenly spaced; the script prints the spacing, so you can work out times. To choose exact in/out points, run `probe.py` on fewer files or pull a few frames with ffmpeg around the moment.

3. **Settle the brief.** Work out from the request: where it will be shown (this sets the shape), how long, the mood, and whether there is music. Ask only if a wrong guess would waste the edit, in one question. Otherwise choose, and say what you chose.

4. **Write the plan** as `plan.json` in a new folder beside the footage (for example `edit/`). Read `references/edit-plan.md` for the format. Never move, rename or change the user's footage.

5. **Build and look.** Run `build_edit.py --check`, fix errors, read the warnings, then build. It prints `look at: [...]`: pass those times to `ec.py frames` and open the image. Check framing (heads cut off?), text (readable, inside the frame, not covering faces or other text), transitions, and black gaps. Fix the plan and rebuild until it is right.

6. **Show the user** before a long export: the frames image, or a quick draft with `render.py --preset draft`. Give the timeline in a few lines.

7. **Export** with `render.py F.ecproj --loudness -14`. Open the contact sheet it prints and read its warnings before saying the video is done. Exports are often slower than real time, most of all with colour grading or 4K. For anything over about a minute, time a 5-second section first (`--start 0 --end 5 --out <temp file>`), tell the user the estimate, and run the export in the background.
   **Long videos** (over 5 minutes) are exported in 2-minute parts, and the output says how long is left. If it is interrupted, run exactly the same command again: finished parts are kept. It keeps the Mac awake, but closing the lid still puts a laptop to sleep, so tell the user to leave it open and plugged in.

8. **Report** the video path, the project path, length and size, anything you guessed, and any warning you left in.

## Making good cuts

- Mostly straight cuts. Use transitions where place, time or topic changes, and stick to one or two kinds in a video.
- Montage shots last 1.5-4 s; vary them. Open on the strongest shot; the first 2 seconds decide whether people stay.
- Skip camera shake, focus hunting, and the start/stop bump at the ends of clips.
- Cut on movement, and avoid joining two nearly identical framings.
- A slow zoom (`"zoom": [1, 1.06]`) gives life to photos and static shots.
- To cut talking footage without the Majed engine, use `--speech` ranges as clips, then check in frames and a draft that no word is clipped. Silence detection cannot tell a breath from a pause.
- Landscape into vertical: set `focus` on the subject for each clip, or use `"fit": "blur"` when the whole picture matters.
- Music under speech: around -18 dB, or -10 with `duck`. Music alone: -6 to 0.
- The user must have the right to use the music. Do not download tracks; ask for a file.

## After the user (or you) changed the project by hand

`build_edit.py` refuses to overwrite a project that changed since it was built. Do not reach for `--force`: it would throw that work away. Make the change with `ec.py run`, or build to a new name with `--out`, and tell the user which file is which. So do structural work (cuts, order, timing) in the plan first and finishing touches last.

## Going further

- Subtitles: the `captions` skill. Animated titles, logos, lower thirds: `motion-graphics`. Colour, green screen, stabilising, blurring a face, speed ramps: `color-and-effects`.
- Any other EffectCraft feature: read `${CLAUDE_PLUGIN_ROOT}/references/engine-notes.md` first; it lists the traps.
