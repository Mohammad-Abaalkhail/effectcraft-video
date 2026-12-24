"""Shared helpers: find the EffectCraft CLI, run engine commands, read media facts."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys

APP_CLI = "/Applications/EffectCraft.app/Contents/MacOS/effectcraft-cli"
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp", ".bmp", ".psd", ".exr", ".tga", ".heic"}
AUDIO_EXT = {".mp3", ".m4a", ".wav", ".aac", ".aif", ".aiff", ".flac", ".ogg", ".opus"}


class EditError(Exception):
    """A problem the user or Claude can fix; printed without a traceback."""


def die(message):
    print(f"error: {message}", file=sys.stderr)
    sys.exit(1)


def find_cli():
    """$EFFECTCRAFT_CLI, then ~/.local/bin (what the MCP server uses), PATH, the app."""
    for path in (
        os.environ.get("EFFECTCRAFT_CLI"),
        os.path.expanduser("~/.local/bin/effectcraft-cli"),
        shutil.which("effectcraft-cli"),
        APP_CLI,
    ):
        if path and os.access(path, os.X_OK):
            return path
    raise EditError(
        "effectcraft-cli not found. Install EffectCraft, or set EFFECTCRAFT_CLI to its path."
    )


def need(tool):
    path = shutil.which(tool)
    if not path:
        raise EditError(f"{tool} not found. Install it with: brew install ffmpeg")
    return path


def run_commands(steps, project=None, save_as=None):
    """Run engine commands headless in one process; returns each step's result."""
    args = [find_cli(), "run", "--commands", "-", "--json"]
    args += ["--project", project] if project else ["--empty"]
    if save_as:
        args += ["--save-as", save_as]
    payload = json.dumps([{"command": c, "params": p} for c, p in steps])
    proc = subprocess.run(args, input=payload, capture_output=True, text=True)
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError:
        raise EditError((proc.stderr or proc.stdout).strip() or "effectcraft-cli gave no output")
    if isinstance(data, dict) and data.get("error"):
        match = re.search(r"\(step (\d+)\)\s*$", data["error"])
        where = ""
        if match and int(match[1]) < len(steps):  # EffectCraft counts steps from 0
            where = f"\n  step was: {json.dumps(steps[int(match[1])], ensure_ascii=False)[:400]}"
        raise EditError(f"EffectCraft: {data['error']}{where}")
    results = data["result"] if isinstance(data, dict) else data
    return [r.get("result") for r in results]


def _ratio(text):
    try:
        a, b = text.split("/")
        return float(a) / float(b) if float(b) else 0.0
    except (ValueError, AttributeError):
        return 0.0


def probe(path):
    """Media facts from ffprobe, with size as displayed (rotation applied)."""
    if not os.path.isfile(path):
        raise EditError(f"file not found: {path}")
    proc = subprocess.run(
        [need("ffprobe"), "-v", "error", "-show_format", "-show_streams", "-of", "json", path],
        capture_output=True, text=True,
    )
    if proc.returncode:
        raise EditError(f"cannot read {path}: {proc.stderr.strip()}")
    data = json.loads(proc.stdout)
    streams = data.get("streams", [])
    video = next(
        (s for s in streams if s.get("codec_type") == "video"
         and not s.get("disposition", {}).get("attached_pic")), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    ext = os.path.splitext(path)[1].lower()
    kind = "image" if ext in IMAGE_EXT else "video" if video else "audio" if audio else "unknown"
    info = {
        "file": path,
        "kind": kind,
        "duration": None if kind == "image" else round(float(data.get("format", {}).get("duration") or 0), 3),
        "has_audio": bool(audio),
    }
    if video:
        w, h = video["width"], video["height"]
        rotation = 0
        for side in video.get("side_data_list", []):
            rotation = int(side.get("rotation", rotation) or 0)
        if abs(rotation) % 180 == 90:
            w, h = h, w
        avg, base = _ratio(video.get("avg_frame_rate")), _ratio(video.get("r_frame_rate"))
        info.update(width=w, height=h, codec=video.get("codec_name"), fps=round(avg or base, 3))
        info["variable_fps"] = bool(kind == "video" and avg and base and abs(avg - base) / base > 0.02)
        info["hdr"] = video.get("color_transfer") in ("arib-std-b67", "smpte2084")
        info["alpha"] = bool(re.match(r"yuva|rgba|argb|abgr|bgra|gbrap|ya\d", video.get("pix_fmt", "")))
    return info


def sdr_path(path, folder):
    """Where the SDR copy of an HDR clip lives; changes if the clip does."""
    stat = os.stat(path)
    key = hashlib.sha1(f"{path}|{stat.st_size}|{int(stat.st_mtime)}".encode()).hexdigest()[:8]
    return os.path.join(folder, "sdr", f"{os.path.splitext(os.path.basename(path))[0]}-{key}.mov")


def timecode(seconds):
    m, s = divmod(max(0.0, seconds), 60)
    return f"{int(m)}:{s:05.2f}"
