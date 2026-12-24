#!/usr/bin/env python3
"""Use the Majed video plugin's engine inside EffectCraft edits.

Majed video (github.com/majedphotos/video-ad-editor, MIT, by Majed Alzaabi) picks shots, finds
beats, transcribes speech and converts HDR. This script finds the installed copy, runs its
scripts, and turns their results into an edit plan for build_edit.py. Nothing of it is copied.

  majed.py status                               is it installed, and what can it do on this computer
  majed.py setup beats|speech                   install what a feature needs (ask the user first)
  majed.py run SCRIPT ARGS...                   run one of its scripts, e.g. run 12_montage.py WORK scan CLIPS
  majed.py montage WORK --out plan.json         WORK/montage.json (after its `plan` step) -> edit plan
  majed.py transcribe WORK --video FILE         find pauses and write every word with its time
  majed.py talk WORK --out plan.json            WORK/cut.json + caps.json -> edit plan
  majed.py hdr plan.json                        make SDR copies of the plan's HDR clips
"""
import argparse
import glob
import json
import os
import re
import subprocess
import sys

from ec_common import EditError, die, need, probe, sdr_path

HOME = os.path.expanduser("~")
OWN = os.path.join(HOME, ".local/share/effectcraft-video")
VENV_PYTHON = os.path.join(OWN, "venv/bin/python")
PACKAGES = {"beats": ["numpy", "scipy"], "speech": ["numpy", "openai-whisper"]}
MODULES = {"beats": ["numpy", "scipy"], "speech": ["numpy", "whisper"]}
SCRIPT_NEEDS = {"beat.py": "beats", "02a_whisper_check.py": "speech", "18_long_transcribe.py": "speech"}
MISSING = ("the Majed video plugin is not installed. In claude.ai: Settings > Plugins > Add marketplace > "
           "majedphotos/majed-plugins, then add Majed video")


def version_key(folder):
    try:
        text = open(os.path.join(folder, "VERSION")).read()
    except OSError:
        text = "0"
    return [int(n) for n in re.findall(r"\d+", text)]


def engine():
    """The newest installed copy. Its path changes with every update, so never store it."""
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    places = [os.environ.get("MAJED_VIDEO_ENGINE", "")]
    for pattern in (os.path.join(os.path.dirname(here), "*", "video-ad-editor"),
                    HOME + "/Library/Application Support/Claude/local-agent-mode-sessions/*/*/rpm/plugin_*/video-ad-editor",
                    HOME + "/.claude/plugins/cache/*/majed-video/*/video-ad-editor",
                    HOME + "/.claude/skills/video-ad-editor"):
        places += glob.glob(pattern)
    found = [p for p in places if p and os.path.isfile(os.path.join(p, "scripts/12_montage.py"))]
    if not found:
        raise EditError(MISSING)
    return places[0] if places[0] in found else max(found, key=version_key)


def python_with(feature):
    """A Python that has what the feature needs: ours, this one, or the system's."""
    test = "import importlib.util as u,sys; sys.exit(any(u.find_spec(m) is None for m in sys.argv[1:]))"
    for python in (VENV_PYTHON, sys.executable, "python3"):
        try:
            if subprocess.run([python, "-c", test, *MODULES[feature]], capture_output=True).returncode == 0:
                return python
        except OSError:
            continue
    return None


def script(name, *args, quiet=False):
    path = os.path.join(engine(), "scripts", name)
    if os.path.basename(name) != name or not os.path.isfile(path):
        raise EditError(f"Majed video has no script {name!r}")
    python = sys.executable
    if name in SCRIPT_NEEDS:
        python = python_with(SCRIPT_NEEDS[name])
        if not python:
            feature = SCRIPT_NEEDS[name]
            raise EditError(f"{name} needs {' and '.join(PACKAGES[feature])}. Ask the user, then: majed.py setup {feature}")
    runner = {".py": [python], ".js": ["node"], ".sh": ["bash"]}[os.path.splitext(name)[1]]
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUTF8": "1"}  # leave no files in its folder
    done = subprocess.run([*runner, path, *map(str, args)], env=env, text=True, capture_output=quiet)
    if done.returncode and quiet:
        raise EditError(f"{name} failed: {(done.stdout + done.stderr).strip()[-500:]}")
    return done.returncode


def load(work, name, hint):
    path = os.path.join(work, name)
    try:
        return json.load(open(path, encoding="utf-8"))
    except OSError:
        raise EditError(f"{path} is missing; {hint}")
    except ValueError as err:
        raise EditError(f"{path} is damaged: {err}")


def write_plan(plan, out, force):
    out = os.path.abspath(os.path.expanduser(out))
    if os.path.exists(out) and not force:
        raise EditError(f"{out} already exists and may hold your changes; use another name or --force")
    folder = os.path.dirname(out)
    for item in plan["clips"] + plan.get("audio", []):
        item["file"] = os.path.relpath(item["file"], folder)
    if plan.get("captions"):
        plan["captions"]["file"] = os.path.relpath(plan["captions"]["file"], folder)
    os.makedirs(folder, exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(plan, f, ensure_ascii=False, indent=1)
    print(f"wrote {out}: {len(plan['clips'])} clips. Adjust it, then build_edit.py it.")


def status(_):
    where = engine()
    print(f"Majed video {'.'.join(map(str, version_key(where)))}: {where}")
    print("ready    choosing the best moments of silent clips (12_montage.py)")
    for feature, label in (("beats", "cutting on the beat of a song"), ("speech", "transcribing speech")):
        python = python_with(feature)
        print(f"{'ready   ' if python else 'MISSING '} {label}" + ("" if python else f" (majed.py setup {feature})"))
    swift = subprocess.run(["xcrun", "--find", "swiftc"], capture_output=True).returncode == 0 if sys.platform == "darwin" else False
    print(f"{'ready   ' if swift else 'MISSING '} converting iPhone HDR" + ("" if swift else " (needs Apple's command line tools)"))


def setup(args):
    if not os.path.exists(VENV_PYTHON):
        os.makedirs(OWN, exist_ok=True)
        subprocess.run([sys.executable, "-m", "venv", os.path.join(OWN, "venv")], check=True)
    done = subprocess.run([VENV_PYTHON, "-m", "pip", "install", "--quiet", *PACKAGES[args.feature]])
    if done.returncode or not python_with(args.feature):
        raise EditError("installation failed; see the messages above")
    print(f"ready: {', '.join(PACKAGES[args.feature])} in {OWN}/venv (delete that folder to remove them)")


def montage(args):
    data = load(args.work, "montage.json", "run 12_montage.py WORK scan CLIPS first")
    if not data.get("plan"):
        raise EditError("montage.json has no order yet; run 12_montage.py WORK plan first")
    fps, lengths = 30, {c["i"]: c["dur"] for c in data["clips"]}
    clips = [{"file": p["file"], "in": p["in"], "out": round(p["in"] + p["dur"], 4)} for p in data["plan"]]
    strong = set()
    if data.get("beats_file"):
        beats = load(os.path.dirname(data["beats_file"]), os.path.basename(data["beats_file"]), "run beat.py again")
        strong = {round(t * fps) for t in beats.get("accents", []) + beats.get("drops", [])}
    at, used = 0.0, 0
    for i, clip in enumerate(clips):
        if args.ambience is None:
            clip["mute"] = True
        else:
            clip["volume"] = args.ambience
        if i and args.transition and (args.everywhere or round(at * fps) in strong):
            # Take half the overlap from each side, so the middle of the transition stays on the cut.
            half = round(args.duration * fps / 2) / fps
            before = clips[i - 1]
            overlaps = not args.transition.startswith("dip")
            room = before["out"] + half <= lengths[data["plan"][i - 1]["i"]] and clip["in"] - half >= 0
            if not overlaps or room:
                if overlaps:
                    before["out"], clip["in"] = round(before["out"] + half, 4), round(clip["in"] - half, 4)
                clip["transition"] = {"type": args.transition, "duration": round(half * 2, 4)}
                used += 1
        at += data["plan"][i]["dur"]
    plan = {"name": args.name, "size": args.size, "fps": fps, "fadeOut": 0.6, "clips": clips}
    if args.music:
        track = {"file": os.path.abspath(os.path.expanduser(args.music)), "fadeOut": 1}
        if args.music_in:
            track["in"] = args.music_in
        plan["audio"] = [track]
    if args.transition and not used:
        print("note: no transition fitted; there are no strong beats at a cut, or clips have no spare footage")
    write_plan(plan, args.out, args.force)


def transcribe(args):
    work = os.path.abspath(args.work)
    os.makedirs(work, exist_ok=True)
    source, link = os.path.abspath(os.path.expanduser(args.video)), os.path.join(work, "src.mov")
    if not probe(source)["has_audio"]:
        raise EditError(f"{args.video} has no sound")
    python = python_with("speech")
    if not python:
        raise EditError("transcribing needs Whisper. Ask the user, then: majed.py setup speech")
    if os.path.lexists(link) and os.path.realpath(link) != os.path.realpath(source):
        raise EditError(f"{work} already belongs to another video; use a new folder")
    if not os.path.lexists(link):
        os.symlink(source, link)  # its scripts expect this name; the original is only read
    script("01_cut_plan.py", work, quiet=True)
    sound = os.path.join(work, "a.wav")
    subprocess.run([need("ffmpeg"), "-v", "error", "-y", "-i", source, "-vn", "-ac", "1", "-ar", "16000", sound], check=True)
    done = subprocess.run([python, "-m", "whisper", sound, "--language", args.language, "--model", args.model,
                           "--word_timestamps", "True", "--output_format", "json", "--output_dir", work,
                           "--fp16", "False", "--verbose", "False"], capture_output=True, text=True)
    if done.returncode or not os.path.exists(os.path.join(work, "a.json")):
        raise EditError("Whisper failed: " + (done.stderr or done.stdout).strip()[-500:])
    draft_fixes(work)
    print(f"transcribed: {work}/a.json\nnext: run 02a_whisper_check.py {work}, correct {work}/fixes.json, "
          f"then run 02_captions.py {work}")


def draft_fixes(work):
    """The correction file 02_captions.py wants, filled with what Whisper heard."""
    path = os.path.join(work, "fixes.json")
    if os.path.exists(path):
        return
    heard = load(work, "a.json", "transcribe first")
    with open(path, "w", encoding="utf-8") as f:
        f.write('{"fix": [\n' + ",\n".join(
            json.dumps([w["word"].strip() for w in s.get("words", [])], ensure_ascii=False) for s in heard["segments"])
            + '\n], "hot": []}\n')


def retimed(work, keep, cards):
    """Caption times worked out again from the transcript and the cuts.

    Removing sentences leaves the caption file slightly late (each removal can drop a sliver of
    video it does not count), so go back to when each word was really said.
    """
    try:
        heard = json.load(open(os.path.join(work, "a.json"), encoding="utf-8"))["segments"]
        fixed = json.load(open(os.path.join(work, "fixes.json"), encoding="utf-8"))["fix"]
    except (OSError, ValueError, KeyError):
        return cards
    starts = [sum(b - a for a, b in keep[:i]) for i in range(len(keep))]

    def placed(t):
        inside = [i for i, (a, b) in enumerate(keep) if a <= t <= b]
        i = inside[0] if inside else min(range(len(keep)), key=lambda k: min(abs(t - keep[k][0]), abs(t - keep[k][1])))
        return starts[i] + min(max(t, keep[i][0]), keep[i][1]) - keep[i][0]

    sentences = [[(text, w["start"], w["end"]) for text, w in zip(fix, seg["words"]) if text]
                 for fix, seg in zip(fixed, heard)
                 if isinstance(fix, list) and "seg" not in seg and len(fix) == len(seg.get("words", []))]
    new, at = json.loads(json.dumps(cards)), 0
    for card, old in zip(new, cards):
        said = [w["t"] for w in old["w"]]
        while at < len(sentences) and [w[0] for w in sentences[at]] != said:
            at += 1
        if at == len(sentences):
            return cards  # cannot be sure which sentence this is: leave every time as it was
        for word, (_, a, b) in zip(card["w"], sentences[at]):
            word["s"], word["e"] = round(placed(a), 3), round(max(placed(b), placed(a) + 0.05), 3)
        card["s"] = round(max(0.0, card["w"][0]["s"] - 0.1), 3)
        card["e"] = round(card["w"][-1]["e"] + max(0.0, old["e"] - old["w"][-1]["e"]), 3)
        at += 1
    for card, following in zip(new, new[1:]):
        card["e"] = min(card["e"], round(following["s"] - 0.02, 3))
    return new


def without_scraps(keep, cards, shortest=0.35):
    """Drop slivers with no words, left over when a sentence is removed, and close up the captions."""
    kept, at, gone = [], 0.0, 0.0
    spoken = [(w["s"] + w["e"]) / 2 for c in cards for w in c["w"]]
    moved = json.loads(json.dumps(cards))
    for a, b in keep:
        if cards and b - a < shortest and not any(at <= t < at + b - a for t in spoken):
            for new, old in zip(moved, cards):
                for item, was in [(new, old), *zip(new["w"], old["w"])]:
                    for side in ("s", "e"):
                        item[side] = round(item[side] - max(0.0, min(was[side], at + b - a) - at), 3)
            gone += b - a
        else:
            kept.append([a, b])
        at += b - a
    return kept, moved, gone


def talk(args):
    cut = load(args.work, "cut.json", "run 01_cut_plan.py or transcribe first")
    source = os.path.realpath(os.path.join(args.work, "src.mov"))
    info = probe(source)
    size = args.size or [info["width"], info["height"]]
    has_captions = os.path.exists(os.path.join(args.work, "caps.json"))
    cards = load(args.work, "caps.json", "")["cards"] if has_captions else []
    keep, cards, gone = without_scraps(cut["keep"], retimed(args.work, cut["keep"], cards))
    if gone:
        print(f"removed {gone:.2f}s of wordless scraps left by deleted sentences")
    clips, exact, placed = [], 0.0, 0.0
    for i, (a, b) in enumerate(keep):
        exact += b - a
        end = round(exact * args.fps) / args.fps  # place cuts from the running total, so captions never drift
        clip = {"file": source, "in": round(a, 4), "out": round(min(a + end - placed, info["duration"]), 4)}
        if args.punch > 1 and i % 2:
            clip["zoom"] = [args.punch, args.punch]  # alternate framing hides the jump
        clips.append(clip)
        placed = end
    plan = {"name": args.name, "size": size, "fps": args.fps, "clips": clips}
    if has_captions:
        words = os.path.splitext(os.path.abspath(os.path.expanduser(args.out)))[0] + ".captions.json"
        look = {"file": words, "maxWords": args.max_words}
        if args.highlight:
            look["highlight"] = args.highlight
        plan["captions"] = look
    else:
        print("note: no caps.json, so no captions; run 02_captions.py first if you want them")
    write_plan(plan, args.out, args.force)
    if has_captions:
        with open(words, "w", encoding="utf-8") as f:
            json.dump({"cards": cards}, f, ensure_ascii=False, indent=1)


def hdr(args):
    path = os.path.abspath(args.plan)
    folder = os.path.dirname(path)
    plan = load(folder, os.path.basename(path), "give the plan file")
    files = {os.path.normpath(os.path.join(folder, os.path.expanduser(c["file"])))
             for c in plan.get("clips", []) + plan.get("overlays", []) if c.get("file")}
    todo = [f for f in sorted(files) if probe(f).get("hdr") and not os.path.exists(sdr_path(f, folder))]
    if not todo:
        print("no HDR clips left to convert")
        return
    where = engine()
    tool = os.path.join(OWN, "hdr2sdr-" + ".".join(map(str, version_key(where))))
    if not os.path.exists(tool):
        os.makedirs(OWN, exist_ok=True)
        made = subprocess.run(["xcrun", "swiftc", "-O", "-o", tool, os.path.join(where, "scripts/hdr2sdr.swift")],
                              capture_output=True, text=True)
        if made.returncode:
            raise EditError("could not build the converter (needs Apple's command line tools): " + made.stderr.strip()[-300:])
    for source in todo:
        target = sdr_path(source, folder)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        picture = target[:-4] + ".picture.mov"
        done = subprocess.run([tool, source, picture], capture_output=True, text=True)
        if done.returncode or not os.path.exists(picture):
            raise EditError(f"converting {source} failed: {(done.stdout + done.stderr).strip()[-300:]}")
        # The converter makes sound mono; take the original sound instead.
        joined = subprocess.run([need("ffmpeg"), "-v", "error", "-y", "-i", picture, "-i", source, "-map", "0:v:0",
                                 "-map", "1:a:0?", "-c", "copy", target], capture_output=True, text=True)
        os.remove(picture)
        if joined.returncode:
            if os.path.exists(target):
                os.remove(target)
            raise EditError(f"joining sound for {source} failed: {joined.stderr.strip()[-300:]}")
        print(f"converted: {target}")
    print("build_edit.py uses these copies by itself; the originals are untouched")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="action", required=True)
    sub.add_parser("status").set_defaults(go=status)
    p = sub.add_parser("setup"); p.add_argument("feature", choices=PACKAGES); p.set_defaults(go=setup)
    p = sub.add_parser("run"); p.add_argument("script"); p.add_argument("args", nargs=argparse.REMAINDER)
    p.set_defaults(go=lambda a: sys.exit(script(a.script, *a.args)))
    p = sub.add_parser("montage"); p.add_argument("work"); p.add_argument("--out", required=True)
    p.add_argument("--music"); p.add_argument("--music-in", type=float, help="where the beats were counted from")
    p.add_argument("--name", default="Montage"); p.add_argument("--size", default="vertical")
    p.add_argument("--transition", choices=["crossDissolve", "wipe", "push", "whip", "zoom", "dipToBlack", "dipToWhite"],
                   help="on cuts that land on a strong beat")
    p.add_argument("--everywhere", action="store_true", help="put it on every cut")
    p.add_argument("--duration", type=float, default=0.27); p.add_argument("--ambience", type=float, metavar="DB")
    p.add_argument("--force", action="store_true"); p.set_defaults(go=montage)
    p = sub.add_parser("transcribe"); p.add_argument("work"); p.add_argument("--video", required=True)
    p.add_argument("--language", default="ar"); p.add_argument("--model", default="medium"); p.set_defaults(go=transcribe)
    p = sub.add_parser("talk"); p.add_argument("work"); p.add_argument("--out", required=True)
    p.add_argument("--name", default="Talk"); p.add_argument("--size", help="default: the video's own size")
    p.add_argument("--fps", type=float, default=30); p.add_argument("--punch", type=float, default=1.08)
    p.add_argument("--max-words", type=int, default=4); p.add_argument("--highlight", help="colour of the word being said")
    p.add_argument("--force", action="store_true"); p.set_defaults(go=talk)
    p = sub.add_parser("hdr"); p.add_argument("plan"); p.set_defaults(go=hdr)
    args = ap.parse_args()
    args.go(args)


if __name__ == "__main__":
    try:
        main()
    except (EditError, OSError, subprocess.CalledProcessError) as err:
        die(err)
