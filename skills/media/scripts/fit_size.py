#!/usr/bin/env python3
"""Re-encode a video to fit under a file-size limit (two-pass H.264 + AAC, plays everywhere).

    python3 scripts/fit_size.py VIDEO --size 25MB             # VIDEO-25MB.mp4 in the current directory
    python3 scripts/fit_size.py VIDEO --size 100MB -o out.mp4 --max-height 1080
    python3 scripts/fit_size.py VIDEO --size 8MB --progress /tmp/p.txt   # long job: watch the file

Picks the audio bitrate, resolution and frame rate that the size allows,
converts HDR to SDR, and checks the result; if it comes out too big it
re-encodes at a lower bitrate. Sizes are decimal (25MB = 25,000,000 bytes),
as upload limits usually are.
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tools  # noqa: E402

HEIGHTS = [2160, 1440, 1080, 720, 540, 480, 360, 240]
MIN_BPP = 0.05  # H.264 bits per pixel per frame below which quality falls apart


def plan(duration, target_bytes, short_side, aspect, fps, has_audio, audio_kbps=None, max_short=None):
    """Choose bitrates, resolution (short side) and frame rate for a target size.

    aspect is long side / short side. Returns a dict; raises MediaError when impossible.
    """
    if duration <= 0:
        tools.fail("cannot read the duration")
    total_kbps = target_bytes * 8 * 0.96 / duration / 1000.0  # ~4% container overhead
    if not has_audio:
        audio = 0
    elif audio_kbps:
        audio = audio_kbps
    else:
        audio = 128 if total_kbps > 1500 else 96 if total_kbps > 600 else 64 if total_kbps > 250 else 32
    video = total_kbps - audio
    if video < 40:
        need = (40 + audio) * 1000 * duration / 8 / 0.96
        tools.fail("%s is too small for %s of video; it needs at least about %s" % (
            tools.human_bytes(target_bytes), tools.human_time(duration), tools.human_bytes(need)))
    out_fps = fps
    if fps > 30.5 and video < 3000:
        out_fps = 30.0
    cap = min(short_side, max_short or short_side)
    chosen = None
    for h in HEIGHTS:
        if h > cap:
            continue
        bpp = video * 1000.0 / (h * h * aspect * out_fps)
        chosen = h
        if bpp >= MIN_BPP:
            break
    if chosen is None:
        chosen = tools.even(cap)
    if cap < HEIGHTS[-1]:
        chosen = tools.even(cap)
    return {"video_kbps": int(video), "audio_kbps": int(audio), "short_side": int(chosen),
            "fps": out_fps, "scaled": chosen < short_side, "fps_reduced": out_fps < fps}


def encode(src, out, p, info, work, progress, preset, sdr):
    v = info["video"]
    landscape = v["display_width"] >= v["display_height"]
    chain = []
    if sdr:
        chain.append(sdr)
    if p["scaled"]:
        chain.append("scale=-2:%d" % p["short_side"] if landscape else "scale=%d:-2" % p["short_side"])
    else:
        chain.append("scale=trunc(iw/2)*2:trunc(ih/2)*2")
    if p["fps_reduced"]:
        chain.append("fps=%g" % p["fps"])
    chain.append("setsar=1,format=yuv420p")
    vf = ",".join(chain)
    passlog = os.path.join(work, "pass")
    common = tools.safe_input(src) + ["-map", "0:v:0", "-vf", vf, "-c:v", "libx264", "-preset", preset,
                                      "-b:v", "%dk" % p["video_kbps"], "-passlogfile", passlog]
    prog = ["-progress", progress, "-nostats"] if progress else []
    tools.run(tools.ffmpeg_cmd() + ["-loglevel", "error"] + prog + common + ["-pass", "1", "-an", "-f", "null", os.devnull])
    audio = ["-map", "0:a:0?", "-c:a", "aac", "-b:a", "%dk" % p["audio_kbps"], "-ac", "2"] if p["audio_kbps"] else ["-an"]
    tags = ["-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709"] if sdr else []
    tools.run(tools.ffmpeg_cmd() + ["-loglevel", "error"] + prog + common + ["-pass", "2"] + audio + tags +
              ["-movflags", "+faststart", "-map_metadata", "0", out])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("video")
    ap.add_argument("--size", required=True, help="target size, e.g. 25MB, 8MB, 500KB, 2GB")
    ap.add_argument("-o", "--out", help="output .mp4 (default: VIDEO-SIZE.mp4 in the current directory)")
    ap.add_argument("--audio-kbps", type=int, help="audio bitrate (default: chosen for the size)")
    ap.add_argument("--max-height", type=int, help="cap the short side, e.g. 720")
    ap.add_argument("--preset", default="medium", help="x264 preset: faster encodes are a little larger (default medium)")
    ap.add_argument("--progress", help="write ffmpeg progress to this file (for long jobs)")
    ap.add_argument("--force", action="store_true", help="re-encode even when the input already fits")
    args = ap.parse_args()

    tools.require("ffmpeg", "fitting a video to a size")
    if "libx264" not in tools.ffmpeg_info().get("encoders", set()):
        tools.fail("this ffmpeg has no libx264 encoder; install a full build (%s)" % tools.install_hint("ffmpeg", short=True))
    target = tools.parse_size(args.size)
    info = tools.media_info(args.video)
    v = info["video"]
    if not v or v["image"]:
        tools.fail("%s has no video stream" % args.video)
    tools.warn_slow_path(args.video)
    if info["size"] <= target and not args.force:
        print("%s is already %s, under %s; nothing to do (use --force to re-encode anyway)" % (
            args.video, tools.human_bytes(info["size"]), tools.human_bytes(target)))
        return 0

    short = min(v["display_width"], v["display_height"])
    aspect = max(v["display_width"], v["display_height"]) / float(short or 1)
    p = plan(info["duration"], target, short, aspect, v["fps"] or 30, bool(info["audio"]),
             args.audio_kbps, args.max_height)

    label = args.size.strip().replace(" ", "")
    out = args.out or "%s-%s.mp4" % (os.path.splitext(os.path.basename(args.video))[0], label)
    tools.check_output_path([args.video], out)
    tools.check_space(os.path.dirname(os.path.abspath(out)), target * 3)
    sdr, note = tools.sdr_filter(v)

    print("encoding: video %d kb/s, audio %d kb/s, %dp%s, two passes" % (
        p["video_kbps"], p["audio_kbps"], p["short_side"], ", %g fps" % p["fps"] if p["fps_reduced"] else ""))
    with tools.WorkDir("fit-") as work:
        for attempt in range(3):
            encode(args.video, out, p, info, work, args.progress, args.preset, sdr)
            size = os.path.getsize(out)
            if size <= target:
                break
            p["video_kbps"] = int(p["video_kbps"] * target / float(size) * 0.97)
            print("came out at %s, over the limit; retrying at %d kb/s" % (tools.human_bytes(size), p["video_kbps"]))
        else:
            tools.fail("could not get under %s (last try %s)" % (tools.human_bytes(target), tools.human_bytes(size)))

    res = tools.media_info(out)
    rv = res["video"]
    print("%s: %s (limit %s), %s, %dx%d, %s" % (
        out, tools.human_bytes(size), tools.human_bytes(target), tools.human_time(res["duration"]),
        rv["display_width"], rv["display_height"], "with audio" if res["audio"] else "no audio"))
    if abs(res["duration"] - info["duration"]) > 0.5:
        tools.warn("duration changed from %s to %s" % (tools.human_time(info["duration"]), tools.human_time(res["duration"])))
    if note:
        print(note)
    if p["video_kbps"] * 1000.0 / (rv["width"] * rv["height"] * (p["fps"] or 30)) < MIN_BPP:
        print("quality will be low at this size; a shorter clip or a bigger limit would look better")
    return 0


if __name__ == "__main__":
    tools.main_wrapper(main)
