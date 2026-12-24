#!/usr/bin/env python3
"""Turn an edit plan (JSON) into an editable EffectCraft project.

  build_edit.py plan.json --check           validate and print the timeline, build nothing
  build_edit.py plan.json [--out F.ecproj]  build the project (default: <name>.ecproj beside the plan)
  build_edit.py plan.json --force           rebuild over a project that was edited since the last build

The plan format is in skills/edit-video/references/edit-plan.md.
"""
import argparse
import difflib
import hashlib
import json
import os
import re
import tempfile

import captions as caps
from ec_common import EditError, die, probe, run_commands, sdr_path, timecode

SIZES = {"horizontal": (1920, 1080), "vertical": (1080, 1920), "square": (1080, 1080),
         "portrait": (1080, 1350), "4k": (3840, 2160)}
LOOKS = {"warm film": 2, "cool night": 3, "bleach bypass": 4, "teal & orange": 5, "faded matte": 6, "monochrome": 7}
GRADE = {  # plan key -> Color Grading (Lumetri) property
    "intensity": "creative/lookIntensity", "exposure": "basicCorrection/tone/exposure",
    "contrast": "basicCorrection/tone/contrast", "highlights": "basicCorrection/tone/highlights",
    "shadows": "basicCorrection/tone/shadows", "whites": "basicCorrection/tone/whites",
    "blacks": "basicCorrection/tone/blacks", "temperature": "basicCorrection/whiteBalance/temperature",
    "tint": "basicCorrection/whiteBalance/tint", "saturation": "basicCorrection/saturation",
    "vibrance": "creative/adjustments/vibrance", "fadedFilm": "creative/adjustments/fadedFilm",
    "sharpen": "creative/adjustments/sharpen", "vignette": "vignette/vignetteAmount"}
OVERLAP = {"crossDissolve", "wipe", "push", "whip", "zoom"}
MOVES = {"push", "whip", "zoom"}  # transitions that move the whole clip
DIP = {"dipToBlack": "#000000", "dipToWhite": "#ffffff"}
DIRECTIONS = {"left": (-1, 0), "right": (1, 0), "up": (0, -1), "down": (0, 1)}
SILENT = -48.0

PLAN_KEYS = {"name", "size", "fps", "background", "clips", "audio", "titles", "captions", "grade", "fadeIn", "fadeOut", "overlays"}
CLIP_KEYS = {"file", "in", "out", "duration", "speed", "reverse", "fit", "focus", "zoom", "volume", "mute",
             "transition", "grade", "name"}
AUDIO_KEYS = {"file", "start", "in", "end", "volume", "fadeIn", "fadeOut", "loop", "duck"}
TITLE_KEYS = {"text", "subtitle", "start", "end", "style", "size", "font", "fontStyle", "color", "accent", "animation"}
CAPTION_KEYS = {"file", "size", "font", "fontStyle", "color", "style", "y", "maxWords", "pop", "offset", "highlight"}
OVERLAY_KEYS = {"file", "start", "end", "in", "fit", "position", "width", "opacity", "fadeIn", "fadeOut", "volume",
                "graded", "name"}
SELECTOR = "text/animators/animator/selectors/rangeSelector"
PRESETS = {"typewriter", "fadeUpCharacters", "bounceInWords", "trackingIn", "scramble", "blurIn", "jitter", "dropInLines"}


def check_keys(obj, allowed, where):
    if not isinstance(obj, dict):
        raise EditError(f"{where} must be an object, got {obj!r}")
    for key in obj:
        if key not in allowed and not key.startswith("_"):
            near = difflib.get_close_matches(key, allowed, 1)
            raise EditError(f"{where}: unknown key {key!r}" + (f" (did you mean {near[0]!r}?)" if near else ""))


def pick(value, options, where):
    if value not in options:
        raise EditError(f"{where}: {value!r} is not one of {', '.join(sorted(map(str, options)))}")
    return value


class Plan:
    """A validated plan with every time resolved to seconds on the frame grid."""

    def __init__(self, path):
        self.path = os.path.abspath(path)
        self.folder = os.path.dirname(self.path)
        self.warnings = []
        self._probed = {}
        try:
            data = json.load(open(self.path, encoding="utf-8"))
        except OSError as err:
            raise EditError(f"cannot read plan: {err}")
        except json.JSONDecodeError as err:
            raise EditError(f"plan is not valid JSON: {err}")
        check_keys(data, PLAN_KEYS, "plan")
        size = data.get("size", "horizontal")
        self.size = tuple(size) if isinstance(size, list) else SIZES[pick(size, SIZES, "size")]
        self.name = data.get("name") or os.path.splitext(os.path.basename(path))[0]
        self.fps = float(data.get("fps") or 30)
        self.background = data.get("background", "#000000")
        self.fade_in, self.fade_out = float(data.get("fadeIn", 0)), float(data.get("fadeOut", 0))
        self.grade = self._grade(data.get("grade"), "grade")
        if not data.get("clips"):
            raise EditError("plan needs at least one clip")
        self._clips(data["clips"])
        self._overlays(data.get("overlays", []))
        self._captions(data.get("captions"))
        self._titles(data.get("titles", []))
        self._audio(data.get("audio", []))

    def snap(self, seconds):
        return round(round(seconds * self.fps) / self.fps, 6)

    def media(self, file, where):
        path = os.path.normpath(os.path.join(self.folder, os.path.expanduser(file)))
        if path not in self._probed:
            try:
                info = probe(path)
                if info.get("hdr") and os.path.isfile(sdr_path(path, self.folder)):
                    info = {**probe(sdr_path(path, self.folder)), "original": path}
            except EditError as err:
                raise EditError(f"{where}: {err}")
            self._probed[path] = info
        return self._probed[path]

    def _grade(self, grade, where):
        if not grade:
            return None
        grade = {"look": grade} if isinstance(grade, str) else dict(grade)
        check_keys(grade, set(GRADE) | {"look"}, where)
        if grade.get("look"):
            name = grade["look"].lower().removeprefix("ec ")
            grade["look"] = pick(name, LOOKS, f"{where}.look")
        return grade

    def _clips(self, raw):
        self.clips, at = [], 0.0
        for i, spec in enumerate(raw):
            where = f"clip {i + 1}"
            check_keys(spec, CLIP_KEYS, where)
            if "file" not in spec:
                raise EditError(f"{where}: needs a file")
            info = self.media(spec["file"], where)
            if info["kind"] not in ("video", "image"):
                raise EditError(f"{where}: {spec['file']} has no picture; put it under \"audio\"")
            still = info["kind"] == "image"
            speed = float(spec.get("speed", 1))
            if speed <= 0:
                raise EditError(f"{where}: speed must be above 0 (use \"reverse\": true to play backwards)")
            if still:
                source = (0.0, float(spec.get("duration", 4)))
                speed = 1.0
            else:
                start = float(spec.get("in", 0))
                end = float(spec.get("out", start + float(spec["duration"]) * speed if "duration" in spec else info["duration"]))
                if start < 0 or end > info["duration"] + 0.05:
                    raise EditError(f"{where}: in/out {start}-{end}s is outside the file (0-{info['duration']}s)")
                source = (start, min(end, info["duration"]))
            length = self.snap((source[1] - source[0]) / speed)
            if length < 2 / self.fps:
                raise EditError(f"{where}: too short ({length:.3f}s)")

            trans = spec.get("transition") or {"type": "cut"}
            trans = {"type": trans} if isinstance(trans, str) else dict(trans)
            check_keys(trans, {"type", "duration", "direction"}, f"{where}.transition")
            kind = pick(trans.get("type", "cut"), OVERLAP | set(DIP) | {"cut"}, f"{where}.transition")
            if i == 0 and kind != "cut":
                raise EditError("clip 1: nothing to transition from; use the plan's \"fadeIn\"")
            default = {"cut": 0, "whip": 0.3, "zoom": 0.4}.get(kind, 0.5)
            span = self.snap(float(trans.get("duration", default)))
            direction = pick(trans.get("direction", "left"), DIRECTIONS, f"{where}.transition")
            if kind in OVERLAP:
                at -= span
            clip = {
                "index": i, "info": info, "still": still, "speed": speed, "source": source,
                "start": self.snap(at), "end": self.snap(at + length), "reverse": bool(spec.get("reverse")),
                "fit": pick(spec.get("fit", "fill"), {"fill", "fit", "blur"}, f"{where}.fit"),
                "focus": spec.get("focus", [0.5, 0.5]), "zoom": spec.get("zoom"),
                "volume": float(spec.get("volume", 0)), "has_audio": info["has_audio"] and not spec.get("mute"),
                "mute": bool(spec.get("mute")), "kind": kind, "span": span, "direction": direction,
                "grade": self._grade(spec.get("grade"), f"{where}.grade"),
                "name": f"{i + 1:02} {spec.get('name') or os.path.basename(info.get('original', info['file']))}"}
            zoom = clip["zoom"]
            if zoom is not None:
                if not (isinstance(zoom, list) and len(zoom) == 2):
                    raise EditError(f"{where}: zoom is [from, to], e.g. [1, 1.08]")
                if min(zoom) < 1 and clip["fit"] == "fill":
                    raise EditError(f"{where}: zoom below 1 shows the background; start from 1 or higher")
            self._clip_warnings(clip, where)
            self.clips.append(clip)
            at += length
        self.duration = self.clips[-1]["end"]
        for a, b in zip(self.clips, self.clips[1:]):
            used = (a["span"] if a["kind"] in OVERLAP else 0) + (b["span"] if b["kind"] in OVERLAP else 0)
            if used > a["end"] - a["start"] - 1 / self.fps:
                raise EditError(f"clip {a['index'] + 1} lasts {a['end'] - a['start']:.2f}s, shorter than its transitions ({used:.2f}s)")
        last = self.clips[-1]
        if last["kind"] in OVERLAP and last["span"] >= last["end"] - last["start"]:
            raise EditError(f"clip {last['index'] + 1} is shorter than its transition")

    def _clip_warnings(self, clip, where):
        info, (w, h) = clip["info"], self.size
        scale = max(w / info["width"], h / info["height"])
        if clip["fit"] != "fill":
            scale = min(w / info["width"], h / info["height"])
        biggest = scale * max(clip["zoom"] or [1])
        if biggest > 1.35:
            self.warnings.append(f"{where}: enlarged to {biggest:.0%} of its real size, will look soft")
        if clip["fit"] == "fill" and (w > h) != (info["width"] > info["height"]) and info["width"] != info["height"]:
            seen = (w / info["width"] if w / info["width"] < scale else h / info["height"]) / scale
            self.warnings.append(f"{where}: only {seen:.0%} of the picture shows after cropping; check \"focus\" or use \"fit\": \"blur\"")
        if info.get("hdr"):
            self.warnings.append(f"{where}: HDR footage, colours will look washed out; convert it with `majed.py hdr {os.path.basename(self.path)}`")
        if info.get("variable_fps"):
            self.warnings.append(f"{where}: variable frame rate; check lip sync")
        if clip["speed"] < 0.5 and info.get("fps", 0) * clip["speed"] < self.fps * 0.5:
            self.warnings.append(f"{where}: {clip['speed']:g}x speed on {info['fps']:g} fps footage will stutter")
        if info["has_audio"] and clip["has_audio"] and clip["speed"] != 1:
            self.warnings.append(f"{where}: speed change shifts the pitch of its sound; consider \"mute\": true")

    def _overlays(self, raw):
        self.overlays = []
        for i, spec in enumerate(raw):
            where = f"overlay {i + 1}"
            check_keys(spec, OVERLAY_KEYS, where)
            info = self.media(spec.get("file", ""), where)
            if info["kind"] not in ("video", "image"):
                raise EditError(f"{where}: {spec['file']} has no picture")
            start, source = self.snap(float(spec.get("start", 0))), float(spec.get("in", 0))
            longest = self.duration if info["kind"] == "image" else start + info["duration"] - source
            end = self.snap(min(float(spec.get("end", longest)), self.duration))
            if not 0 <= start < end or not 0 <= source < (info["duration"] or 1e9):
                raise EditError(f"{where}: start/in/end leave nothing to show")
            if end > longest + 0.05:
                raise EditError(f"{where}: the file only lasts until {longest:.2f}s; use an earlier \"end\"")
            fit = pick(spec.get("fit", "none" if "width" in spec else "fill"), {"fill", "fit", "none"}, f"{where}.fit")
            if "width" in spec and fit != "none":
                raise EditError(f"{where}: use either \"width\" or \"fit\"")
            see_through = info.get("alpha") or info["kind"] == "image"
            self.overlays.append({
                "info": info, "start": start, "end": min(end, self.snap(longest)), "source": source, "fit": fit,
                "width": spec.get("width"), "position": spec.get("position", [0.5, 0.5]),
                "opacity": float(spec.get("opacity", 100)), "volume": spec.get("volume"),
                "fadeIn": float(spec.get("fadeIn", 0)), "fadeOut": float(spec.get("fadeOut", 0)),
                "graded": bool(spec.get("graded", fit == "fill" and not see_through)),
                "name": spec.get("name") or f"Overlay {i + 1} {os.path.basename(info['file'])}"})

    def _captions(self, spec):
        self.captions = None
        if not spec:
            return
        spec = {"file": spec} if isinstance(spec, str) else dict(spec)
        check_keys(spec, CAPTION_KEYS, "captions")
        path = os.path.normpath(os.path.join(self.folder, os.path.expanduser(spec.get("file", ""))))
        cues = caps.parse(path)
        if spec.get("maxWords"):
            cues = caps.rechunk(cues, int(spec["maxWords"]))
        offset = float(spec.get("offset", 0))
        kept = []
        for cue in cues:
            start, end = self.snap(cue["start"] + offset), self.snap(cue["end"] + offset)
            if end <= 0 or start >= self.duration or end <= start:
                continue
            words = [self.snap(w["start"] + offset) for w in cue.get("words", [])]
            kept.append({"start": max(0, start), "end": min(self.duration, end), "text": cue["text"], "words": words})
        if len(kept) < len(cues):
            self.warnings.append(f"captions: {len(cues) - len(kept)} of {len(cues)} fall outside the video and were dropped")
        if not kept:
            raise EditError("captions: none fall inside the video; check \"offset\"")
        self.warnings += [f"caption {p}" for p in caps.problems(kept)]
        pick(spec.setdefault("style", "outline"), {"outline", "shadow", "box"}, "captions.style")
        if spec.get("highlight") and not all(c["words"] for c in kept):
            raise EditError("captions.highlight needs the time of each word: use Whisper JSON or caps.json, not SRT")
        self.captions = {**spec, "cues": kept}

    def _titles(self, raw):
        self.titles = []
        for i, spec in enumerate(raw):
            where = f"title {i + 1}"
            check_keys(spec, TITLE_KEYS, where)
            if not spec.get("text"):
                raise EditError(f"{where}: needs text")
            start = self.snap(float(spec.get("start", 0)))
            end = self.snap(float(spec.get("end", start + 4)))
            if not 0 <= start < end <= self.duration + 0.05:
                raise EditError(f"{where}: {start}-{end}s is outside the video (0-{self.duration:.2f}s)")
            pick(spec.get("style", "center"), {"center", "top", "lowerThird"}, f"{where}.style")
            pick(spec.get("animation", "slide"), PRESETS | {"slide", "fade", "none"}, f"{where}.animation")
            self.titles.append({**spec, "start": start, "end": min(end, self.duration)})

    def _audio(self, raw):
        self.audio = []
        for i, spec in enumerate(raw):
            where = f"audio {i + 1}"
            check_keys(spec, AUDIO_KEYS, where)
            info = self.media(spec.get("file", ""), where)
            if not info["has_audio"]:
                raise EditError(f"{where}: {spec['file']} has no sound")
            offset = float(spec.get("in", 0))
            start = self.snap(float(spec.get("start", 0)))
            end = self.snap(min(float(spec.get("end", self.duration)), self.duration))
            if not 0 <= offset < info["duration"] or start >= end:
                raise EditError(f"{where}: start/in/end leave nothing to play")
            pieces, at, source = [], start, offset
            while at < end - 1e-6:
                stop = self.snap(min(end, at + info["duration"] - source))
                if stop <= at:
                    break
                pieces.append((at, stop, source))
                at, source = stop, 0.0
                if not spec.get("loop"):
                    break
            if at < end - 0.1:
                self.warnings.append(f"{where}: ends at {timecode(at)}, before the video does; add \"loop\": true or a longer track")
                end = at
            self.audio.append({"info": info, "pieces": pieces, "keys": self._envelope(spec, start, end, where),
                               "name": f"Audio {i + 1} {os.path.basename(info['file'])}"})

    def _envelope(self, spec, start, end, where):
        """Volume keys: base level, fades, and ducking under captions or given ranges."""
        base = float(spec.get("volume", 0))
        fade_in, fade_out = float(spec.get("fadeIn", 0)), float(spec.get("fadeOut", 0))
        ranges, by = [], 0.0
        if spec.get("duck"):
            duck = spec["duck"]
            check_keys(duck, {"under", "by"}, f"{where}.duck")
            by = -abs(float(duck.get("by", 10)))
            if duck.get("under", "captions") == "captions":
                if not self.captions:
                    raise EditError(f"{where}.duck: \"under\": \"captions\" needs captions; give [[start, end], ...] instead")
                spans = [(c["start"], c["end"]) for c in self.captions["cues"]]
            else:
                spans = [(float(a), float(b)) for a, b in duck["under"]]
            for a, b in sorted(spans):  # join close ranges so the music does not pump
                if ranges and a - ranges[-1][1] < 1.0:
                    ranges[-1][1] = max(ranges[-1][1], b)
                else:
                    ranges.append([a, b])
        points = {start, end}
        if fade_in:
            points.add(start + fade_in)
        if fade_out:
            points.add(end - fade_out)
        for a, b in ranges:
            points |= {a - 0.25, a, b, b + 0.4}

        def level(t):
            depth = 0.0
            for a, b in ranges:
                if a <= t <= b:
                    depth = 1.0
                elif a - 0.25 < t < a:
                    depth = max(depth, (t - a + 0.25) / 0.25)
                elif b < t < b + 0.4:
                    depth = max(depth, 1 - (t - b) / 0.4)
            value = base + by * depth
            for length, distance in ((fade_in, t - start), (fade_out, end - t)):
                if length and distance < length:
                    value = SILENT + (value - SILENT) * max(0, distance) / length
            return round(max(SILENT, value), 2)
        return level if len(points) > 2 else base, sorted(p for p in points if start <= p <= end)

    def report(self):
        w, h = self.size
        lines = [f"{self.name}: {w}x{h}, {self.fps:g} fps, {timecode(self.duration)}"]
        for c in self.clips:
            source = "still" if c["still"] else f"{c['source'][0]:.2f}-{c['source'][1]:.2f}s"
            extra = [f"{c['speed']:g}x"] if c["speed"] != 1 else []
            extra += ["reversed"] if c["reverse"] else []
            extra += [f"{c['kind']} {c['span']:.2f}s"] if c["kind"] != "cut" else []
            lines.append(f"  {timecode(c['start'])}-{timecode(c['end'])}  {c['name']}  [{source}]" + (f"  {', '.join(extra)}" if extra else ""))
        for o in self.overlays:
            lines.append(f"  {o['name']}: {timecode(o['start'])}-{timecode(o['end'])}")
        if self.captions:
            lines.append(f"  captions: {len(self.captions['cues'])}")
        if self.titles:
            lines.append("  titles: " + "; ".join(f"{t['text']!r} {timecode(t['start'])}-{timecode(t['end'])}" for t in self.titles))
        for a in self.audio:
            lines.append(f"  {a['name']}: {timecode(a['pieces'][0][0])}-{timecode(a['pieces'][-1][1])}")
        same = {}  # one line per problem, however many clips share it
        for w in self.warnings:
            who, _, what = w.partition(": ")
            same.setdefault(what if who.startswith("clip ") else w, []).append(who.removeprefix("clip "))
        for what, who in same.items():
            lines.append(f"warning: {what}" if not what or not who[0].isdigit() else
                         f"warning: clip{'s' if len(who) > 1 else ''} {', '.join(who)}: {what}")
        return "\n".join(lines)

    def check_times(self):
        """Moments worth looking at: opening, middle of every transition or clip, titles, end."""
        times = {self.snap(min(0.5, self.duration / 2)), self.snap(self.duration - 2 / self.fps)}
        for c in self.clips:
            if c["kind"] in OVERLAP:
                times.add(self.snap(c["start"] + c["span"] / 2))
            times.add(self.snap((c["start"] + c["end"]) / 2))
        times |= {self.snap((t["start"] + t["end"]) / 2) for t in self.titles + self.overlays}
        times = sorted(times)
        return times if len(times) <= 24 else [times[round(i * (len(times) - 1) / 23)] for i in range(24)]


class Builder:
    def __init__(self, plan):
        self.plan = plan
        self.steps = []
        self.eased = []    # (layer, path) whose keys get smooth starts and stops
        self.slides = []   # (layer, from, to) titles that slide into place

    def do(self, command, **params):
        self.steps.append((command, params))

    def set(self, layer, path, value):
        self.do("prop.set", layer=layer, path=path, value=value)

    def key(self, layer, path, keys, ease=True):
        """keys: [(comp seconds, value)]. `ease` smooths starts and stops."""
        for t, v in keys:
            self.do("prop.addKey", layer=layer, path=path, time=t, timeBase="comp", value=v)
        if ease:
            self.eased.append((layer, path))

    def flush(self, project, out=None):
        steps, self.steps = self.steps, []
        return run_commands(steps, project, out or project)

    def build(self, out):
        plan = self.plan
        with tempfile.TemporaryDirectory(prefix="ecbuild-") as tmp:
            work = os.path.join(tmp, "work.ecproj")
            self._import(work)
            self._create(work)
            self._clips()
            self._precompose(work)
            self._transitions()
            self._finish()
            self.do("expr.errors")
            self.do("time.set", time=0)
            results = self.flush(work)
            self._ease(work)
            errors = results[-2]["errors"]
            if errors:
                raise EditError(f"expression errors after building: {json.dumps(errors)[:500]}")
            run_commands([("comp.info", {})], work, out)
        return out

    # 1. import media, create the composition
    def _import(self, work):
        plan = self.plan
        files = list(dict.fromkeys([x["info"]["file"] for x in plan.clips + plan.overlays + plan.audio]))
        results = run_commands([
            ("file.import", {"paths": files}),
            ("comp.new", {"name": plan.name, "width": plan.size[0], "height": plan.size[1], "frameRate": plan.fps,
                          "duration": plan.duration, "background": plan.background}),
            ("project.summary", {})], None, work)
        if results[0].get("errors") or len(results[0]["items"]) != len(files):
            raise EditError(f"import failed: {json.dumps(results[0], ensure_ascii=False)[:500]}")
        self.items = dict(zip(files, results[0]["items"]))
        sizes = {i["id"]: i.get("size") for i in results[2]["items"]}
        self.sizes = {f: sizes[n] for f, n in self.items.items()}

    # 2. create every layer, bottom to top, and remember the ids
    def _create(self, work):
        plan, made = self.plan, []

        def make(slot, command, **params):
            made.append((slot, len(self.steps)))
            self.do(command, **params)

        for a, track in enumerate(plan.audio):
            for p, (start, stop, source) in enumerate(track["pieces"]):
                make(("audio", a, p), "layer.addItem", item=self.items[track["info"]["file"]], index=1,
                     time=start - source, **{"in": start, "out": stop})
        for c in plan.clips:
            for part in (("bg", "main") if c["fit"] == "blur" else ("main",)):
                place = {"time": 0} if not c["still"] else {"time": c["start"], "duration": c["end"] - c["start"]}
                make((part, c["index"]), "layer.addItem", item=self.items[c["info"]["file"]], index=1, **place)
        for c in plan.clips:
            if c["kind"] in ("whip", "zoom"):
                make(("blur", c["index"]), "layer.newAdjustment", name=f"{c['kind']} blur {c['index'] + 1:02}")
            if c["kind"] in DIP:
                make(("dip", c["index"]), "layer.newSolid", name=f"dip {c['index'] + 1:02}", color=DIP[c["kind"]])
        def overlays(graded):
            for i, o in enumerate(plan.overlays):
                if o["graded"] == graded:
                    make(("overlay", i), "layer.addItem", item=self.items[o["info"]["file"]], index=1,
                         time=o["start"] - o["source"], **{"in": o["start"], "out": o["end"]})
        overlays(True)
        if plan.grade:
            make(("grade",), "layer.newAdjustment", name="Grade")
        overlays(False)
        if plan.captions:
            self._caption_layers(make)
        for i, title in enumerate(plan.titles):
            self._title_layers(make, i, title)
        if plan.fade_in or plan.fade_out:
            make(("fade",), "layer.newSolid", name="Fade", color="#000000")
        results = self.flush(work)
        self.layer = {slot: results[at]["layer"] for slot, at in made}
        self.order = [self.layer[slot] for slot, _ in made]

    def _text(self, spec, text, size, **extra):
        style = {"text": text, "size": size, "fill": spec.get("color", "#ffffff"),
                 "direction": "rtl" if caps.is_rtl(text) else "ltr", **extra}
        if spec.get("font"):
            style["font"] = spec["font"]
        if spec.get("fontStyle") or not spec.get("font"):  # the default font (Inter) reads better bold
            style["style"] = spec.get("fontStyle", "Bold")
        return style

    def _caption_layers(self, make):
        plan, spec, (w, h) = self.plan, self.plan.captions, self.plan.size
        tall = h > w
        size = spec.get("size") or round(min(w, h) * (0.066 if tall else 0.054))
        y = self.caption_y = float(spec.get("y", 0.70 if tall else 0.86)) * h
        rtl = any(caps.is_rtl(c["text"]) for c in spec["cues"])
        if spec["style"] == "box":
            make(("capbox",), "layer.newShape", kind="rounded", name="Caption box", size=[200, 100],
                 fill="#000000", strokeWidth=0, position=[w / 2, y])
        extra = {}
        if spec["style"] == "outline":
            extra = {"stroke": "#000000", "strokeWidth": max(2, round(size * 0.12)), "applyStroke": True,
                     "strokeOverFill": False, "lineJoin": "round"}
        box = [w * 0.08, y - size * 1.25, w * 0.84, size * 3.6]
        style = self._text(spec, " ", size, name="Captions", box=box, justify="center", **extra)
        style["direction"] = "rtl" if rtl else "ltr"
        make(("captions",), "layer.newText", **style)
        self.caption_size = size

    def _title_layers(self, make, i, spec):
        (w, h), text = self.plan.size, spec["text"]
        style, short, rtl = spec.get("style", "center"), min(w, h), caps.is_rtl(spec["text"])
        accent = spec.get("accent", "#ffd400")
        if style == "lowerThird":
            size = spec.get("size") or round(short * 0.062)
            room = w * 0.8
            size = min(size, room / max(1, len(text)) / 0.6)
            y = h * (0.74 if h > w else 0.82)
            if self.plan.captions:  # sit above the captions, never on them
                y = min(y, self.caption_y - self.caption_size * 2.1 - size * (1.0 if spec.get("subtitle") else 0))
            edge = w * 0.92 if rtl else w * 0.08
            gap = size * 0.45 * (-1 if rtl else 1)
            has_sub = bool(spec.get("subtitle"))
            tall = size * (2.1 if has_sub else 1.15)
            make(("title-bar", i), "layer.newShape", kind="rect", name=f"Title {i + 1} bar", size=[max(4, size * 0.12), tall],
                 fill=accent, strokeWidth=0, position=[edge, y - size * 0.38 + (tall - size * 1.15) / 2])
            side = "right" if rtl else "left"
            make(("title", i), "layer.newText", **self._text(spec, text, size, name=f"Title {i + 1}", justify=side,
                                                             position=[edge + gap, y]))
            if has_sub:
                make(("subtitle", i), "layer.newText", **self._text(
                    spec, spec["subtitle"], size * 0.6, name=f"Title {i + 1} subtitle", justify=side,
                    position=[edge + gap, y + size * 0.95]))
            return
        size = spec.get("size") or round(short * 0.1)
        y = h * (0.5 if style == "center" else 0.2 if h > w else 0.16)
        if spec.get("subtitle"):
            y -= size * 0.4
        lines = max(1, -(-len(text) * size * 0.56 // (w * 0.84)))
        make(("title", i), "layer.newText", **self._text(
            spec, text, size, name=f"Title {i + 1}", justify="center",
            box=[w * 0.08, y - size * 0.6 * lines, w * 0.84, size * 1.4 * (lines + 1)]))
        if spec.get("subtitle"):
            make(("subtitle", i), "layer.newText", **self._text(
                spec, spec["subtitle"], size * 0.45, name=f"Title {i + 1} subtitle", justify="center",
                box=[w * 0.08, y + size * 0.6 * lines + size * 0.15, w * 0.84, size * 2]))

    # 3. trim, scale and grade each clip
    def _clips(self):
        plan, (w, h) = self.plan, self.plan.size
        for layer in self.order:
            self.do("layer.arrange", layers=[layer], to="front")
        for c in plan.clips:
            for part in ("bg", "main"):
                layer = self.layer.get((part, c["index"]))
                if layer is None:
                    continue
                if not c["still"]:
                    if c["speed"] != 1:
                        self.do("layer.timeStretch", layers=[layer], percent=100 / c["speed"], hold="in")
                    self.do("layer.timing", layers=[layer], start=c["start"] - c["source"][0] / c["speed"],
                            **{"in": c["start"], "out": c["end"]})
                    if c["reverse"]:
                        self.do("layer.timeStretch", layers=[layer], op="reverse")
                sw, sh = self.sizes[c["info"]["file"]]
                cover = part == "bg" or c["fit"] == "fill"
                scale = (max if cover else min)(w / sw, h / sh) * 100
                fx, fy = c["focus"] if cover and part == "main" else (0.5, 0.5)
                self.set(layer, "transform/position",
                         [w / 2 + (0.5 - fx) * (sw * scale / 100 - w), h / 2 + (0.5 - fy) * (sh * scale / 100 - h)])
                if c["zoom"] and part == "main":
                    self.key(layer, "transform/scale", [(c["start"], [scale * c["zoom"][0]] * 2),
                                                        (c["end"], [scale * c["zoom"][1]] * 2)], ease=False)
                else:
                    self.set(layer, "transform/scale", [scale, scale])
                if part == "bg":
                    self.do("layer.rename", layer=layer, name=c["name"] + " blur")
                    self.do("effect.apply", effect="ec.blur.gaussian", layers=[layer])
                    self.set(layer, "effects/#1/blurriness", round(min(w, h) * 0.05 / (scale / 100)))
                    self.set(layer, "effects/#1/repeatEdge", True)
                    if c["info"]["has_audio"]:
                        self.do("layer.setSwitch", layers=[layer], switch="audio", value=False)
                    continue
                self.do("layer.rename", layer=layer, name=c["name"])
                if c["mute"] and c["info"]["has_audio"]:
                    self.do("layer.setSwitch", layers=[layer], switch="audio", value=False)
                if c["grade"]:
                    self._grade(layer, c["grade"])

    # 4. nest clips that move as a whole, so cropped edges never show
    def _precompose(self, work):
        plan, nest = self.plan, []
        for c in plan.clips:
            after = plan.clips[c["index"] + 1] if c["index"] + 1 < len(plan.clips) else None
            moves = c["kind"] in MOVES or (after and after["kind"] in MOVES)
            if moves or c["fit"] == "blur":
                nest.append((c, len(self.steps)))
                parts = [self.layer[k, c["index"]] for k in ("main", "bg") if (k, c["index"]) in self.layer]
                self.do("layer.precompose", layers=parts, name=c["name"], mode="move", adjustDuration=True)
        results = self.flush(work)
        self.nested = set()
        for c, at in nest:
            self.layer["main", c["index"]] = results[at]["layer"]
            self.nested.add(c["index"])

    # 5. transitions, dips and clip sound
    def _transitions(self):
        plan, (w, h) = self.plan, self.plan.size
        for c in plan.clips:
            layer, t0, t1 = self.layer["main", c["index"]], c["start"], c["start"] + c["span"]
            after = plan.clips[c["index"] + 1] if c["index"] + 1 < len(plan.clips) else None
            before = self.layer["main", c["index"] - 1] if c["index"] else None
            dx, dy = DIRECTIONS[c["direction"]]
            if c["kind"] in ("crossDissolve", "zoom"):
                self.key(layer, "transform/opacity", [(t0, 0), (t1, 100)], ease=c["kind"] == "zoom")
            if c["kind"] == "wipe":
                at = "effects/#2" if c["grade"] and c["index"] not in self.nested else "effects/#1"  # after its grade
                self.do("effect.apply", effect="ec.transition.linearwipe", layers=[layer])
                self.set(layer, f"{at}/angle", {(-1, 0): 90, (1, 0): 270, (0, -1): 180, (0, 1): 0}[dx, dy])
                self.set(layer, f"{at}/feather", round(min(w, h) * 0.06))
                self.key(layer, f"{at}/completion", [(t0, 100), (t1, 0)])
            if c["kind"] in ("push", "whip"):
                self.key(layer, "transform/position", [(t0, [w / 2 - dx * w, h / 2 - dy * h]), (t1, [w / 2, h / 2])])
                self.key(before, "transform/position", [(t0, [w / 2, h / 2]), (t1, [w / 2 + dx * w, h / 2 + dy * h])])
            if c["kind"] == "zoom":
                # Push into the outgoing clip, settle out of the incoming one (never below 100: edges would show).
                self.key(before, "transform/scale", [(t0, [100, 100]), (t1, [170, 170])])
                self.key(layer, "transform/scale", [(t0, [140, 140]), (t1, [100, 100])])
            if c["kind"] in ("whip", "zoom"):
                blur = self.layer["blur", c["index"]]
                self.do("layer.timing", layers=[blur], **{"in": t0, "out": t1})
                mid = plan.snap((t0 + t1) / 2)
                if c["kind"] == "whip":
                    # Mirror past the frame first, or the blur drags black in from outside it.
                    self.do("effect.apply", effect="ec.stylize.motiontile", layers=[blur])
                    self.set(blur, "effects/#1/outputWidth" if dx else "effects/#1/outputHeight", 130)
                    self.set(blur, "effects/#1/mirrorEdges", True)
                    self.do("effect.apply", effect="ec.blur.directional", layers=[blur])
                    self.set(blur, "effects/#2/direction", 90 if dx else 0)
                    self.key(blur, "effects/#2/length", [(t0, 0), (mid, max(w, h) * 0.08), (t1, 0)])
                else:
                    self.do("effect.apply", effect="ec.blur.ccradialfast", layers=[blur])
                    self.key(blur, "effects/#1/amount", [(t0, 0), (mid, 35), (t1, 0)])
            if c["kind"] in DIP:
                dip, half = self.layer["dip", c["index"]], plan.snap(c["span"] / 2)
                self.do("layer.timing", layers=[dip], **{"in": t0 - half, "out": t0 + half})
                self.key(dip, "transform/opacity", [(t0 - half, 0), (t0, 100), (t0 + half, 0)], ease=False)
            if c["has_audio"]:
                self._clip_sound(c, after, layer)

    def _clip_sound(self, c, after, layer):
        plan, v = self.plan, c["volume"]
        ramp_in = c["span"] if c["kind"] in OVERLAP else plan.fade_in if c["index"] == 0 else 0
        ramp_out = after["span"] if after and after["kind"] in OVERLAP else 0 if after else plan.fade_out
        if c["kind"] in DIP:
            ramp_in = c["span"] / 2
        if after and after["kind"] in DIP:
            ramp_out = after["span"] / 2
        keys = []
        if ramp_in:
            keys += [(c["start"], SILENT), (plan.snap(c["start"] + ramp_in), v)]
        if ramp_out:
            keys += [(plan.snap(c["end"] - ramp_out), v), (c["end"], SILENT)]
        if keys:
            self.key(layer, "audio/levels", [(t, [db, db]) for t, db in keys], ease=False)
        elif v:
            self.set(layer, "audio/levels", [v, v])

    def _grade(self, layer, grade):
        self.do("effect.apply", effect="ec.color.lumetri", layers=[layer])
        if grade.get("look"):
            self.set(layer, "effects/#1/creative/look", LOOKS[grade["look"]])
        for key, path in GRADE.items():
            if key in grade:
                self.set(layer, f"effects/#1/{path}", float(grade[key]))

    # 6. music, captions, titles, overall grade and fades
    def _finish(self):
        plan = self.plan
        for a, track in enumerate(plan.audio):
            level, points = track["keys"]
            for p, (start, stop, _) in enumerate(track["pieces"]):
                layer = self.layer["audio", a, p]
                self.do("layer.rename", layer=layer, name=track["name"] + (f" ({p + 1})" if p else ""))
                if callable(level):
                    times = sorted({start, stop} | {plan.snap(t) for t in points if start < t < stop})
                    self.key(layer, "audio/levels", [(t, [level(t)] * 2) for t in times], ease=False)
                elif level:
                    self.set(layer, "audio/levels", [level, level])
        for i, overlay in enumerate(plan.overlays):
            self._overlay(self.layer["overlay", i], overlay)
        if plan.grade:
            self._grade(self.layer["grade",], plan.grade)
        if plan.captions:
            self._captions()
        for i, title in enumerate(plan.titles):
            self._title(i, title)
        if plan.fade_in or plan.fade_out:
            keys = [(0, 100), (plan.snap(plan.fade_in), 0)] if plan.fade_in else [(0, 0)]
            if plan.fade_out:
                keys += [(plan.snap(plan.duration - plan.fade_out), 0), (plan.duration, 100)]
            self.key(self.layer["fade",], "transform/opacity", keys, ease=False)

    def _overlay(self, layer, o):
        (w, h), (sw, sh) = self.plan.size, self.sizes[o["info"]["file"]]
        scale = {"fill": max(w / sw, h / sh), "fit": min(w / sw, h / sh), "none": 1.0}[o["fit"]]
        if o["width"]:
            scale = o["width"] * w / sw
        self.do("layer.rename", layer=layer, name=o["name"])
        self.set(layer, "transform/scale", [scale * 100, scale * 100])
        self.set(layer, "transform/position", [o["position"][0] * w, o["position"][1] * h])
        keys = []
        if o["fadeIn"]:
            keys += [(o["start"], 0), (self.plan.snap(o["start"] + o["fadeIn"]), o["opacity"])]
        if o["fadeOut"]:
            keys += [(self.plan.snap(o["end"] - o["fadeOut"]), o["opacity"]), (o["end"], 0)]
        if keys:
            self.key(layer, "transform/opacity", keys)
        else:
            self.set(layer, "transform/opacity", o["opacity"])
        if o["info"]["has_audio"]:
            if o["volume"] is None:
                self.do("layer.setSwitch", layers=[layer], switch="audio", value=False)
            else:
                self.set(layer, "audio/levels", [float(o["volume"])] * 2)

    def _highlight(self, layer, cues, color):
        """Colour each word as it is said: a one-word text selector that steps along."""
        self.do("layer.addTextAnimator", layer=layer, properties=["fillColor"], name="Spoken word")
        self.set(layer, f"{SELECTOR}/advanced/units", 1)     # count, not percent
        self.set(layer, f"{SELECTOR}/advanced/basedOn", 2)   # words
        self.set(layer, f"{SELECTOR}/advanced/smoothness", 0)
        self.set(layer, "text/animators/animator/properties/fillColor", color)
        steps = {}
        for cue in cues:
            steps[cue["start"]] = (0, 0)
            for i, at in enumerate(cue["words"]):
                steps[min(max(at, cue["start"]), cue["end"])] = (i, i + 1)
        picked = []
        for at, pair in sorted(steps.items()):
            for end, value in zip(("start", "end"), pair):
                self.do("prop.addKey", layer=layer, path=f"{SELECTOR}/{end}", time=at, timeBase="comp", value=value)
                picked.append({"layer": layer, "path": f"{SELECTOR}/{end}", "time": at})
        self.do("keys.select", keys=picked, timeBase="comp")
        self.do("keys.interpolation", interpolation="hold")
        self.do("keys.deselectAll")

    def _captions(self):
        spec, layer, size = self.plan.captions, self.layer["captions",], self.caption_size
        cues, keys = spec["cues"], [(0, "")]
        for i, cue in enumerate(cues):
            keys.append((cue["start"], cue["text"]))
            if i + 1 == len(cues) or cues[i + 1]["start"] > cue["end"] + 1e-6:
                keys.append((cue["end"], ""))
        self.key(layer, "text/sourceText", [(t, v) for t, v in keys if t < self.plan.duration or v], ease=False)
        if spec.get("highlight"):
            self._highlight(layer, cues, spec["highlight"])
        if spec["style"] == "shadow":
            self.do("effect.apply", effect="ec.perspective.dropshadow", layers=[layer])
            for path, value in (("opacity", 85), ("distance", size * 0.05), ("softness", size * 0.25)):
                self.set(layer, f"effects/#1/{path}", value)
        if spec["style"] == "box":
            box = self.layer["capbox",]
            find = 'var l=thisComp.layer("Captions"); var r=l.sourceRectAtTime(time,false); '
            self.do("prop.setExpression", layer=box, path="contents/group/contents/rect/size", expression=find +
                    f"r.width>1 ? [r.width+{size * 0.7:.0f}, r.height+{size * 0.5:.0f}] : [0,0]")
            self.do("prop.setExpression", layer=box, path="transform/position", expression=find +
                    "var p=l.toComp([r.left+r.width/2, r.top+r.height/2]); [p[0],p[1]]")
            self.set(box, "contents/group/contents/rect/roundness", size * 0.25)
            self.set(box, "transform/opacity", 75)
        if spec.get("pop"):
            self.do("prop.setExpression", layer=layer, path="transform/scale", expression=(
                "var s=text.sourceText; var v=100; if (s.numKeys>0) { var k=s.nearestKey(time).index; "
                "if (s.key(k).time>time) k--; if (k>0) v=ease(time-s.key(k).time,0,0.12,86,100); } [v,v]"))

    def _title(self, i, spec):
        plan, start, end = self.plan, spec["start"], spec["end"]
        how = spec.get("animation", "slide")
        move = min(0.5, (end - start) / 3)
        for n, part in enumerate(("title-bar", "title", "subtitle")):
            layer = self.layer.get((part, i))
            if layer is None:
                continue
            self.do("layer.timing", layers=[layer], **{"in": start, "out": end})
            if how == "none":
                continue
            lag = plan.snap(0.08 * n) if how == "slide" else 0
            t0, t1 = plan.snap(start + lag), plan.snap(start + lag + move)
            keys = [(plan.snap(end - move * 0.7), 100), (end, 0)]
            if how in PRESETS and part == "title":
                self.do("layer.applyTextPreset", layer=layer, preset=how)
            else:
                keys = [(t0, 0), (t1, 100)] + keys
            self.key(layer, "transform/opacity", keys)
            if how == "slide":
                self.slides.append((layer, t0, t1))

    def _ease(self, work):
        """Second look at the built project: slide titles from where they sit, then ease every key."""
        offset = min(self.plan.size) * 0.035
        if self.slides:
            at = run_commands([("prop.get", {"layer": l, "path": "transform/position"}) for l, _, _ in self.slides], work, work)
            for (layer, t0, t1), prop in zip(self.slides, at):
                x, y = prop["value"][:2]
                self.key(layer, "transform/position", [(t0, [x, y + offset]), (t1, [x, y])])
            self.flush(work)
        eased = list(dict.fromkeys(self.eased))
        if not eased:
            return
        props = run_commands([("prop.get", {"layer": l, "path": p}) for l, p in eased], work, work)
        for (layer, path), prop in zip(eased, props):
            for key in prop["keys"]:
                for side in ("in", "out"):
                    self.do("keys.setEase", layer=layer, path=path, time=key["layerTime"], side=side, speed=0, influence=45)
        self.flush(work)


def digest(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("plan")
    ap.add_argument("--out", help="project to write (.ecproj)")
    ap.add_argument("--check", action="store_true", help="validate and print the timeline only")
    ap.add_argument("--force", action="store_true", help="replace a project edited since the last build")
    args = ap.parse_args()
    plan = Plan(args.plan)
    print(plan.report())
    if args.check:
        return
    out = os.path.abspath(args.out or os.path.join(plan.folder, re.sub(r"[/:]", "-", plan.name) + ".ecproj"))
    if not out.endswith(".ecproj"):
        raise EditError("--out must end in .ecproj")
    stamp = os.path.join(os.path.dirname(out), f".{os.path.basename(out)}.built")
    if os.path.exists(out) and not args.force:
        if not os.path.exists(stamp) or open(stamp).read().strip() != digest(out):
            raise EditError(f"{out} has changes this script did not make; use another --out, or --force to replace them")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    Builder(plan).build(out)
    with open(stamp, "w") as f:
        f.write(digest(out))
    print(f"built: {out}")
    print(f"look at: {json.dumps(plan.check_times())}")


if __name__ == "__main__":
    try:
        main()
    except EditError as err:
        die(err)
