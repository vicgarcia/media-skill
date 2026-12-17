#!/usr/bin/env python3
"""Render the README gallery in examples/ from generated fixtures.

    python3 dev/make_examples.py

Needs ffmpeg, ImageMagick 7 and exiftool. Everything is synthetic.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.join(HERE, "..")
SCRIPTS = os.path.join(REPO, "skills", "media", "scripts")
OUT = os.path.join(REPO, "examples")


def run(*args):
    subprocess.run([str(a) for a in args], check=True, stdout=subprocess.DEVNULL)


def script(name, *args):
    run(sys.executable, os.path.join(SCRIPTS, name), *args)


def main():
    work = tempfile.mkdtemp(prefix="media-examples-")
    os.chdir(work)
    run(sys.executable, os.path.join(HERE, "make_fixtures.py"), work)
    os.makedirs(OUT, exist_ok=True)

    slideshow = {
        "size": "720p", "fps": 30, "fit": "blur", "transition": {"type": "fade", "duration": 0.6},
        "clips": [
            {"title": "Summer 2026", "subtitle": "A weekend at the lake", "duration": 2.5, "background": "#16324f"},
            {"image": "photo-1.jpg", "duration": 3, "kenburns": "in"},
            {"image": "photo-2.jpg", "duration": 3, "kenburns": "up"},
            {"video": "portrait.mp4", "transition": "slideleft"},
            {"image": "photo-3.png", "duration": 3, "kenburns": "right"},
            {"color": "#000000", "duration": 1},
        ],
        "audio": {"music": "song.m4a"},
        "out": "slideshow.mp4",
    }
    with open("slideshow.json", "w") as f:
        json.dump(slideshow, f)
    script("video_edit.py", "slideshow.json")
    script("contact_sheet.py", "slideshow.mp4", "-n", "12", "--max", "1200", "-o", os.path.join(OUT, "edit-sheet.jpg"))

    talk = json.load(open(os.path.join(HERE, "specs", "edit-talk.json")))
    talk["out"] = "talk-edit.mp4"
    with open("talk-edit.json", "w") as f:
        json.dump(talk, f)
    script("video_edit.py", "talk-edit.json")
    script("contact_sheet.py", "talk-edit.mp4", "--at", "6.2", "--max", "1200", "-o", os.path.join(OUT, "overlays.jpg"))

    vertical = {"size": "vertical", "fit": "blur", "clips": [{"video": "landscape.mp4", "in": 1, "out": 4}],
                "out": "vertical.mp4"}
    with open("vertical.json", "w") as f:
        json.dump(vertical, f)
    script("video_edit.py", "vertical.json")
    script("contact_sheet.py", "vertical.mp4", "--at", "1.5", "--max", "700", "-o", os.path.join(OUT, "vertical.jpg"))

    script("keyframes.py", "slides.mp4", "-o", "kf")
    frames = sorted(os.path.join("kf", f) for f in os.listdir("kf"))
    sys.path.insert(0, SCRIPTS)
    import tools
    run("magick", "montage", "-font", tools.find_font(), *frames, "-tile", "4x", "-geometry", "320x180+4+4", "-background", "#1a1a1a",
        os.path.join(OUT, "keyframes.jpg"))
    os.chdir(REPO)
    shutil.rmtree(work, ignore_errors=True)
    for f in sorted(os.listdir(OUT)):
        print("examples/%s  %d KB" % (f, os.path.getsize(os.path.join(OUT, f)) // 1000))


if __name__ == "__main__":
    main()
