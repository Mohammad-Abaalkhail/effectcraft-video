#!/usr/bin/env python3
"""Export an EffectCraft project to a video file, then check the file.

  render.py F.ecproj                          H.264 MP4 beside the project
  render.py F.ecproj --preset draft           quarter-size, fast, for review
  render.py F.ecproj --loudness -14           also bring sound to -14 LUFS (YouTube, Reels, TikTok)
  render.py F.ecproj --start 10 --end 20      part of it

Exports over 5 minutes are made in 2-minute parts and joined. If one is interrupted, run the
same command again: it carries on from the last finished part. The Mac is kept awake meanwhile.

Presets: web (H.264), hevc, master (ProRes 422 HQ), alpha (ProRes 4444), draft, gif, audio (WAV).
Prints a contact sheet path: look at it before calling the export finished.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time

from ec_common import EditError, die, find_cli, need, probe, run_commands, timecode
from probe import sheet

PRESETS = {
    "web": (".mp4", ["--format", "h264"]),
    "hevc": (".mp4", ["--format", "hevc"]),
    "master": (".mov", ["--format", "prores", "--prores", "hq"]),
    "alpha": (".mov", ["--format", "prores", "--prores", "4444", "--channels", "rgba"]),
    "draft": (".mp4", ["--format", "h264", "--resolution", "quarter", "--quality", "draft"]),
    "gif": (".gif", ["--format", "gif", "--resolution", "half"]),
    "audio": (".wav", ["--format", "wav"]),
}


PART_SECONDS, LONG_SECONDS = 120, 300
AWAKE = ["caffeinate", "-i"] if sys.platform == "darwin" and shutil.which("caffeinate") else []


def render(command):
    """One EffectCraft render; returns its log."""
    done = subprocess.run(AWAKE + command, capture_output=True, text=True)
    if done.returncode:
        raise EditError("render failed: " + (done.stderr or done.stdout).strip()[-600:])
    return done.stderr + done.stdout


def render_in_parts(command, project, out, span, fps):
    """Render a long span as parts that survive an interruption, then join them without re-encoding.

    Sound is rendered once for the whole span, so there is no click or gap where parts meet.
    """
    folder, ext = out + ".parts", os.path.splitext(out)[1]
    frames, step = round((span[1] - span[0]) * fps), round(PART_SECONDS * fps)
    key = hashlib.sha256(open(project, "rb").read() + json.dumps([command, span, step]).encode()).hexdigest()
    stamp = os.path.join(folder, "made-from.txt")
    os.makedirs(folder, exist_ok=True)
    if not os.path.exists(stamp) or open(stamp).read() != key:
        for name in os.listdir(folder):  # parts of an older version of the edit
            if re.fullmatch(r"(making-)?(part-\d{4}|sound)\.\w+", name):
                os.remove(os.path.join(folder, name))
        with open(stamp, "w") as f:
            f.write(key)

    def piece(name, start, end, *flags):
        path = os.path.join(folder, name)
        if os.path.exists(path):
            return path, False
        making = os.path.join(folder, "making-" + name)
        render(command + [*flags, "--out", making, "--start", f"{start:.6f}", "--end", f"{end:.6f}"])
        os.replace(making, path)  # only a finished part gets the real name
        return path, True

    parts, count, began, fresh = [], -(-frames // step), time.time(), 0
    for i in range(count):
        a, b = span[0] + i * step / fps, span[0] + min((i + 1) * step, frames) / fps
        path, new = piece(f"part-{i + 1:04}{ext}", a, b, "--audio", "off")
        parts.append(path)
        fresh += new
        left = (time.time() - began) / fresh * (count - i - 1) / 60 if fresh else 0
        print(f"part {i + 1} of {count} {'done' if new else 'already there'}"
              + (f", about {left:.0f} min left" if new and i + 1 < count else ""), flush=True)
    sound, _ = piece("sound.wav", span[0], span[1], "--format", "wav")
    listing = os.path.join(folder, "parts.txt")
    with open(listing, "w", encoding="utf-8") as f:
        f.writelines("file '" + p.replace("'", "'\\''") + "'\n" for p in parts)
    codec = ["-c:a", "pcm_s16le"] if ext == ".mov" else ["-c:a", "aac", "-b:a", "256k"]
    joined = os.path.join(folder, "joined" + ext)
    done = subprocess.run([need("ffmpeg"), "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", listing, "-i", sound,
                           "-map", "0:v:0", "-map", "1:a:0?", "-c:v", "copy", *codec, "-t", f"{frames / fps:.6f}",
                           "-movflags", "+faststart", joined], capture_output=True, text=True)
    if done.returncode:
        raise EditError("joining the parts failed (they are kept): " + done.stderr.strip()[-300:])
    os.replace(joined, out)
    for path in [*parts, sound, listing, stamp]:
        os.remove(path)
    if not os.listdir(folder):
        os.rmdir(folder)
    return time.time() - began


def comp_info(project, comp):
    steps = ([("comp.open", {"comp": comp})] if comp else []) + [("comp.info", {}), ("footage.missing", {})]
    results = run_commands(steps, project)
    if not results[-2]:
        raise EditError("the project has no open composition; name one with --comp")
    missing = (results[-1] or {}).get("missing")
    if missing:
        raise EditError("footage is missing: " + ", ".join(m["path"] for m in missing))
    return results[-2]


def normalise(path, target, length):
    """Two-pass loudness; the picture is copied untouched."""
    ffmpeg = need("ffmpeg")
    aim = f"loudnorm=I={target}:TP=-1.5:LRA=11"
    first = subprocess.run([ffmpeg, "-hide_banner", "-nostats", "-i", path, "-vn", "-af", aim + ":print_format=json",
                            "-f", "null", "-"], capture_output=True, text=True)
    found = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", first.stderr)
    if not found:
        raise EditError("could not measure loudness: " + first.stderr.strip()[-300:])
    m = json.loads(found[0])
    if m["input_i"] == "-inf":
        print("sound: silent, loudness left alone")
        return
    aim += (f":measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}"
            f":measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true,atrim=end={length}")
    temp = os.path.join(os.path.dirname(path), ".loudness-" + os.path.basename(path))
    done = subprocess.run([ffmpeg, "-v", "error", "-y", "-i", path, "-map", "0", "-c:v", "copy", "-af", aim,
                           "-ar", "48000", "-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart", temp],
                          capture_output=True, text=True)
    if done.returncode:
        if os.path.exists(temp):
            os.remove(temp)
        raise EditError("loudness pass failed: " + done.stderr.strip()[-300:])
    os.replace(temp, path)


def check(path, comp, length, sheet_dir):
    """Facts about the finished file, and anything suspicious."""
    info, notes = probe(path), []
    if abs((info["duration"] or 0) - length) > 0.15:
        notes.append(f"lasts {info['duration']:.2f}s, expected {length:.2f}s")
    if info["kind"] == "video" and info["fps"] and abs(info["fps"] - comp["frameRate"]) > 0.05 and not path.endswith(".gif"):
        notes.append(f"{info['fps']} fps, expected {comp['frameRate']}")
    args = [need("ffmpeg"), "-hide_banner", "-nostats", "-i", path]
    if info["kind"] == "video":
        args += ["-vf", "blackdetect=d=0.4:pix_th=0.06"]
    if info["has_audio"]:
        args += ["-af", "ebur128=peak=true"]
    log = subprocess.run(args + ["-f", "null", "-"], capture_output=True, text=True).stderr
    for a, b in re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", log):
        notes.append(f"black from {timecode(float(a))} to {timecode(float(b))}")
    if info["has_audio"]:
        loud = re.findall(r"\bI:\s+(-?[\d.]+|-inf) LUFS", log)
        peak = re.findall(r"Peak:\s+(-?[\d.]+|-inf) dBFS", log)
        if loud:
            info["lufs"] = loud[-1]
        if peak:
            info["peak"] = peak[-1]
            if peak[-1] != "-inf" and float(peak[-1]) > -0.5:
                notes.append(f"sound peaks at {peak[-1]} dBFS and may distort; use --loudness -14 or lower the levels")
    if info["kind"] == "video" and info["duration"]:
        sheet(info, sheet_dir)
    return info, notes


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("project")
    ap.add_argument("--out")
    ap.add_argument("--comp", help="composition name (default: the one last open)")
    ap.add_argument("--preset", choices=PRESETS, default="web")
    ap.add_argument("--bitrate", type=int, help="kbps for web/hevc (default: by size and frame rate)")
    ap.add_argument("--start", type=float)
    ap.add_argument("--end", type=float)
    ap.add_argument("--loudness", type=float, metavar="LUFS")
    ap.add_argument("--sheet-dir", help="where to put the contact sheet (default: beside the export)")
    ap.add_argument("--overwrite", action="store_true")
    args = ap.parse_args()

    project = os.path.abspath(os.path.expanduser(args.project))
    if not os.path.isfile(project):
        raise EditError(f"project not found: {project}")
    ext, flags = PRESETS[args.preset]
    suffix = "" if args.preset in ("web", "audio") else f"-{args.preset}"
    out = os.path.abspath(os.path.expanduser(args.out or os.path.splitext(project)[0] + suffix + ext))
    if os.path.exists(out) and not args.overwrite:
        raise EditError(f"{out} already exists; use --out for a new name, or --overwrite")
    if not os.path.isdir(os.path.dirname(out)):
        raise EditError(f"no such folder: {os.path.dirname(out)}")
    comp = comp_info(project, args.comp)
    if args.loudness is not None and args.preset not in ("web", "hevc", "draft"):
        raise EditError("--loudness works with web, hevc and draft exports")
    if args.preset in ("web", "hevc"):
        rate = args.bitrate or round(comp["width"] * comp["height"] * comp["frameRate"] * 0.00024 *
                                     (0.6 if args.preset == "hevc" else 1))
        flags = flags + ["--bitrate", str(max(2000, rate))]
        # Joining and the loudness pass each need room for a second copy.
        room = max(2000, rate) * 125 * (min(args.end or comp["duration"], comp["duration"]) - (args.start or 0)) * 2.2
        free = shutil.disk_usage(os.path.dirname(out)).free
        if room > free:
            raise EditError(f"this export needs about {room / 1e9:.0f} GB free and there is {free / 1e9:.0f} GB")
    span = [args.start or 0, min(args.end or comp["duration"], comp["duration"])]
    command = [find_cli(), "render", "--project", project, *flags]
    if args.comp:
        command += ["--comp", args.comp]
    if (span[1] - span[0]) * comp["frameRate"] > 300 and args.preset != "audio":
        command.append("--gpu")  # costs seconds to start; EffectCraft then keeps whichever is faster
    if span[1] - span[0] > LONG_SECONDS and args.preset not in ("audio", "gif"):
        seconds = render_in_parts(command, project, out, span, comp["frameRate"])
    else:
        log = render(command + ["--out", out, "--start", str(span[0]), "--end", str(span[1])])
        if not os.path.exists(out):
            raise EditError("render made no file: " + log.strip()[-600:])
        took = re.search(r"export took ([\d.]+) s", log)
        seconds = float(took[1]) if took else 0
    if args.loudness is not None:
        normalise(out, args.loudness, span[1] - span[0])
    info, notes = check(out, comp, span[1] - span[0], args.sheet_dir or os.path.dirname(out))
    size = os.path.getsize(out) / 1e6
    picture = f"{info['width']}x{info['height']} {info['codec']}, " if "width" in info else ""
    sound = f", {info['lufs']} LUFS, peak {info.get('peak')} dBFS" if "lufs" in info else ", no sound"
    print(f"exported: {out}")
    print(f"  {picture}{info['duration']:.2f}s, {size:.1f} MB{sound}" + (f", rendered in {seconds / 60:.0f} min" if seconds > 120 else f", rendered in {seconds:.1f}s"))
    if info.get("sheet"):
        print(f"  sheet: {info['sheet']}")
    for note in notes:
        print(f"warning: {note}")


if __name__ == "__main__":
    try:
        main()
    except EditError as err:
        die(err)
