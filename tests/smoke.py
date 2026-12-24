#!/usr/bin/env python3
"""End-to-end check with generated clips: python3 tests/smoke.py (under a minute).

Builds edits that use every transition and option, exports a draft, runs every JSON
example in the motion graphics recipes, and confirms bad plans are refused.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENV = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
RECIPES = open(os.path.join(ROOT, "skills/motion-graphics/references/recipes.md"), encoding="utf-8").read()
PLAN_DOC = open(os.path.join(ROOT, "skills/edit-video/references/edit-plan.md"), encoding="utf-8").read()
SRT = "1\n00:00:00,300 --> 00:00:01,900\nFirst caption here\n\n2\n00:00:02,500 --> 00:00:04,500\nمرحباً بكم في الفيديو\n"


def script(name, *args, ok=True):
    done = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", name), *map(str, args)],
                          capture_output=True, text=True, env=ENV)
    assert (done.returncode == 0) == ok, f"{name} {args}:\n{done.stdout}{done.stderr}"
    assert "Traceback" not in done.stderr, done.stderr
    return done.stdout + done.stderr


def write(path, data):
    with open(path, "w", encoding="utf-8") as f:
        f.write(data if isinstance(data, str) else json.dumps(data, ensure_ascii=False))
    return path


def media(tmp):
    def clip(name, source, *extra):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", source, *extra, os.path.join(tmp, name)], check=True)
    sound = ["-f", "lavfi", "-i", "sine=f=440", "-shortest", "-pix_fmt", "yuv420p", "-c:a", "aac"]
    clip("wide.mp4", "testsrc2=s=640x360:r=30:d=4", *sound)
    clip("tall.mp4", "testsrc2=s=360x640:r=25:d=3", "-pix_fmt", "yuv420p")
    clip("still.png", "testsrc2=s=800x600", "-frames:v", "1")
    clip("music.m4a", "sine=f=220:d=3", "-c:a", "aac")
    write(os.path.join(tmp, "c.srt"), SRT)


def every_option(tmp):
    kinds = ["crossDissolve", "wipe", {"type": "push", "direction": "up"}, "whip", "zoom", "dipToBlack", "dipToWhite"]
    clips = [{"file": "wide.mp4", "in": 0.5, "out": 2.5, "volume": -6}]
    options = [{"fit": "blur"}, {"speed": 2}, {"reverse": True, "grade": "monochrome"}, {"zoom": [1, 1.1]},
               {"focus": [0, 0.5]}, {"mute": True}, {"fit": "fit"}]
    files = ["tall.mp4", "wide.mp4", "wide.mp4", "still.png", "tall.mp4", "wide.mp4", "tall.mp4"]
    for kind, option, file in zip(kinds, options, files):
        clips.append({"file": file, "transition": kind, "duration": 1.8, **option})
    plan = write(os.path.join(tmp, "all.json"), {
        "name": "all", "size": [640, 360], "fps": 30, "fadeIn": 0.3, "fadeOut": 0.5, "clips": clips,
        "audio": [{"file": "music.m4a", "loop": True, "volume": -8, "fadeIn": 0.5, "fadeOut": 1, "duck": {"by": 8}}],
        "titles": [{"text": "Lower third", "subtitle": "Sub", "start": 5, "end": 7, "style": "lowerThird"},
                   {"text": "عنوان", "start": 7, "end": 9, "animation": "blurIn"}],
        "captions": {"file": "c.srt", "style": "box", "pop": True},
        "grade": {"look": "teal & orange", "intensity": 40, "vignette": -1}})
    # 2.0 + 7 x 1.8 less the overlaps: 0.5 + 0.5 + 0.5 + 0.3 + 0.4
    out = script("build_edit.py", plan)
    assert "0:12.40" in out, out
    project = os.path.join(tmp, "all.ecproj")
    script("build_edit.py", plan)  # an untouched project may be rebuilt
    times = json.loads(out.split("look at: ")[1])
    script("ec.py", "frames", project, *times)
    exported = script("render.py", project, "--preset", "draft", "--loudness", "-14")
    assert "exported" in exported and "expected" not in exported and "LUFS" in exported, exported
    script("ec.py", "run", project, write(os.path.join(tmp, "null.json"), [{"command": "layer.newNull"}]))
    assert "did not make" in script("build_edit.py", plan, ok=False)
    return "edit with every option, export, protection of hand edits"


def long_export(tmp):
    """A long export is made in parts, resumes, and has every frame."""
    folder = os.path.join(tmp, "long")
    os.makedirs(folder)
    write(os.path.join(folder, "p.json"), {"name": "p", "size": [320, 180], "clips": [{"file": "../wide.mp4"}]})
    script("build_edit.py", os.path.join(folder, "p.json"))
    code = ("import sys; sys.path.insert(0, sys.argv.pop(1)); import render; "
            "render.PART_SECONDS, render.LONG_SECONDS = 1, 2; render.main()")
    out = os.path.join(folder, "p.mp4")
    command = [sys.executable, "-c", code, os.path.join(ROOT, "scripts"), os.path.join(folder, "p.ecproj"), "--out", out]
    running = subprocess.Popen(command, stdout=subprocess.PIPE, text=True, env=ENV)
    for line in running.stdout:
        if line.startswith("part 2"):
            break
    running.kill()
    running.wait()
    assert not os.path.exists(out), "stopped too late to test resuming"
    again = subprocess.run(command, capture_output=True, text=True, env=ENV)
    assert again.returncode == 0 and "part 2 of 4 already there" in again.stdout, again.stdout + again.stderr
    frames = subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v", "-show_entries",
                             "stream=nb_read_frames", "-of", "csv=p=0", out], capture_output=True, text=True).stdout.strip()
    assert frames == "120" and not os.path.exists(out + ".parts"), frames
    return "a long export, interrupted and resumed"


def documented_plan(tmp):
    folder = os.path.join(tmp, "docs", "edit")
    os.makedirs(folder)
    parent = os.path.dirname(folder)
    for ours, theirs in (("wide.mp4", "camp.mov"), ("still.png", "photo.jpg"), ("music.m4a", "music.mp3")):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-stream_loop", "-1", "-t", "8", "-i", os.path.join(tmp, ours)]
                       + (["-frames:v", "1"] if theirs.endswith("jpg") else []) + [os.path.join(parent, theirs)], check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-stream_loop", "-1", "-t", "16", "-i", os.path.join(tmp, "wide.mp4"),
                    os.path.join(parent, "drone.mp4")], check=True)
    write(os.path.join(folder, "captions.srt"), SRT)
    plan = write(os.path.join(folder, "plan.json"), re.search(r"```json\n(.*?)```", PLAN_DOC, re.S)[1])
    assert "built" in script("build_edit.py", plan)
    return "the example in edit-plan.md"


def recipes(tmp):
    project = os.path.join(tmp, "recipes.ecproj")
    lower = os.path.join(tmp, "lower-third.ecproj")
    script("ec.py", "new", project)
    script("ec.py", "new", lower, "--template", "lower-third")
    script("ec.py", "run", project, write(os.path.join(tmp, "setup.json"), [
        {"command": "file.import", "params": {"paths": [os.path.join(tmp, "wide.mp4")]}},
        {"command": "layer.addItem", "params": {"item": "wide.mp4", "time": 0}},
        {"command": "layer.rename", "params": {"layer": "wide.mp4", "name": "clip.mp4"}},
        {"command": "layer.newText", "params": {"text": "TEXT", "name": "T", "size": 300, "position": [960, 600]}}]))
    blocks = re.findall(r"```json\n(.*?)```", RECIPES, re.S)
    assert len(blocks) >= 5
    for i, block in enumerate(blocks):
        steps = write(os.path.join(tmp, f"recipe{i}.json"), block.replace("/full/path/lower-third.ecproj", lower))
        script("ec.py", "run", lower if "Preview Background" in block else project, steps)
    script("ec.py", "frames", project, 0.5, 3)
    return f"{len(blocks)} recipe examples"


def refusals(tmp):
    bad = {
        "did you mean 'out'": {"clips": [{"file": "wide.mp4", "ot": 1}]},
        "outside the file": {"clips": [{"file": "wide.mp4", "out": 99}]},
        "file not found": {"clips": [{"file": "missing.mp4"}]},
        "shorter than its transition": {"clips": [{"file": "wide.mp4", "out": 0.5},
                                                  {"file": "wide.mp4", "transition": {"type": "push", "duration": 1}}]},
        "no picture": {"clips": [{"file": "music.m4a"}]},
        "is not one of": {"clips": [{"file": "wide.mp4"}], "grade": "sepia"},
    }
    for i, (message, plan) in enumerate(bad.items()):
        said = script("build_edit.py", write(os.path.join(tmp, f"bad{i}.json"), plan), "--check", ok=False)
        assert message in said, f"expected {message!r} in {said!r}"
    assert "nothing was saved" in script("ec.py", "new", os.path.join(tmp, "r.ecproj")) + script(
        "ec.py", "run", os.path.join(tmp, "r.ecproj"), write(os.path.join(tmp, "b.json"), [{"command": "no.such"}]), ok=False)
    return f"{len(bad) + 1} mistakes refused with a clear message"


def layers_and_words(tmp):
    """Overlays, transparency, and highlighting words from Whisper-style JSON."""
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=red@0.5:s=200x100:r=30:d=2,format=rgba",
                    "-c:v", "prores_ks", "-profile:v", "4444", "-pix_fmt", "yuva444p10le", os.path.join(tmp, "glass.mov")], check=True)
    words = [{"word": w, "start": 0.4 + i * 0.3, "end": 0.7 + i * 0.3} for i, w in enumerate("هلا والله بكم".split())]
    write(os.path.join(tmp, "words.json"), {"segments": [{"start": 0.3, "end": 1.6, "words": words}]})
    plan = {"name": "layers", "size": [640, 360], "clips": [{"file": "wide.mp4"}], "grade": "monochrome",
            "overlays": [{"file": "glass.mov", "start": 1, "end": 2, "width": 0.3, "position": [0.2, 0.2], "fadeIn": 0.2},
                         {"file": "tall.mp4", "start": 2, "end": 3}],
            "captions": {"file": "words.json", "highlight": "#ffd400", "maxWords": 2}}
    script("build_edit.py", write(os.path.join(tmp, "layers.json"), plan))
    project = os.path.join(tmp, "layers.ecproj")
    order = script("ec.py", "show", project)
    assert order.index("Captions") < order.index("glass.mov") < order.index("Grade") < order.index("tall.mp4"), order
    keyed = script("ec.py", "props", project, "Captions", "rangeSelector/start")
    assert "[4 keys]" in keyed, keyed  # unlit, then three words (the second caption opens on its word)
    plan["captions"]["file"] = "c.srt"
    assert "time of each word" in script("build_edit.py", write(os.path.join(tmp, "l2.json"), plan), "--check", ok=False)
    return "overlays and word highlighting"


def majed(tmp):
    """The bridge to Majed video: its own scripts when installed, the converters always."""
    work = os.path.join(tmp, "work")
    os.makedirs(work)
    os.symlink(os.path.join(tmp, "wide.mp4"), os.path.join(work, "src.mov"))
    card = lambda s, *ws: {"s": s, "e": s + len(ws) * 0.5, "w": [{"t": w, "s": s + i * 0.5, "e": s + i * 0.5 + 0.4} for i, w in enumerate(ws)]}
    write(os.path.join(work, "cut.json"), {"keep": [[0, 1], [1.5, 1.7], [2, 3]]})
    write(os.path.join(work, "caps.json"), {"total": 2.2, "cards": [card(0, "one", "two"), card(1.2, "three", "four")]})
    out = script("majed.py", "talk", work, "--out", os.path.join(tmp, "talk.json"), "--highlight", "#ffd400")
    assert "0.20s of wordless" in out, out
    moved = json.load(open(os.path.join(tmp, "talk.captions.json"), encoding="utf-8"))["cards"][1]
    assert moved["s"] == 1.0 and moved["w"][1]["s"] == 1.5, moved
    assert "0:02.00" in script("build_edit.py", os.path.join(tmp, "talk.json"))
    assert "already exists" in script("majed.py", "talk", work, "--out", os.path.join(tmp, "talk.json"), ok=False)

    # with the transcript at hand, late captions go back to when the words were said (2.2 s is 1.2 s after the cuts)
    said = lambda s, *ws: {"start": s, "end": s + 1, "words": [{"word": w, "start": s + i * 0.4, "end": s + i * 0.4 + 0.3} for i, w in enumerate(ws)]}
    write(os.path.join(work, "a.json"), {"segments": [said(0.1, "one", "two"), said(1.1, "cut", "this"), said(2.2, "three", "four")]})
    write(os.path.join(work, "fixes.json"), {"fix": [["one", "two"], ["cut", "this"], ["three", "four"]]})
    script("majed.py", "talk", work, "--out", os.path.join(tmp, "talk.json"), "--force")
    moved = json.load(open(os.path.join(tmp, "talk.captions.json"), encoding="utf-8"))["cards"][1]
    assert moved["w"][0]["s"] == 1.2, moved

    beats = write(os.path.join(work, "beats.json"), {"bpm": 120, "beats": [i / 2 for i in range(9)], "accents": [1.0]})
    clip = {"file": os.path.join(tmp, "wide.mp4"), "dur": 4.0}
    entry = lambda i, a, d: {"i": i, "file": clip["file"], "in": a, "dur": d}
    write(os.path.join(work, "montage.json"), {"clips": [{**clip, "i": i} for i in (1, 2, 3)], "beats_file": beats,
                                               "plan": [entry(1, 1, 1.0), entry(2, 1, 0.5), entry(3, 1, 1.0)]})
    script("majed.py", "montage", work, "--out", os.path.join(tmp, "beat.json"), "--transition", "whip", "--music", os.path.join(tmp, "music.m4a"))
    timeline = script("build_edit.py", os.path.join(tmp, "beat.json"))
    # the whip straddles the strong beat at 1.0 s and the next cut stays on 1.5 s
    assert "0:00.87-0:01.50" in timeline and "0:01.50-0:02.50" in timeline and timeline.count("whip") == 1, timeline

    probe = subprocess.run([sys.executable, os.path.join(ROOT, "scripts/majed.py"), "status"], capture_output=True, text=True, env=ENV)
    if probe.returncode:
        return "Majed bridge (converters only; the plugin is not installed)"
    folder, real = os.path.join(tmp, "silent"), os.path.join(tmp, "real")
    os.makedirs(folder), os.makedirs(real)
    for name in ("one.mp4", "two.mp4"):
        os.symlink(os.path.join(tmp, "wide.mp4"), os.path.join(folder, name))
    script("majed.py", "run", "12_montage.py", real, "scan", folder, "--shot", "1")
    script("majed.py", "run", "12_montage.py", real, "plan", "--shot", "1", "--beats", beats)
    script("majed.py", "montage", real, "--out", os.path.join(real, "plan.json"))
    assert "built" in script("build_edit.py", os.path.join(real, "plan.json"))
    return "Majed bridge, with its installed engine"


def looking(tmp):
    out = script("probe.py", tmp, "--sheets", os.path.join(tmp, "sheets"), "--speech")
    assert "sheet failed" not in out and "360x640" in out and "speech: [[0, 4.0" in out, out
    short = os.path.join(tmp, "short.srt")
    assert "right-to-left" in script("captions.py", os.path.join(tmp, "c.srt"), "--max-words", 2, "-o", short)
    script("ec.py", "doctor")
    assert "Inter" in script("ec.py", "fonts", "inter")
    return "probe, captions, doctor, fonts"


def main():
    failed = False
    with tempfile.TemporaryDirectory(prefix="ecsmoke-") as tmp:
        media(tmp)
        with ThreadPoolExecutor(3) as pool:
            for job in [pool.submit(t, tmp) for t in (every_option, long_export, majed, layers_and_words, looking, documented_plan, recipes, refusals)]:
                try:
                    print("ok   ", job.result())
                except Exception as err:  # report every failure, then exit 1
                    failed = True
                    print("FAIL ", err)
    sys.exit(failed)


if __name__ == "__main__":
    main()
