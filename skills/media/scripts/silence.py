#!/usr/bin/env python3
"""Find the pauses in a video or audio file, and write an edit spec that cuts them out.

    python3 scripts/silence.py talk.mp4                       # list silences and the ranges to keep
    python3 scripts/silence.py talk.mp4 --spec tight.json     # then: video_edit.py tight.json
    python3 scripts/silence.py talk.mp4 --min 0.8 --noise -35 --pad 0.15

A pause is audio quieter than --noise dB for at least --min seconds. Each kept
range gets --pad seconds of breathing room on both sides.
"""

import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tools  # noqa: E402


def detect(path, noise_db, min_len):
    cmd = tools.ffmpeg_cmd() + ["-loglevel", "info"] + tools.safe_input(path) + \
        ["-map", "0:a:0", "-af", "silencedetect=noise=%gdB:d=%g" % (noise_db, min_len), "-f", "null", "-"]
    p = tools.run(cmd, check=False)
    if p.returncode != 0:
        tools.fail("ffmpeg could not read the audio of %s" % path)
    starts = [float(x) for x in re.findall(r"silence_start:\s*(-?[\d.]+)", p.stderr)]
    ends = [float(x) for x in re.findall(r"silence_end:\s*([\d.]+)", p.stderr)]
    return starts, ends


def keep_ranges(starts, ends, duration, pad, min_keep=0.3):
    """Ranges between silences, padded, merged, and clipped to the file."""
    silences = []
    for i, s in enumerate(starts):
        e = ends[i] if i < len(ends) else duration
        silences.append((max(0.0, s), min(duration, e)))
    keep, t = [], 0.0
    for s, e in silences:
        if s > t:
            keep.append((t, s))
        t = max(t, e)
    if t < duration:
        keep.append((t, duration))
    padded = []
    for a, b in keep:
        a, b = max(0.0, a - pad), min(duration, b + pad)
        if padded and a <= padded[-1][1]:
            padded[-1] = (padded[-1][0], max(padded[-1][1], b))
        else:
            padded.append((a, b))
    return [(round(a, 3), round(b, 3)) for a, b in padded if b - a >= min_keep]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input")
    ap.add_argument("--noise", type=float, default=-35, help="silence threshold in dB (default -35; -45 for quiet rooms)")
    ap.add_argument("--min", type=float, default=0.7, help="shortest pause to cut, seconds (default 0.7)")
    ap.add_argument("--pad", type=float, default=0.15, help="seconds kept around speech (default 0.15)")
    ap.add_argument("--spec", help="write a video_edit.py spec that keeps only the speech")
    ap.add_argument("--json", action="store_true", help="print the ranges as JSON")
    args = ap.parse_args()

    info = tools.media_info(args.input)
    if not info["audio"]:
        tools.fail("%s has no audio track" % args.input)
    duration = info["duration"]
    starts, ends = detect(args.input, args.noise, args.min)
    keep = keep_ranges(starts, ends, duration, args.pad)
    kept = sum(b - a for a, b in keep)
    if args.json:
        print(json.dumps({"duration": duration, "silences": list(zip(starts, ends)), "keep": keep}, indent=1))
    else:
        print("%s: %d pauses of %gs or more; keeping %d ranges, %s of %s (%.0f%%)" % (
            args.input, len(starts), args.min, len(keep), tools.human_time(kept), tools.human_time(duration),
            100.0 * kept / duration if duration else 0))
        for a, b in keep:
            print("  keep %s-%s" % (tools.human_time(a), tools.human_time(b)))
    if args.spec:
        if not keep:
            tools.fail("nothing left after removing silence; try a lower --noise (e.g. -45)")
        spec_dir = os.path.dirname(os.path.abspath(args.spec))
        src = os.path.relpath(os.path.abspath(args.input), spec_dir)
        is_video = bool(info["video"]) and not info["video"]["image"]
        if not is_video:
            tools.fail("--spec needs a video; for audio, cut the ranges with ffmpeg (see references/ffmpeg-edit.md)")
        v = info["video"]
        spec = {
            "size": [v["display_width"] - v["display_width"] % 2, v["display_height"] - v["display_height"] % 2],
            "fps": round(v["fps"] or 30, 3),
            "clips": [{"video": src, "in": a, "out": b} for a, b in keep],
            "out": os.path.splitext(os.path.basename(args.input))[0] + "-tight.mp4",
        }
        with open(args.spec, "w") as f:
            json.dump(spec, f, indent=2)
        print("wrote %s (%d clips); render it with video_edit.py" % (args.spec, len(keep)))
    return 0


if __name__ == "__main__":
    tools.main_wrapper(main)
