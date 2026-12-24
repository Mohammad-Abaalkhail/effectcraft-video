#!/usr/bin/env python3
"""Inspect, preview and adjust an EffectCraft project from the command line.

  ec.py doctor                                  check EffectCraft, its CLI and ffmpeg
  ec.py new F.ecproj [--size 1920x1080] [--fps 30] [--duration 5] [--template ID]
  ec.py show F.ecproj                           layers of the open composition, top to bottom
  ec.py props F.ecproj LAYER [FILTER]           a layer's property paths, values and menu options
  ec.py frames F.ecproj 0.5 2 3.5 [--out S.png] one contact sheet of those times: look at it
  ec.py levels F.ecproj 0.5 2 3.5               brightness and colour averages, to match shots
  ec.py run F.ecproj STEPS.json [--save-as G]   run commands and save: [{"command": ID, "params": {...}}]
  ec.py commands FILTER                         command ids with their parameters
  ec.py effects FILTER                          effect ids by name or category
  ec.py fonts FILTER                            installed font families and their styles
"""
import argparse
import json
import math
import os
import re
import subprocess
import sys
import tempfile

from ec_common import APP_CLI, EditError, die, find_cli, need, run_commands


def project_path(path):
    path = os.path.abspath(os.path.expanduser(path))
    if not os.path.isfile(path):
        raise EditError(f"project not found: {path}")
    return path


def doctor(_):
    def version(path):
        out = subprocess.run([path, "--version"], capture_output=True, text=True)
        return (re.search(r"\d+(\.\d+)+", out.stdout) or [out.stderr.strip() or "?"])[0]
    cli = find_cli()
    ours = version(cli)
    print(f"effectcraft-cli {ours}: {cli}")
    for tool in ("ffmpeg", "ffprobe"):
        print(f"{tool}: {need(tool)}")
    if os.access(APP_CLI, os.X_OK) and version(APP_CLI) != ours:
        print(f"warning: the EffectCraft app is {version(APP_CLI)} but this CLI is {ours}. Editing works; "
              "controlling the open app window may not until both match.")


def new(args):
    out = os.path.abspath(os.path.expanduser(args.project))
    if os.path.exists(out):
        raise EditError(f"{out} already exists")
    if not out.endswith(".ecproj"):
        raise EditError("the project name must end in .ecproj")
    if args.template:
        known = [t["id"] for t in run_commands([("templates.list", {})])[0]]
        if args.template not in known:
            raise EditError(f"no template {args.template!r}; there are: {', '.join(known)}")
        steps = [("templates.create", {"id": args.template})]
    else:
        size = re.fullmatch(r"(\d+)x(\d+)", args.size)
        if not size:
            raise EditError("--size looks like 1920x1080")
        steps = [("comp.new", {"name": os.path.splitext(os.path.basename(out))[0], "width": int(size[1]),
                               "height": int(size[2]), "frameRate": args.fps, "duration": args.duration})]
    run_commands(steps, None, out)
    print(f"created: {out}")
    show(argparse.Namespace(project=out))


def show(args):
    comp = run_commands([("comp.info", {})], project_path(args.project))[0]
    if not comp:
        raise EditError("the project has no open composition")
    print(f"{comp['name']}: {comp['width']}x{comp['height']}, {comp['frameRate']:g} fps, {comp['duration']:.2f}s")
    for l in comp["layers"]:
        off = [k for k, on in (("hidden", l["switches"]["video"]), ("muted", l["switches"]["audio"])) if not on]
        print(f"  #{l['index']:<3} id {l['id']:<5} {l['in']:7.2f}-{l['out']:<7.2f} {l['type']:<12} {l['name']}"
              + (f"  ({', '.join(off)})" if off else ""))


def props(args):
    found = []

    def walk(node):
        if isinstance(node, list):
            for n in node:
                walk(n)
        elif isinstance(node, dict):
            if node.get("path") and "value" in node:
                found.append(node)
            for value in node.values():
                if isinstance(value, (list, dict)):
                    walk(value)

    layer = int(args.layer) if args.layer.isdigit() else args.layer
    walk(run_commands([("layer.tree", {"layer": layer})], project_path(args.project)))
    for p in found:
        if args.filter and args.filter.lower() not in p["path"].lower():
            continue
        if not args.filter and p["path"].startswith("materialOptions/"):
            continue
        line = f"{p['path']}  {p.get('type')}  {json.dumps(p['value'], ensure_ascii=False)[:90]}"
        if p.get("options"):
            line += "  menu: " + ", ".join(f"{o['value']}={o['label']}" for o in p["options"])
        if p.get("keys"):
            line += f"  [{len(p['keys'])} keys]"
        if p.get("expression"):
            line += "  [expression]"
        print(line)


def frames(args):
    project = project_path(args.project)
    comp = run_commands([("comp.info", {})], project)[0]
    if not comp:
        raise EditError("the project has no open composition")
    times = args.times
    if len(times) > 36:
        raise EditError("at most 36 frames per sheet")
    last = comp["duration"] - 1 / comp["frameRate"]
    times = [round(last, 3) if last < t <= comp["duration"] + 0.01 else t for t in times]  # "the end" = last frame
    late = [t for t in times if not 0 <= t < comp["duration"]]
    if late:
        raise EditError(f"times outside the composition (0-{comp['duration']:.2f}s): {late}")
    tall = comp["height"] > comp["width"]
    cols = args.columns or min(len(times), 6 if tall else 4)
    cell = args.width or max(160, min(960, 1800 // cols))
    out = os.path.abspath(os.path.expanduser(args.out or os.path.splitext(project)[0] + "-frames.png"))
    with tempfile.TemporaryDirectory(prefix="ecframes-") as tmp:
        names = [os.path.join(tmp, f"f{i:03}.png") for i in range(len(times))]
        run_commands([("comp.saveFrameAs", {"path": n, "time": t, "scale": min(1, cell / comp["width"]),
                                            "transparent": False}) for n, t in zip(names, times)], project)
        done = subprocess.run([need("ffmpeg"), "-v", "error", "-y", "-i", os.path.join(tmp, "f%03d.png"), "-vf",
                               f"tile={cols}x{math.ceil(len(times) / cols)}:padding=6:color=gray",
                               "-frames:v", "1", "-update", "1", out], capture_output=True, text=True)
        if done.returncode:
            raise EditError("contact sheet failed: " + done.stderr.strip()[-300:])
    print(f"sheet: {out}")
    for r in range(0, len(times), cols):
        print("  row: " + "  ".join(f"{t:g}s" for t in times[r:r + cols]))


def levels(args):
    steps = [("scopes.analyze", {"time": t, "scope": "waveformLuma", "size": 64}) for t in args.times]
    print("time     dark  mean  bright   red   green blue   (0 = black, 1 = white)")
    for t, r in zip(args.times, run_commands(steps, project_path(args.project))):
        luma, (red, green, blue) = r["luma"], r["mean"]
        print(f"{t:6.2f}s  {luma['min']:.2f}  {luma['mean']:.2f}  {luma['max']:.2f}     {red:.2f}  {green:.2f}  {blue:.2f}")


def run(args):
    raw = sys.stdin.read() if args.steps == "-" else open(args.steps, encoding="utf-8").read()
    try:
        steps = [(s["command"], s.get("params", {})) for s in json.loads(raw)]
    except (json.JSONDecodeError, KeyError, TypeError) as err:
        raise EditError(f"steps must be a JSON list of {{\"command\", \"params\"}}: {err}")
    project = project_path(args.project)
    target = os.path.abspath(os.path.expanduser(args.save_as)) if args.save_as else project
    try:
        results = run_commands(steps, project, target)
    except EditError as err:
        hint = "\nhint: menus take the option's number; see `ec.py props`" if "enum property" in str(err) else ""
        raise EditError(f"{err}{hint}\nnothing was saved")
    for (command, _), result in zip(steps, results):
        if result not in (None, {}):
            print(f"{command}: {json.dumps(result, ensure_ascii=False)[:300]}")
    print(f"saved: {target}")


def lookup(args):
    if args.action == "effects":
        for e in run_commands([("effect.list", {})])[0]:
            if args.filter.lower() in f"{e['id']} {e['name']} {e['category']}".lower():
                print(f"{e['id']}  {e['name']}  ({e['category']})")
        return
    if args.action == "fonts":
        for f in run_commands([("text.fonts", {})])[0]["families"]:
            if args.filter.lower() in f["family"].lower():
                print(f"{f['family']}: {', '.join(f['styles'])}")
        return
    listed = run_commands([("command.list", {})])[0]
    ids = [c["id"] for c in listed if args.filter.lower() in f"{c['id']} {c['label']}".lower()]
    if not ids:
        print("no match")
        return
    for c in run_commands([("command.describe", {"command": i}) for i in ids[:40]]):
        print(f"{c['id']}  {c.get('params') or '{}'}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="action", required=True)
    sub.add_parser("doctor").set_defaults(go=doctor)
    p = sub.add_parser("new"); p.add_argument("project"); p.add_argument("--size", default="1920x1080")
    p.add_argument("--fps", type=float, default=30); p.add_argument("--duration", type=float, default=5)
    p.add_argument("--template"); p.set_defaults(go=new)
    p = sub.add_parser("show"); p.add_argument("project"); p.set_defaults(go=show)
    p = sub.add_parser("props"); p.add_argument("project"); p.add_argument("layer")
    p.add_argument("filter", nargs="?"); p.set_defaults(go=props)
    p = sub.add_parser("frames"); p.add_argument("project"); p.add_argument("times", nargs="+", type=float)
    p.add_argument("--out"); p.add_argument("--columns", type=int)
    p.add_argument("--width", type=int, help="pixels per frame"); p.set_defaults(go=frames)
    p = sub.add_parser("levels"); p.add_argument("project"); p.add_argument("times", nargs="+", type=float)
    p.set_defaults(go=levels)
    p = sub.add_parser("run"); p.add_argument("project"); p.add_argument("steps")
    p.add_argument("--save-as"); p.set_defaults(go=run)
    for name in ("commands", "effects", "fonts"):
        p = sub.add_parser(name); p.add_argument("filter"); p.set_defaults(go=lookup)
    args = ap.parse_args()
    args.go(args)


if __name__ == "__main__":
    try:
        main()
    except (EditError, OSError) as err:
        die(err)
