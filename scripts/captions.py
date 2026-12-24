#!/usr/bin/env python3
"""Read captions, and check or re-chunk them for on-screen reading.

Reads SRT, VTT, and JSON with word timing: Whisper output or Majed video's caps.json.

  captions.py FILE.srt                       check reading speed, overlaps, line length
  captions.py FILE.srt --max-words 4 -o OUT  split into short cues (social style)
"""
import argparse
import json
import re
import sys

from ec_common import EditError, die

TIME = re.compile(r"(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{1,3})")
RTL = re.compile(r"[\u0590-\u08ff\ufb1d-\ufdff\ufe70-\ufeff]")


def is_rtl(text):
    return bool(RTL.search(text or ""))


def _seconds(text):
    m = TIME.search(text)
    if not m:
        raise EditError(f"bad caption time: {text!r}")
    h, mi, s, ms = m.groups()
    return int(h or 0) * 3600 + int(mi) * 60 + int(s) + int(ms.ljust(3, "0")) / 1000


def _from_words(path, data):
    """Cues from Whisper JSON (segments) or Majed video's caps.json (cards), keeping word times."""
    if "cards" in data:
        rows = [(c["s"], c["e"], [(w["t"], w["s"], w["e"]) for w in c["w"]]) for c in data["cards"]]
    else:
        rows = [(s["start"], s["end"], [(w["word"], w["start"], w["end"]) for w in s.get("words", [])])
                for s in data.get("segments", [])]
        if rows and not any(words for _, _, words in rows):
            raise EditError(f"{path} has no word timing; transcribe with --word_timestamps True")
    cues = []
    for start, end, words in rows:
        flat = []
        for text, a, b in words:  # one entry per written word, so highlighting can count them
            parts = text.split()
            for i, part in enumerate(parts):
                step = (b - a) / len(parts)
                flat.append({"text": part, "start": round(a + step * i, 3), "end": round(a + step * (i + 1), 3)})
        if flat:
            cues.append({"start": float(start), "end": float(end), "text": " ".join(w["text"] for w in flat), "words": flat})
    return cues


def parse(path):
    """[{start, end, text, words?}] in time order."""
    try:
        raw = open(path, encoding="utf-8-sig").read()
    except (OSError, UnicodeDecodeError) as err:
        raise EditError(f"cannot read captions {path}: {err}")
    if path.lower().endswith(".json"):
        try:
            cues = _from_words(path, json.loads(raw))
        except (ValueError, KeyError, TypeError, AttributeError) as err:
            raise EditError(f"{path} is not Whisper or caps.json output: {err!r}")
        if not cues:
            raise EditError(f"no captions found in {path}")
        return sorted(cues, key=lambda c: c["start"])
    cues = []
    for block in re.split(r"\n\s*\n", raw.replace("\r\n", "\n").replace("\r", "\n")):
        lines = [l.strip() for l in block.strip().split("\n")]
        at = next((i for i, l in enumerate(lines) if "-->" in l), None)
        if at is None:
            continue
        start, end = lines[at].split("-->")[:2]
        text = " ".join(l for l in lines[at + 1:] if l)
        text = re.sub(r"<[^>]+>|\{\\[^}]*\}", "", text).strip()
        if text:
            cues.append({"start": _seconds(start), "end": _seconds(end), "text": text})
    if not cues:
        raise EditError(f"no captions found in {path}")
    cues.sort(key=lambda c: c["start"])
    return cues


def rechunk(cues, max_words):
    """Split long cues: on real word times when known, else evenly by characters."""
    out = []
    for cue in cues:
        words = cue["text"].split()
        count = -(-len(words) // max_words)
        size = -(-len(words) // count)
        if cue.get("words"):
            groups = [cue["words"][i:i + size] for i in range(0, len(words), size)]
            starts = [cue["start"]] + [g[0]["start"] for g in groups[1:]] + [cue["end"]]
            out += [{"start": a, "end": b, "text": " ".join(w["text"] for w in g), "words": g}
                    for g, a, b in zip(groups, starts, starts[1:])]
            continue
        groups = [" ".join(words[i:i + size]) for i in range(0, len(words), size)]
        total, at = sum(map(len, groups)), cue["start"]
        for group in groups:
            end = at + (cue["end"] - cue["start"]) * len(group) / total
            out.append({"start": round(at, 3), "end": round(end, 3), "text": group})
            at = end
    return out


def problems(cues, max_cps=20):
    found = []
    for i, cue in enumerate(cues):
        length = cue["end"] - cue["start"]
        label = f"#{i + 1} at {cue['start']:.2f}s"
        if length <= 0:
            found.append(f"{label}: ends before it starts")
            continue
        if len(cue["text"]) / length > max_cps:
            found.append(f"{label}: {len(cue['text']) / length:.0f} characters/s, too fast to read")
        if i + 1 < len(cues) and cue["end"] > cues[i + 1]["start"] + 0.001:
            found.append(f"{label}: overlaps the next caption")
    return found


def to_srt(cues):
    def stamp(s):
        ms = round(s * 1000)
        return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}"
    return "\n".join(
        f"{i}\n{stamp(c['start'])} --> {stamp(c['end'])}\n{c['text']}\n" for i, c in enumerate(cues, 1))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file")
    ap.add_argument("--max-words", type=int, help="split cues to at most this many words")
    ap.add_argument("-o", "--out", help="write the result as SRT")
    args = ap.parse_args()
    cues = parse(args.file)
    if args.max_words:
        cues = rechunk(cues, max(1, args.max_words))
    if args.out:
        if not args.out.lower().endswith(".srt"):
            raise EditError("--out writes SRT; name it something.srt")
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(to_srt(cues))
        print(f"wrote {args.out}")
    print(f"{len(cues)} captions, {cues[0]['start']:.2f}s to {cues[-1]['end']:.2f}s"
          f"{', right-to-left' if any(is_rtl(c['text']) for c in cues) else ''}")
    for p in problems(cues):
        print(f"warning: {p}")


if __name__ == "__main__":
    try:
        main()
    except EditError as err:
        die(err)
