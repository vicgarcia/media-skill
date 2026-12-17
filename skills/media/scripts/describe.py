#!/usr/bin/env python3
"""Describe media files: format, streams, duration, size, rotation, HDR, capture date, device, GPS.

    python3 scripts/describe.py FILE [FILE...]     # a few lines per file
    python3 scripts/describe.py DIR --brief        # one line per file
    python3 scripts/describe.py FILE --json

Uses ffprobe, ImageMagick and exiftool, whichever are installed. Read-only.
"""

import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tools  # noqa: E402

MEDIA_EXT = tools.IMAGE_EXT | {
    ".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi", ".mts", ".m2ts", ".3gp", ".wmv", ".flv", ".mpg", ".mpeg",
    ".ts", ".mp3", ".m4a", ".aac", ".wav", ".flac", ".ogg", ".opus", ".aif", ".aiff", ".wma",
}

EXIF_TAGS = ["DateTimeOriginal", "CreateDate", "CreationDate", "OffsetTimeOriginal", "Make", "Model",
             "LensModel", "GPSLatitude", "GPSLongitude", "GPSAltitude", "GPSCoordinates", "Orientation",
             "Software", "Artist", "Copyright", "SerialNumber", "LensSerialNumber", "OwnerName",
             "ImageWidth", "ImageHeight", "Duration"]


def exif_read(paths):
    """{path: {tag: value}} via exiftool, numeric values (-n)."""
    if not tools.have("exiftool") or not paths:
        return {}
    cmd = [tools.exiftool_info()["path"], "-j", "-n", "-q", "-api", "LargeFileSupport=1"] + \
          ["-" + t for t in EXIF_TAGS] + ["--"] + list(paths)
    p = tools.run(cmd, check=False)
    try:
        rows = json.loads(p.stdout or "[]")
    except ValueError:
        return {}
    return {r.get("SourceFile"): r for r in rows}


def magick_image(path):
    """Width, height, format, orientation, colorspace, depth, frames via ImageMagick."""
    if not tools.have("magick"):
        return None
    fmt = "%m|%w|%h|%[orientation]|%[colorspace]|%z|%n|%[EXIF:DateTimeOriginal]|%[EXIF:Make]|%[EXIF:Model]|%[EXIF:GPSLatitude]\\n"
    p = tools.run(tools.magick_cmd() + ["identify", "-ping", "-format", fmt, path + "[0]"], check=False)
    line = (p.stdout or "").strip().splitlines()
    if p.returncode != 0 or not line:
        return None
    parts = line[0].split("|")
    if len(parts) < 11:
        return None
    frames = parts[6]
    if os.path.splitext(path)[1].lower() in (".gif", ".webp", ".tif", ".tiff"):
        q = tools.run(tools.magick_cmd() + ["identify", "-ping", "-format", "%n\\n", path], check=False)
        frames = ((q.stdout or "1").strip().splitlines() or ["1"])[0]
    return {"format": parts[0], "width": int(parts[1] or 0), "height": int(parts[2] or 0),
            "orientation": parts[3], "colorspace": parts[4], "depth": parts[5], "frames": int(frames or 1),
            "exif_date": parts[7], "exif_make": parts[8], "exif_model": parts[9], "exif_gps": bool(parts[10])}


ORIENT_SWAP = {"LeftTop", "RightTop", "RightBottom", "LeftBottom", 5, 6, 7, 8}
ORIENT_NUM = {"TopLeft": 1, "TopRight": 2, "BottomRight": 3, "BottomLeft": 4,
              "LeftTop": 5, "RightTop": 6, "RightBottom": 7, "LeftBottom": 8}


def capture_facts(ex, probe_tags, img):
    """Normalize date, device, GPS and other identifying tags from whatever source exists."""
    out = {}
    ex = ex or {}
    tags = {k.lower(): v for k, v in (probe_tags or {}).items()}
    date = ex.get("DateTimeOriginal") or ex.get("CreationDate") or ex.get("CreateDate") \
        or tags.get("com.apple.quicktime.creationdate") or tags.get("creation_time") \
        or (img or {}).get("exif_date")
    if date and not str(date).startswith("0000"):
        date = str(date)
        m = re.match(r"^(\d{4}):(\d\d):(\d\d)(.*)$", date)
        if m:
            date = "%s-%s-%s%s" % m.groups()
        if ex.get("OffsetTimeOriginal") and not re.search(r"[+-]\d\d:\d\d$|Z$", date):
            date += str(ex["OffsetTimeOriginal"])
        out["date"] = date.replace("T", " ").replace(".000000Z", "Z")
    make = ex.get("Make") or tags.get("com.apple.quicktime.make") or (img or {}).get("exif_make")
    model = ex.get("Model") or tags.get("com.apple.quicktime.model") or (img or {}).get("exif_model")
    if make or model:
        make, model = str(make or "").strip(), str(model or "").strip()
        out["device"] = model if make and model.lower().startswith(make.lower()) else (make + " " + model).strip()
    lat, lon = ex.get("GPSLatitude"), ex.get("GPSLongitude")
    if lat is None and ex.get("GPSCoordinates"):
        parts = str(ex["GPSCoordinates"]).replace(",", " ").split()
        if len(parts) >= 2:
            lat, lon = parts[0], parts[1]
    iso = tags.get("com.apple.quicktime.location.iso6709") or tags.get("location")
    if lat is None and iso:
        m = re.match(r"^([+-]\d+\.?\d*)([+-]\d+\.?\d*)", iso)
        if m:
            lat, lon = m.groups()
    if lat is not None and lon is not None:
        try:
            out["gps"] = [round(float(lat), 6), round(float(lon), 6)]
        except ValueError:
            pass
    elif (img or {}).get("exif_gps"):
        out["gps"] = "present"
    other = [label for tag, label in (("Artist", "artist"), ("OwnerName", "owner"), ("SerialNumber", "serial number"),
                                      ("LensSerialNumber", "lens serial"), ("Copyright", "copyright"),
                                      ("Software", "software")) if ex.get(tag)]
    if other:
        out["other_tags"] = other
    if ex.get("Orientation") not in (None, 1, "1"):
        out["exif_orientation"] = ex.get("Orientation")
    return out


def describe(path):
    """Everything we can learn about one file, as a dict."""
    if not os.path.exists(path):
        tools.fail("file not found: " + path)
    d = {"path": path, "size": os.path.getsize(path)}
    is_img = tools.is_image_path(path)
    img = magick_image(path) if is_img else None
    probe = None
    if tools.have("ffmpeg"):
        try:
            probe = tools.media_info(path)
        except tools.MediaError:
            if not img:
                raise
    if not probe and not img:
        tools.fail("cannot read %s: install ffmpeg (video/audio) or ImageMagick 7 (images)" % path)
    ex = exif_read([path]).get(path)

    if img or (probe and probe["video"] and probe["video"]["image"] and not probe["audio"]):
        d["kind"] = "image"
        if img:
            w, h = img["width"], img["height"]
            orient = ORIENT_NUM.get(img["orientation"], ex.get("Orientation") if ex else None)
            d.update(format=img["format"], width=w, height=h, colorspace=img["colorspace"],
                     bit_depth=img["depth"], frames=img["frames"])
        else:
            v = probe["video"]
            w, h, orient = v["width"], v["height"], (ex or {}).get("Orientation")
            d.update(format={"mjpeg": "JPEG"}.get(v["codec"], v["codec"].upper()), width=w, height=h)
        if orient in ORIENT_SWAP or (img and img["orientation"] in ORIENT_SWAP):
            d.update(display_width=h, display_height=w)
        else:
            d.update(display_width=w, display_height=h)
        if orient and orient not in (1, "TopLeft", "Undefined"):
            d["orientation"] = orient
    else:
        v = probe["video"]
        d["kind"] = "video" if v and not v["image"] else "audio" if probe["audio"] else "other"
        d.update(container=probe["format"], duration=round(probe["duration"], 3), bit_rate=probe["bit_rate"])
        if v:
            d["video"] = {k: v[k] for k in ("codec", "profile", "width", "height", "display_width",
                                            "display_height", "rotation", "fps", "vfr", "bit_depth", "hdr", "pix_fmt")}
            d["video"]["fps"] = round(v["fps"], 3)
        d["audio"] = probe["audio"]
        if probe["subtitles"]:
            d["subtitles"] = probe["subtitles"]
        if probe["data"]:
            d["data_streams"] = probe["data"]
    d.update(capture_facts(ex, probe["tags"] if probe else None, img))
    return d


def warnings_for(d):
    w = []
    v = d.get("video") or {}
    if v.get("rotation"):
        w.append("rotation metadata %d° (displays %dx%d); ffmpeg applies it automatically" %
                 (v["rotation"], v["display_width"], v["display_height"]))
    if v.get("vfr"):
        w.append("variable frame rate; edits normalize it (video_edit.py)")
    if v.get("hdr"):
        w.append("HDR %s %d-bit: convert to SDR for sharing (video_edit.py and fit_size.py do this)" %
                 (v["hdr"], v["bit_depth"]))
    if d.get("kind") == "video" and not d.get("audio"):
        w.append("no audio track")
    if d.get("data_streams"):
        w.append("extra data tracks (%s) may hold location or device data" % ", ".join(d["data_streams"]))
    if d.get("orientation"):
        w.append("EXIF orientation %s: pixels are stored rotated; use magick -auto-orient before stripping metadata"
                 % d["orientation"])
    if d.get("gps"):
        w.append("contains GPS location")
    return w


def fmt_audio(a):
    rate = "%g kHz" % (a["sample_rate"] / 1000.0) if a["sample_rate"] else ""
    ch = a["layout"] or {1: "mono", 2: "stereo"}.get(a["channels"], "%d ch" % a["channels"])
    return " ".join(x for x in (a["codec"], rate, ch, a["language"] if a["language"] not in ("", "und") else "") if x)


def fmt_capture(d):
    parts = []
    if d.get("date"):
        parts.append(d["date"])
    if d.get("device"):
        parts.append(d["device"])
    if d.get("gps"):
        parts.append("GPS " + (", ".join("%.6g" % x for x in d["gps"]) if isinstance(d["gps"], list) else "present"))
    return " · ".join(parts)


def text_report(d):
    name = d["path"]
    size = tools.human_bytes(d["size"])
    lines = []
    if d["kind"] == "image":
        dims = "%dx%d" % (d["width"], d["height"])
        if (d["display_width"], d["display_height"]) != (d["width"], d["height"]):
            dims += " (displays %dx%d)" % (d["display_width"], d["display_height"])
        extra = ", %d frames" % d["frames"] if d.get("frames", 1) > 1 else ""
        cs = ", %s %s-bit" % (d["colorspace"], d["bit_depth"]) if d.get("colorspace") else ""
        lines.append("%s — image, %s %s%s%s, %s" % (name, d["format"], dims, cs, extra, size))
    else:
        br = d.get("bit_rate") or 0
        rate = (", %.1f Mb/s" % (br / 1e6)) if br >= 1e6 else (", %d kb/s" % (br / 1e3)) if br else ""
        names = d["container"].split(",")
        ext = os.path.splitext(name)[1].lower().lstrip(".")
        cont = ext if ext in names else names[0]
        lines.append("%s — %s, %s, %s%s, %s" % (name, d["kind"], tools.human_time(d["duration"]), size, rate, cont))
        v = d.get("video")
        if v:
            dims = "%dx%d" % (v["width"], v["height"])
            if (v["display_width"], v["display_height"]) != (v["width"], v["height"]):
                dims += " → %dx%d" % (v["display_width"], v["display_height"])
            fps = ("%.3g fps" % v["fps"]) + (" (variable)" if v["vfr"] else "")
            dyn = ("HDR " + v["hdr"]) if v["hdr"] else "SDR"
            lines.append("  video  %s%s %s %s, %d-bit %s" % (v["codec"], " " + v["profile"].lower() if v["profile"] else "",
                                                           dims, fps, v["bit_depth"], dyn))
        for a in d.get("audio", []):
            lines.append("  audio  " + fmt_audio(a))
        for s in d.get("subtitles", []):
            lines.append("  subs   %s %s" % (s["codec"], s["language"]))
    cap = fmt_capture(d)
    if cap:
        lines.append("  taken  " + cap)
    if d.get("other_tags"):
        lines.append("  tags   " + ", ".join(d["other_tags"]))
    for w in warnings_for(d):
        lines.append("  note   " + w)
    return "\n".join(lines)


def brief(d):
    if d["kind"] == "image":
        core = "image %s %dx%d" % (d["format"], d["display_width"], d["display_height"])
    else:
        v = d.get("video")
        core = "%s %s" % (d["kind"], tools.human_time(d["duration"]))
        if v:
            core += " %dx%d %s%s" % (v["display_width"], v["display_height"], v["codec"], " HDR" if v["hdr"] else "")
    cap = fmt_capture(d)
    return "%-40s %-40s %9s  %s" % (d["path"], core, tools.human_bytes(d["size"]), cap)


def expand(paths):
    files = []
    for p in paths:
        if os.path.isdir(p):
            for root, dirs, names in os.walk(p):
                dirs[:] = sorted(x for x in dirs if not x.startswith("."))
                files += [os.path.join(root, n) for n in sorted(names)
                          if os.path.splitext(n)[1].lower() in MEDIA_EXT and not n.startswith(".")]
        else:
            files.append(p)
    return files


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="+", help="files or directories")
    ap.add_argument("--json", action="store_true", help="print JSON")
    ap.add_argument("--brief", action="store_true", help="one line per file (default for directories)")
    args = ap.parse_args()
    files = expand(args.paths)
    if not files:
        tools.fail("no media files found")
    brief_mode = args.brief or any(os.path.isdir(p) for p in args.paths)
    results, failed = [], 0
    for f in files:
        try:
            results.append(describe(f))
        except tools.MediaError as e:
            failed += 1
            if args.json:
                results.append({"path": f, "error": str(e)})
            else:
                print("%s — error: %s" % (f, e))
    if args.json:
        print(json.dumps(results[0] if len(results) == 1 and len(files) == 1 else results, indent=2, default=str))
    else:
        for i, d in enumerate(results):
            if brief_mode:
                print(brief(d))
            else:
                if i:
                    print()
                print(text_report(d))
    return 1 if failed and failed == len(files) else 0


if __name__ == "__main__":
    tools.main_wrapper(main)
