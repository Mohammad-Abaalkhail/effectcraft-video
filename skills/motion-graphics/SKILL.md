---
name: motion-graphics
description: Create motion graphics in EffectCraft - animated titles, lower thirds, logo reveals, intros and outros, kinetic typography, callouts, animated backgrounds, text filled with video, and transparent overlays. Use when the user wants something designed and animated rather than footage cut together, or an animated graphic to place over a video.
argument-hint: "[what to animate]"
---

# Motion graphics with EffectCraft

Scripts are in `${CLAUDE_PLUGIN_ROOT}/scripts`. Read `${CLAUDE_PLUGIN_ROOT}/references/engine-notes.md` before writing commands, and `references/recipes.md` for steps that are known to work.

## Pick the quickest route

1. **A title or lower third on an edit:** use `titles` in the edit plan (the `edit-video` skill).
2. **A standard piece:** start from a template: `ec.py new F.ecproj --template ID`. IDs: `lower-third`, `title-card`, `logo-reveal`, `kinetic-type`, `social-square`, `vertical-story`, `slideshow`, `text-orbit-3d`. Then change text, colours and timing.
3. **Something original:** `ec.py new F.ecproj --size 1920x1080 --duration 6`, then add layers.

## Work in small passes

1. Say in one or two lines what will happen, second by second, before building.
2. Write commands to a JSON file and apply with `ec.py run F.ecproj steps.json`. If any step fails nothing is saved, so fix it and run again.
3. Lay out the **finished** frame first and look at it. Animate only once it looks right standing still.
4. Look at motion as a row of close frames: `ec.py frames F.ecproj 0 0.1 0.2 0.3 0.5 0.8 1.2`.
5. If EffectCraft's own tools (`render_preview`, `set_property`, ...) are connected you can use them for quick trials. Save to the same file before going back to the scripts.

## What makes it look designed

- One idea on screen at a time, at most two typefaces and one accent colour.
- Entrances take 0.3-0.6 s, exits a little less. Nothing should move at constant speed: ease keyframes with `keys.setEase` (`speed` 0, `influence` 45-75).
- Offset related items by 0.05-0.1 s so they follow each other.
- Then hold still long enough to read: about 0.3 s per word, and never under 1.5 s.
- Keep text inside the middle 84% of the frame.
- Use the user's own logo, fonts and colours; ask for the files. Do not redraw a logo.

## Deliver

- As a video: `render.py F.ecproj`.
- As an overlay for another editor: remove the background layer, then `render.py F.ecproj --preset alpha` (ProRes 4444 with transparency).
- Into an edit: see "Place a graphic over an edit" in `references/recipes.md`.
