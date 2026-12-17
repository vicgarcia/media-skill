#!/usr/bin/env python3
"""Run every script against generated fixtures and check the outputs.

    python3 dev/smoke.py                  # fixtures and outputs in a temp dir
    python3 dev/smoke.py --work DIR       # keep everything in DIR
    python3 dev/smoke.py --expect-missing magick,exiftool   # fallback runs: these must be reported missing

Tests that need a tool this machine lacks are skipped, and the fallback paths
are exercised instead. Exits 1 if any test fails.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..", "skills", "media", "scripts")
sys.path.insert(0, SCRIPTS)
import tools  # noqa: E402

results = []


def script(name, *args, ok=True):
    p = subprocess.run([sys.executable, os.path.join(SCRIPTS, name)] + [str(a) for a in args],
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
    if ok and p.returncode != 0:
        raise AssertionError("%s exited %d:\n%s%s" % (name, p.returncode, p.stdout[-1500:], p.stderr[-1500:]))
    return p


def describe(path):
    return json.loads(script("describe.py", path, "--json").stdout)


def test(name, needs=()):
    def wrap(fn):
        missing = [n for n in needs if not tools.have(n)]
        if missing:
            results.append(("SKIP", name, "needs " + ", ".join(missing)))
            return fn
        t0 = time.time()
        try:
            note = fn()
            results.append(("PASS", name, "%.1fs%s" % (time.time() - t0, " — " + note if note else "")))
        except Exception as e:  # report every failure, keep going
            results.append(("FAIL", name, str(e).strip()))
        return fn
    return wrap


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--work", help="working directory (default: a temp dir, removed on success)")
    ap.add_argument("--expect-missing", default="", help="comma-separated tools that must be reported missing")
    args = ap.parse_args()
    work = os.path.abspath(args.work or tempfile.mkdtemp(prefix="media-smoke-"))
    os.makedirs(work, exist_ok=True)
    os.chdir(work)
    print("working in " + work)
    subprocess.run([sys.executable, os.path.join(HERE, "make_fixtures.py"), work], check=True)
    for name in os.listdir(os.path.join(HERE, "specs")):
        with open(os.path.join(HERE, "specs", name)) as f:
            spec = json.load(f)
        # fixtures this machine could not make (e.g. HEIC without ImageMagick): use what exists
        for c in spec["clips"]:
            if "image" in c and not os.path.exists(c["image"]):
                c["image"] = "photo-1.jpg"
        spec["overlays"] = [o for o in spec.get("overlays", []) if "image" not in o or os.path.exists(o["image"])]
        with open(name, "w") as f:
            json.dump(spec, f, indent=2)

    @test("check.py reports tools")
    def _():
        r = json.loads(script("check.py", "--json").stdout)
        for name in [n for n in args.expect_missing.split(",") if n]:
            assert not r["tools"][name]["ok"], "%s should be reported missing" % name
            assert r["tools"][name].get("install"), "%s has no install hint" % name
        script("check.py")
        return ", ".join(n for n, t in r["tools"].items() if t["ok"])

    @test("describe.py: video, rotation, VFR, HDR, GPS", needs=["ffmpeg"])
    def _():
        d = describe("portrait.mp4")
        assert (d["video"]["display_width"], d["video"]["display_height"]) == (720, 1280), d["video"]
        assert describe("vfr.mp4")["video"]["vfr"]
        assert describe("hdr-hlg.mp4")["video"]["hdr"] == "HLG"
        if tools.have("exiftool"):
            assert describe("landscape.mp4").get("gps"), "GPS not read from landscape.mp4"
        script("describe.py", ".", "--brief")

    @test("describe.py: images and EXIF orientation", needs=["magick"])
    def _():
        d = describe("photo-2.jpg")
        assert (d["display_width"], d["display_height"]) == (2000, 3000), d
        if tools.have("exiftool"):
            assert d.get("gps") and d.get("device") == "Acme Cam 1", d

    @test("contact_sheet.py fits 1500px", needs=["ffmpeg"])
    def _():
        for src, n in (("landscape.mp4", 16), ("portrait.mp4", 9), ("talk.mp4", 25)):
            out = "sheet-" + src.replace(".mp4", ".jpg")
            script("contact_sheet.py", src, "-n", n, "-o", out)
            d = describe(out)
            assert max(d["width"], d["height"]) <= 1500, (out, d["width"], d["height"])

    @test("keyframes.py finds the 4 slides", needs=["ffmpeg", "magick"])
    def _():
        script("keyframes.py", "slides.mp4", "-o", "kf")
        n = len([f for f in os.listdir("kf") if f.endswith(".png")])
        assert n == 4, "expected 4 keyframes, got %d" % n

    @test("OCR of slide keyframes", needs=["ffmpeg", "magick", "tesseract"])
    def _():
        text = ""
        for f in sorted(os.listdir("kf")):
            text += subprocess.run(["tesseract", os.path.join("kf", f), "-", "--psm", "6"], stdout=subprocess.PIPE,
                                   stderr=subprocess.DEVNULL, universal_newlines=True).stdout
        assert "Revenue" in text and "engineers" in text, text

    @test("OCR of a scanned PDF via pdftoppm", needs=["pdftoppm", "tesseract", "magick"])
    def _():
        subprocess.run(["pdftoppm", "-r", "200", "-gray", "-png", "scan.pdf", "page"], check=True)
        text = subprocess.run(["tesseract", "page-1.png", "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              universal_newlines=True).stdout
        assert "1,234.56" in text or "Total" in text, text

    @test("fit_size.py hits the target, HDR becomes SDR", needs=["ffmpeg"])
    def _():
        script("fit_size.py", "landscape.mp4", "--size", "1MB", "-o", "fit.mp4")
        assert os.path.getsize("fit.mp4") <= 1000000
        script("fit_size.py", "hdr-hlg.mp4", "--size", "300KB", "-o", "fit-hdr.mp4")
        d = describe("fit-hdr.mp4")
        assert os.path.getsize("fit-hdr.mp4") <= 300000 and not d["video"]["hdr"], d["video"]
        p = script("fit_size.py", "talk.mp4", "--size", "20KB", ok=False)
        assert p.returncode == 1 and "too small" in p.stderr, p.stderr

    @test("scrub.py removes GPS and device tags", needs=["ffmpeg"])
    def _():
        files = ["landscape.mp4", "portrait.mp4"]
        if tools.have("exiftool") or tools.have("magick"):
            files += ["photo-1.jpg", "photo-2.jpg"]
        script("scrub.py", *files, "-o", "clean")
        for f in files:
            d = describe(os.path.join("clean", f))
            assert not d.get("gps") and not d.get("device"), (f, d)
        if "photo-2.jpg" in files and tools.have("magick"):
            d = describe("clean/photo-2.jpg")
            assert (d["display_width"], d["display_height"]) == (2000, 3000), "photo-2 not upright"
        d = describe("clean/portrait.mp4")
        assert d["video"]["display_height"] == 1280, "rotation lost"

    @test("silence.py finds the 3 sentences", needs=["ffmpeg"])
    def _():
        script("silence.py", "talk.mp4", "--spec", "tight.json")
        spec = json.load(open("tight.json"))
        assert len(spec["clips"]) == 3, spec["clips"]

    @test("video_edit.py: trims, transitions, rotation, VFR, HDR", needs=["ffmpeg"])
    def _():
        script("video_edit.py", "edit-join.json")
        d = describe("out-join.mp4")
        assert abs(d["duration"] - 12.5) < 0.2 and d["audio"], d
        assert (d["video"]["width"], d["video"]["height"]) == (1920, 1080)

    @test("video_edit.py: photos, Ken Burns, titles, music", needs=["ffmpeg"])
    def _():
        p = script("video_edit.py", "edit-slideshow.json")
        d = describe("out-slideshow.mp4")
        assert abs(d["duration"] - 12.0) < 0.2 and d["audio"], d
        assert (d["video"]["width"], d["video"]["height"]) == (1080, 1920)
        return "text skipped (no ImageMagick or drawtext)" if "text skipped" in p.stdout else ""

    @test("video_edit.py: overlays, picture-in-picture, captions, ducking", needs=["ffmpeg"])
    def _():
        script("video_edit.py", "edit-talk.json")
        d = describe("out-talk.mp4")
        assert abs(d["duration"] - describe("talk.mp4")["duration"]) < 0.2 and d["audio"], d

    @test("video_edit.py: preview, GIF, --print, spec errors", needs=["ffmpeg"])
    def _():
        script("video_edit.py", "edit-slideshow.json", "--preview")
        d = describe("out-slideshow-preview.mp4")
        assert min(d["video"]["width"], d["video"]["height"]) == 480, d["video"]
        script("video_edit.py", "edit-join.json", "-o", "join.gif")
        assert os.path.getsize("join.gif") > 10000
        assert "filter graph" in script("video_edit.py", "edit-join.json", "--print").stdout
        with open("bad.json", "w") as f:
            json.dump({"clips": [{"video": "landscape.mp4", "out": 42}, {"image": "missing.jpg"},
                                 {"title": "x", "transition": "zigzag"}]}, f)
        p = script("video_edit.py", "bad.json", ok=False)
        assert p.returncode == 1 and p.stderr.count("clip ") >= 3, p.stderr

    @test("transcribe.py finds a phrase", needs=["ffmpeg", "whisper"])
    def _():
        if not tools.whisper_models():
            raise AssertionError("whisper.cpp is installed but no model is downloaded")
        script("transcribe.py", "talk.mp4", "-o", "talk-asr")
        text = open("talk-asr.txt").read().lower()
        assert "pricing" in text, text
        p = script("transcribe.py", "talk.mp4", "-o", "talk-asr", "--find", "pricing")
        assert "1 match" in p.stdout, p.stdout
        p = script("transcribe.py", "talk.mp4", ok=False)  # talk.srt (the fixture's captions) must not be replaced
        assert p.returncode == 1 and "already exist" in p.stderr, p.stderr
        srt = open("talk-asr.srt").read()
        assert re.search(r"00:00:0\d,\d{3} --> ", srt), srt[:200]

    width = max(len(r[1]) for r in results)
    for status, name, note in results:
        print("%-4s  %-*s  %s" % (status, width, name, note.replace("\n", "\n" + " " * (width + 8))))
    failed = [r for r in results if r[0] == "FAIL"]
    print("%d passed, %d skipped, %d failed" % (sum(r[0] == "PASS" for r in results),
                                               sum(r[0] == "SKIP" for r in results), len(failed)))
    if not failed and not args.work:
        os.chdir("/")
        shutil.rmtree(work, ignore_errors=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
