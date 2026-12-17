#!/usr/bin/env python3
"""Remove private metadata (GPS, device, serial numbers, names, dates) before sharing, then verify.

    python3 scripts/scrub.py photo.jpg -o shared/
    python3 scripts/scrub.py ~/Pictures/trip -o ~/Desktop/trip-clean      # folders are mirrored
    python3 scripts/scrub.py clip.mov -o clean.mov --keep date

Writes cleaned copies; the originals are never changed. Photos stored
rotated (EXIF orientation) are turned upright first, so they do not display
sideways once the orientation tag is gone. Color profiles are kept. Video and
audio are copied without re-encoding, keeping only the picture and sound
tracks. Each output is read back and the run fails if identifying tags remain.

Best with exiftool and ImageMagick 7; works less thoroughly with either one,
and for video with ffmpeg alone.
"""

import argparse
import json
import os
import re
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tools  # noqa: E402

VIDEO_EXT = {".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi", ".3gp", ".mts", ".m2ts"}
AUDIO_EXT = {".m4a", ".mp3", ".wav", ".flac", ".ogg", ".opus", ".aac", ".aif", ".aiff"}
IMAGE_OK = {".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp", ".tif", ".tiff", ".gif", ".avif"}

# Tag-name patterns that identify a person, place, or device.
IDENTIFYING = [r"GPS", r"Location", r"ISO6709", r"Serial", r"Owner", r"Artist", r"Author", r"Creator$",
               r"^Make$", r"^Model$", r"LensModel", r"LensMake", r"HostComputer", r"CameraID", r"UniqueID",
               r"UserComment", r"Copyright", r"Rights", r"ContentIdentifier", r"Software", r"Keywords",
               r"Subject", r"^Title$", r"Description", r"Comment", r"PersonInImage", r"RegionName"]
DATE_TAGS = [r"DateTimeOriginal", r"^CreateDate$", r"^ModifyDate$", r"CreationDate", r"DateCreated",
             r"OffsetTime", r"SubSecTime", r"DateTimeDigitized", r"creation_time"]
# Structural or harmless tags whose names match the patterns above.
HARMLESS = [r"^GPSVersionID$", r"HandlerDescription", r"CompressorName", r"^Encoder$", r"ProfileDescription",
            r"ProfileCopyright", r"ICC", r"ColorSpace", r"MajorBrand", r"CompatibleBrands"]


def classify(tags, keep):
    """Return the identifying tag names in tags ({name: value}) that should have been removed."""
    left = []
    for name, value in tags.items():
        base = name.split(":")[-1]
        if any(re.search(p, base, re.I) for p in HARMLESS):
            continue
        if value in (None, "", "0000:00:00 00:00:00", "0000:00:00 00:00:00Z"):
            continue
        is_date = any(re.search(p, base, re.I) for p in DATE_TAGS)
        is_ident = any(re.search(p, base, re.I) for p in IDENTIFYING)
        if is_date and "date" in keep:
            continue
        if re.search(r"Copyright|Rights", base, re.I) and "copyright" in keep:
            continue
        if is_date or is_ident:
            left.append(base)
    return sorted(set(left))


def read_tags(path):
    """All tags of a file as {group:name: value}, from the best available reader."""
    if tools.have("exiftool"):
        p = tools.run([tools.exiftool_info()["path"], "-j", "-a", "-G1", "-q", "-n", "--", path], check=False)
        try:
            row = json.loads(p.stdout or "[]")[0]
        except (ValueError, IndexError):
            return {}
        return {k: v for k, v in row.items()
                if not k.startswith(("SourceFile", "ExifTool:", "System:", "File:", "Composite:"))}
    ext = os.path.splitext(path)[1].lower()
    if ext in IMAGE_OK and tools.have("magick"):
        p = tools.run(tools.magick_cmd() + ["identify", "-format", "%[EXIF:*]%[IPTC:*]%[XMP:*]", path + "[0]"], check=False)
        tags = {}
        for line in (p.stdout or "").splitlines():
            k, _, v = line.partition("=")
            if k:
                tags[k.strip()] = v.strip()
        return tags
    if tools.have("ffmpeg"):
        data = tools.ffprobe(path)
        tags = dict(data.get("format", {}).get("tags", {}))
        for s in data.get("streams", []):
            for k, v in (s.get("tags") or {}).items():
                tags["stream:" + k] = v
        return tags
    return {}


def orientation(path):
    if tools.have("exiftool"):
        p = tools.run([tools.exiftool_info()["path"], "-s3", "-n", "-Orientation", "--", path], check=False)
        try:
            return int((p.stdout or "1").strip() or 1)
        except ValueError:
            return 1
    if tools.have("magick"):
        p = tools.run(tools.magick_cmd() + ["identify", "-format", "%[orientation]", path + "[0]"], check=False)
        return {"TopLeft": 1, "Undefined": 1}.get((p.stdout or "").strip(), 6 if (p.stdout or "").strip() else 1)
    return 1


def keep_args(keep, upright_done):
    """exiftool -tagsfromfile arguments to restore what the user keeps."""
    tags = ["-ICC_Profile", "-ColorSpaceTags"]
    if "date" in keep:
        tags += ["-DateTimeOriginal", "-CreateDate", "-OffsetTime*", "-SubSecTime*"]
    if "copyright" in keep:
        tags += ["-Copyright", "-XMP-dc:Rights"]
    if not upright_done:
        tags += ["-Orientation"]
    return ["-tagsfromfile", "@"] + tags


def scrub_image(src, dst, keep):
    notes = []
    orient = orientation(src)
    upright_done = orient == 1
    if orient != 1 and tools.have("magick"):
        tools.run(tools.magick_cmd() + [src + "[0]" if src.lower().endswith((".gif",)) else src,
                                        "-auto-orient", dst])
        upright_done = True
        notes.append("turned upright")
    else:
        shutil.copyfile(src, dst)  # copyfile: no extended attributes (macOS keeps download URLs there)
    if tools.have("exiftool"):
        tools.run([tools.exiftool_info()["path"], "-q", "-q", "-overwrite_original", "-all="] +
                  keep_args(keep, upright_done) + ["--", dst])
        if not upright_done:
            notes.append("kept the orientation tag (install ImageMagick 7 to turn it upright instead)")
    elif tools.have("magick"):
        tmp = dst + ".tmp" + os.path.splitext(dst)[1]
        tools.run(tools.magick_cmd() + [dst, "-auto-orient", "-strip", tmp])
        os.replace(tmp, dst)
        notes.append("stripped with ImageMagick (color profile and kept tags dropped; exiftool is more precise)")
    else:
        os.remove(dst)
        tools.fail("scrubbing images needs exiftool or ImageMagick 7: " + tools.install_hint("exiftool", short=True))
    return notes


def scrub_av(src, dst, keep, is_video):
    tools.require("ffmpeg", "scrubbing video and audio")
    notes = []
    maps = ["-map", "0:v:0", "-map", "0:a?"] if is_video else ["-map", "0:a"]
    meta = ["-map_metadata", "-1", "-map_chapters", "-1", "-fflags", "+bitexact",
            "-flags:v", "+bitexact", "-flags:a", "+bitexact"]
    if "date" in keep:
        created = tools.media_info(src)["tags"].get("creation_time")
        if created:
            meta += ["-metadata", "creation_time=" + created]
    ext = os.path.splitext(dst)[1].lower()
    extra = ["-movflags", "+faststart"] if ext in (".mp4", ".mov", ".m4v", ".m4a") else []
    tools.run(tools.ffmpeg_cmd() + ["-loglevel", "error"] + tools.safe_input(src) + maps + ["-c", "copy"] +
              meta + extra + [dst])
    if tools.have("exiftool"):
        tools.run([tools.exiftool_info()["path"], "-q", "-q", "-overwrite_original", "-all=", "--", dst], check=False)
    info = tools.media_info(src)
    if info["data"]:
        notes.append("dropped %d data track(s): %s" % (len(info["data"]), ", ".join(info["data"])))
    if is_video and len([s for s in info.get("subtitles", [])]):
        notes.append("dropped subtitle tracks")
    return notes


def plan_outputs(inputs, out):
    """[(src, dst)] mirroring folders under out; a single file may go to a file path."""
    pairs = []
    single = len(inputs) == 1 and os.path.isfile(inputs[0])
    if single and os.path.splitext(out)[1] and not os.path.isdir(out):
        return [(inputs[0], out)]
    for item in inputs:
        if os.path.isdir(item):
            base = os.path.abspath(item)
            for root, dirs, files in os.walk(base):
                dirs[:] = sorted(d for d in dirs if not d.startswith("."))
                for f in sorted(files):
                    if f.startswith("."):
                        continue
                    src = os.path.join(root, f)
                    rel = os.path.relpath(src, os.path.dirname(base))
                    pairs.append((src, os.path.join(out, rel)))
        elif os.path.isfile(item):
            pairs.append((item, os.path.join(out, os.path.basename(item))))
        else:
            tools.fail("not found: " + item)
    return pairs


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="+", help="files or folders")
    ap.add_argument("-o", "--out", required=True, help="output folder (or a file name for a single file)")
    ap.add_argument("--keep", action="append", default=[], choices=["date", "copyright"],
                    help="keep capture dates or the copyright notice (repeatable)")
    args = ap.parse_args()
    keep = set(args.keep)

    pairs = plan_outputs(args.paths, args.out)
    if not pairs:
        tools.fail("no files found")
    ok, problems, skipped = 0, [], []
    for src, dst in pairs:
        ext = os.path.splitext(src)[1].lower()
        if os.path.realpath(src) == os.path.realpath(dst) or os.path.exists(dst) and os.path.samefile(src, dst):
            tools.fail("output %s would overwrite its input; choose another --out" % dst)
        if ext not in IMAGE_OK | VIDEO_EXT | AUDIO_EXT:
            skipped.append(src + (" (PDF metadata cannot be removed reliably with these tools)" if ext == ".pdf" else ""))
            continue
        os.makedirs(os.path.dirname(os.path.abspath(dst)), exist_ok=True)
        if ext in IMAGE_OK:
            if not (tools.have("exiftool") or tools.have("magick")):
                skipped.append(src + " (images need exiftool or ImageMagick 7: %s)" % tools.install_hint("exiftool", short=True))
                continue
            notes = scrub_image(src, dst, keep)
        else:
            if not tools.have("ffmpeg"):
                skipped.append(src + " (video and audio need ffmpeg: %s)" % tools.install_hint("ffmpeg", short=True))
                continue
            notes = scrub_av(src, dst, keep, ext in VIDEO_EXT)
        left = classify(read_tags(dst), keep)
        if left:
            problems.append((dst, left))
            print("FAIL  %s: still has %s" % (dst, ", ".join(left)))
        else:
            ok += 1
            print("ok    %s%s" % (dst, " (" + "; ".join(notes) + ")" if notes else ""))
    for s in skipped:
        print("skip  " + s)
    print("%d of %d cleaned%s" % (ok, len(pairs) - len(skipped),
                                  ", verified with exiftool" if tools.have("exiftool") else
                                  ", checked without exiftool (less thorough; install it to verify every tag)"))
    if keep:
        print("kept: " + ", ".join(sorted(keep)))
    return 1 if problems or (skipped and not ok) else 0


if __name__ == "__main__":
    tools.main_wrapper(main)
