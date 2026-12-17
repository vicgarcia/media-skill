#!/usr/bin/env python3
"""One image that summarizes a video: N evenly spaced frames in a grid, labeled with timestamps.

    python3 scripts/contact_sheet.py VIDEO                      # VIDEO-sheet.jpg, 16 frames
    python3 scripts/contact_sheet.py VIDEO -n 25 -o sheet.jpg
    python3 scripts/contact_sheet.py VIDEO --start 1:00 --end 2:00
    python3 scripts/contact_sheet.py VIDEO --at 12.5 --at 1:03  # exact frames, one per --at

Seeks to each frame instead of decoding the whole file, so it is fast on any
length. The sheet fits in 1500x1500 so it can be viewed directly. Labels need
ImageMagick 7; without it the grid is built by ffmpeg and the timestamps are
printed instead.
"""

import argparse
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tools  # noqa: E402


def label_height(tile_w):
    return int(pointsize(tile_w) * 1.6) + 6


def pointsize(tile_w):
    return max(11, min(24, tile_w // 18))


def layout(n, aspect, max_px, cols=None):
    """Pick the column count that gives the biggest tiles inside max_px x max_px. Returns (cols, tile_w)."""
    best = None
    for c in ([cols] if cols else range(1, n + 1)):
        c = max(1, min(n, c))
        r = int(math.ceil(n / float(c)))
        w = max_px / float(c) - 6
        # shrink until the rows, including their labels, fit the height too
        while w > 32 and r * (w / aspect + label_height(int(w)) + 6) > max_px:
            w *= 0.97
        w = tools.even(w)
        key = (w, -(c * r - n))  # biggest tiles, then fewest empty cells
        if best is None or key > best[0]:
            best = (key, c, w)
    return best[1], max(32, best[2])


def grab_frames(video, times, width, workdir, vf_extra=""):
    """Extract one frame per timestamp, scaled to width. Returns [(time, path)]."""
    frames = []
    for i, t in enumerate(times):
        out = os.path.join(workdir, "f%04d.png" % i)
        cmd = tools.ffmpeg_cmd() + ["-loglevel", "error", "-ss", "%.3f" % t] + tools.safe_input(video) + \
            ["-frames:v", "1", "-vf", vf_extra + "scale=%d:-2" % width, out]
        tools.run(cmd, check=False)
        if not os.path.exists(out):  # seeking past the last keyframe: step back slightly
            tools.run(tools.ffmpeg_cmd() + ["-loglevel", "error", "-sseof", "-0.5"] + tools.safe_input(video) +
                      ["-frames:v", "1", "-update", "1", "-vf", vf_extra + "scale=%d:-2" % width, out], check=False)
        if os.path.exists(out):
            frames.append((t, out))
    return frames


def label(t, duration):
    if duration >= 3600:
        h, rem = divmod(int(t), 3600)
        return "%d:%02d:%02d" % (h, rem // 60, rem % 60)
    return "%d:%04.1f" % (int(t) // 60, t % 60)


def build_sheet(frames, cols, out, duration, tile_w):
    if tools.have("magick"):
        font = tools.find_font()
        cmd = tools.magick_cmd() + ["montage"]
        if font:
            cmd += ["-font", font]
        cmd += ["-pointsize", str(pointsize(tile_w)), "-fill", "#eeeeee", "-background", "#1a1a1a"]
        for t, path in frames:
            cmd += ["-label", label(t, duration), path]
        cmd += ["-tile", "%dx" % cols, "-geometry", "+3+3", "-quality", "85", out]
        tools.run(cmd)
        return True
    # ffmpeg-only: tile filter over the extracted frames, no labels
    workdir = os.path.dirname(frames[0][1])
    listing = os.path.join(workdir, "frames.txt")
    with open(listing, "w") as f:
        for _, path in frames:
            f.write("file '%s'\n" % os.path.basename(path))
    rows = int(math.ceil(len(frames) / float(cols)))
    tools.run(tools.ffmpeg_cmd() + ["-loglevel", "error", "-f", "concat", "-safe", "0", "-i", listing,
                                    "-vf", "tile=%dx%d:padding=4:margin=4:color=0x1a1a1a" % (cols, rows),
                                    "-frames:v", "1", "-q:v", "3", out])
    return False


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("video")
    ap.add_argument("-o", "--out", help="output image (default: VIDEO-sheet.jpg in the current directory)")
    ap.add_argument("-n", "--frames", type=int, default=16, help="number of frames (default 16, max 36)")
    ap.add_argument("--cols", type=int, help="columns (default: chosen for the aspect ratio)")
    ap.add_argument("--start", help="first time to sample (seconds or m:ss)")
    ap.add_argument("--end", help="last time to sample")
    ap.add_argument("--at", action="append", help="sample this exact time (repeatable); overrides -n")
    ap.add_argument("--max", type=int, default=tools.MAX_PREVIEW, help="max width and height in pixels")
    args = ap.parse_args()

    tools.require("ffmpeg", "a contact sheet")
    info = tools.media_info(args.video)
    v = info["video"]
    if not v:
        tools.fail("%s has no video stream" % args.video)
    duration = v["duration"] or info["duration"]
    if duration <= 0:
        tools.fail("cannot read the duration of %s" % args.video)

    if args.at:
        times = sorted(min(tools.parse_time(a), max(0.0, duration - 0.05)) for a in args.at)
    else:
        n = max(1, min(args.frames, 36))
        start = tools.parse_time(args.start) if args.start else 0.0
        end = min(tools.parse_time(args.end), duration) if args.end else duration
        if end <= start:
            tools.fail("--end must be after --start (and within %s)" % tools.human_time(duration))
        span = end - start
        times = [start + (i + 0.5) * span / n for i in range(n)]

    aspect = v["display_width"] / float(v["display_height"] or 1)
    cols, tile_w = layout(len(times), aspect, args.max, args.cols)

    out = args.out or os.path.splitext(os.path.basename(args.video))[0] + "-sheet.jpg"
    tools.check_output_path([args.video], out)
    with tools.WorkDir("sheet-") as work:
        sdr, note = tools.sdr_filter(v)
        frames = grab_frames(args.video, times, tile_w, work, sdr + "," if sdr else "")
        if not frames:
            tools.fail("could not extract any frames from " + args.video)
        labeled = build_sheet(frames, cols, out, duration, tile_w)
    print("%s: %d frames of %s (%s), %d columns" % (out, len(frames), args.video, tools.human_time(duration), cols))
    if note:
        print(note)
    if not labeled:
        print("frames, left to right, top to bottom: " + ", ".join(label(t, duration) for t, _ in frames))
        print("(install ImageMagick 7 for timestamp labels: %s)" % tools.install_hint("magick", short=True))
    return 0


if __name__ == "__main__":
    tools.main_wrapper(main)
