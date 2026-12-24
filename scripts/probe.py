#!/usr/bin/env python3
"""Look at footage before editing: facts, contact sheets, and speech ranges.

  probe.py PATH...                 files or folders; one line per file
  probe.py PATH... --sheets DIR    also write a contact sheet per video (view these)
  probe.py PATH... --speech        also list the non-silent ranges of each file
  probe.py PATH... --json          machine-readable
"""
import argparse
import json
import os
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor

from ec_common import AUDIO_EXT, IMAGE_EXT, EditError, die, need, probe

VIDEO_EXT = {".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi", ".mxf", ".mts", ".gif"}


def collect(paths):
    files = []
    for path in paths:
        path = os.path.abspath(os.path.expanduser(path))
        if os.path.isdir(path):
            files += sorted(
                os.path.join(path, n) for n in os.listdir(path)
                if not n.startswith(".") and os.path.splitext(n)[1].lower() in VIDEO_EXT | AUDIO_EXT | IMAGE_EXT)
        else:
            files.append(path)
    if not files:
        raise EditError("no media files found")
    return files


def sheet(info, folder, cells=12):
    """Evenly spaced frames, tiled 4 wide in time order. Seeks, so long files stay quick."""
    stem = re.sub(r"[^\w.-]+", "_", os.path.basename(info["file"]))
    out = os.path.join(folder, stem + ".jpg")
    step = info["duration"] / cells
    args = [need("ffmpeg"), "-v", "error", "-y"]
    for i in range(cells):
        args += ["-ss", f"{step * (i + 0.5):.3f}", "-i", info["file"]]
    chain = "".join(f"[{i}:v:0]trim=end_frame=1,scale=320:320:force_original_aspect_ratio=decrease,"
                    f"setsar=1,setpts=0[f{i}];" for i in range(cells))
    layout = "|".join(f"{'+'.join(['w0'] * (i % 4)) or '0'}_{'+'.join(['h0'] * (i // 4)) or '0'}" for i in range(cells))
    chain += "".join(f"[f{i}]" for i in range(cells)) + f"xstack=inputs={cells}:layout={layout}[o]"
    proc = subprocess.run(args + ["-filter_complex", chain, "-map", "[o]", "-frames:v", "1", out],
                          capture_output=True, text=True)
    if proc.returncode:
        info["sheet_error"] = proc.stderr.strip()[-300:]
    else:
        info["sheet"], info["sheet_step"] = out, round(step, 3)


def speech(info, noise, gap, pad=0.12):
    """Ranges louder than `noise` dB, split where silence lasts over `gap` seconds."""
    proc = subprocess.run(
        [need("ffmpeg"), "-hide_banner", "-nostats", "-i", info["file"], "-vn",
         "-af", f"silencedetect=noise={noise}dB:d={gap}", "-f", "null", "-"],
        capture_output=True, text=True)
    total, at, ranges = info["duration"], 0.0, []
    marks = re.findall(r"silence_(start|end): (-?[\d.]+)", proc.stderr)
    silent_from = None
    for kind, value in marks:
        value = max(0.0, float(value))
        if kind == "start":
            silent_from = value
            if value > at:
                ranges.append([at, value])
        else:
            at, silent_from = value, None
    if silent_from is None and at < total:
        ranges.append([at, total])
    info["speech"] = [[round(max(0, a - pad), 2), round(min(total, b + pad), 2)] for a, b in ranges if b - a > 0.15]


def describe(info):
    parts = [info["kind"]]
    if "width" in info:
        parts.append(f"{info['width']}x{info['height']}")
    if info["kind"] == "video":
        parts.append(f"{info['fps']:g} fps {info['codec']}")
    if info["duration"]:
        parts.append(f"{info['duration']:.2f}s")
    if info["kind"] == "video" and not info["has_audio"]:
        parts.append("no audio")
    if info.get("variable_fps"):
        parts.append("VARIABLE FRAME RATE")
    if info.get("hdr"):
        parts.append("HDR")
    return ", ".join(parts)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--sheets", metavar="DIR")
    ap.add_argument("--speech", action="store_true")
    ap.add_argument("--noise", type=float, default=-35, help="silence threshold in dB (default -35)")
    ap.add_argument("--gap", type=float, default=0.5, help="shortest silence that splits, seconds (default 0.5)")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    if args.sheets:
        args.sheets = os.path.abspath(os.path.expanduser(args.sheets))
        os.makedirs(args.sheets, exist_ok=True)

    def work(path):
        try:
            info = probe(path)
        except EditError as err:
            return {"file": path, "error": str(err)}
        if args.sheets and info["kind"] == "video" and info["duration"]:
            sheet(info, args.sheets)
        if args.speech and info["has_audio"]:
            speech(info, args.noise, args.gap)
        return info

    with ThreadPoolExecutor(3) as pool:
        infos = list(pool.map(work, collect(args.paths)))
    if args.json:
        print(json.dumps(infos, indent=1, ensure_ascii=False))
        return
    for info in infos:
        print(info["file"])
        if "error" in info:
            print(f"  error: {info['error']}")
            continue
        print(f"  {describe(info)}")
        if "sheet" in info:
            print(f"  sheet: {info['sheet']} (12 frames, 4 per row, one every {info['sheet_step']}s)")
        if "sheet_error" in info:
            print(f"  sheet failed: {info['sheet_error']}")
        if "speech" in info:
            print(f"  speech: {info['speech']}")


if __name__ == "__main__":
    try:
        main()
    except EditError as err:
        die(err)
