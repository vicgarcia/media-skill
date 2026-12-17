#!/usr/bin/env python3
"""Save one frame per visual change in a video, with near-duplicates removed.

    python3 scripts/keyframes.py VIDEO -o DIR
    python3 scripts/keyframes.py talk.mp4 -o slides/ --threshold 0.05 --width 1280

For slide decks and screen recordings (then OCR each frame), picking B-roll,
or a quick storyboard. Frame 0 is always kept. DIR must be new or empty, so
duplicate removal never touches other files. Removing near-duplicates needs
ImageMagick 7; without it every scene change is kept.
"""

import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tools  # noqa: E402


def rmse(a, b):
    """Normalized RMSE difference between two images (0 = identical), via magick compare."""
    p = tools.run(tools.magick_cmd() + ["compare", "-metric", "RMSE", a, b, "null:"], check=False)
    m = re.search(r"\(([\d.eE+-]+)\)", p.stderr or "")
    if p.returncode > 1 or not m:  # 0 similar, 1 dissimilar, 2 error
        return 1.0
    return float(m.group(1))


def name_for(i, t):
    return "kf-%03d_%02dm%04.1fs.png" % (i, int(t) // 60, t % 60)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("video")
    ap.add_argument("-o", "--out", required=True, help="output directory (new or empty)")
    ap.add_argument("--threshold", type=float, default=0.03,
                    help="scene-change sensitivity, 0-1; lower finds subtler changes (default 0.03; try 0.1-0.3 for camera footage)")
    ap.add_argument("--diff", type=float, default=0.02,
                    help="drop a frame this similar to the last kept one, 0-1 RMSE (default 0.02)")
    ap.add_argument("--min-gap", type=float, default=0.5, help="seconds between kept frames (default 0.5)")
    ap.add_argument("--max", type=int, default=300, help="stop after this many frames (default 300)")
    ap.add_argument("--width", type=int, help="scale frames to this width (default: full size, best for OCR)")
    args = ap.parse_args()

    tools.require("ffmpeg", "finding keyframes")
    info = tools.media_info(args.video)
    if not info["video"]:
        tools.fail("%s has no video stream" % args.video)
    out = args.out
    if os.path.exists(out) and (not os.path.isdir(out) or os.listdir(out)):
        tools.fail("%s exists and is not empty; choose a new directory" % out)
    os.makedirs(out, exist_ok=True)
    tools.warn_slow_path(args.video)

    chain = []
    sdr, note = tools.sdr_filter(info["video"])
    chain.append("select='eq(n\\,0)+gt(scene\\,%g)'" % args.threshold)
    if sdr:
        chain.append(sdr)
    if args.width:
        chain.append("scale=%d:-2" % args.width)
    chain.append("showinfo")
    raw = os.path.join(out, "raw-%05d.png")
    cmd = tools.ffmpeg_cmd() + ["-loglevel", "info"] + tools.safe_input(args.video) + \
        ["-vf", ",".join(chain), "-fps_mode", "vfr", "-frames:v", str(args.max * 4), raw]
    p = tools.run(cmd, check=False)
    times = [float(x) for x in re.findall(r"\bpts_time:\s*([\d.]+)", p.stderr or "")]
    files = sorted(f for f in os.listdir(out) if f.startswith("raw-"))
    if p.returncode != 0 and not files:
        tools.fail("ffmpeg could not read frames: " + ((p.stderr or "").strip().splitlines() or ["?"])[-1])
    if len(times) != len(files):
        times = (times + [0.0] * len(files))[:len(files)]

    dedupe = tools.have("magick")
    kept, last_t, last_path = [], None, None
    for f, t in zip(files, times):
        path = os.path.join(out, f)
        drop = False
        if last_t is not None and t - last_t < args.min_gap:
            drop = True
        elif dedupe and last_path and rmse(last_path, path) < args.diff:
            drop = True
        if drop or len(kept) >= args.max:
            os.remove(path)
            continue
        kept.append((t, path))
        last_t, last_path = t, path

    print("%d keyframes from %s (%s) in %s/" % (len(kept), args.video, tools.human_time(info["duration"]),
                                                 out.rstrip("/")))
    for i, (t, path) in enumerate(kept, 1):
        final = os.path.join(out, name_for(i, t))
        os.rename(path, final)
        print("  %-8s %s" % (tools.human_time(t), os.path.basename(final)))
    if note:
        print(note)
    if not dedupe:
        print("(near-duplicates were not removed: install ImageMagick 7: %s)" % tools.install_hint("magick", short=True))
    if len(kept) >= args.max:
        print("stopped at --max %d frames; raise --threshold or --max" % args.max)
    return 0


if __name__ == "__main__":
    tools.main_wrapper(main)
