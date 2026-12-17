#!/usr/bin/env python3
"""Report which media tools are installed, what they enable, and how to install the rest.

    python3 scripts/check.py          # table for the agent and the user
    python3 scripts/check.py --json   # machine-readable
"""

import argparse
import json
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tools  # noqa: E402

ORDER = ["ffmpeg", "magick", "exiftool", "tesseract", "whisper", "pdftoppm"]


def notes_for(name, info):
    notes = []
    if not info["ok"]:
        return notes
    if name == "ffmpeg":
        f = info.get("filters", set())
        notes.append("drawtext " + ("yes" if "drawtext" in f else "no"))
        notes.append("HDR tone-map " + ("full" if "zscale" in f else "approximate" if "colorspace" in f else "no"))
        hw = sorted(e for e in info.get("encoders", set()) if e.endswith(("_videotoolbox", "_nvenc", "_vaapi", "_qsv")))
        if hw:
            notes.append("hw encode " + ", ".join(e for e in hw if e.startswith(("h264", "hevc"))))
    elif name == "magick":
        d = info.get("delegates", set())
        fmts = [("heic", "HEIC"), ("webp", "WebP"), ("jxl", "JXL")]
        have = [label for key, label in fmts if key in d]
        lack = [label for key, label in fmts if key not in d]
        if have:
            notes.append(", ".join(have))
        if lack:
            notes.append("no " + ", ".join(lack))
        if "freetype" not in d:
            notes.append("no text rendering (freetype missing)")
    elif name == "tesseract":
        langs = info.get("langs", [])
        notes.append("languages: " + (", ".join(langs[:8]) + (" …" if len(langs) > 8 else "") if langs else "none"))
    elif name == "whisper":
        models = sorted(info.get("models", {}))
        notes.append("models: " + (", ".join(models) if models else "none downloaded (transcribe.py --download small)"))
    return notes


def collect():
    p = tools.platform_info()
    result = {"platform": p, "python": "%d.%d.%d" % sys.version_info[:3], "tools": {}, "font": tools.find_font()}
    for name in ORDER:
        info = tools.tool(name)
        entry = {
            "ok": info["ok"],
            "label": tools.TOOLS[name]["label"],
            "path": info.get("path"),
            "version": tools.vstr(info.get("version")) if info.get("version") else None,
            "enables": tools.TOOLS[name]["role"],
            "notes": notes_for(name, info),
        }
        if info.get("why"):
            entry["problem"] = info["why"]
        if info.get("note"):
            entry["notes"].append(info["note"])
        if not info["ok"]:
            entry["install"] = tools.install_hint(name)
        result["tools"][name] = entry
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--json", action="store_true", help="print JSON")
    args = ap.parse_args()
    r = collect()
    if args.json:
        print(json.dumps(r, indent=2))
        return 0

    p = r["platform"]
    print("platform: %s (%s), python %s" % (p["name"], p["arch"], r["python"]))
    print()
    for name in ORDER:
        t = r["tools"][name]
        mark = "ok     " if t["ok"] else "MISSING" if not t.get("problem") else "UNUSABLE"
        line = "%-8s %-20s" % (mark, t["label"])
        if t["ok"]:
            line += " %-10s" % t["version"] if t["version"] else " %-10s" % ""
            line += "  " + "; ".join(t["notes"]) if t["notes"] else ""
        else:
            line += "  " + (t.get("problem") or "not installed") + " — enables " + t["enables"]
        print(line.rstrip())

    if not r["font"] and r["tools"]["magick"]["ok"]:
        print()
        print("no font file found for titles and captions: "
              + ("sudo apt install fonts-dejavu-core" if p["os"] == "debian" else "set MEDIA_FONT=/path/to/font.ttf"))

    missing = [n for n in ORDER if not r["tools"][n]["ok"]]
    if missing:
        print()
        print("To install what is missing:")
        key = "brew" if p["os"] == "macos" else "apt" if p["os"] == "debian" else None
        simple = [tools.TOOLS[n][key] for n in missing if key and tools.TOOLS[n].get(key)]
        if simple and p["os"] == "macos":
            if not shutil.which("brew"):
                print("  # Homebrew first: https://brew.sh")
            print("  brew install " + " ".join(simple))
        elif simple:
            print("  sudo apt install " + " ".join(simple))
        for n in missing:
            if key and tools.TOOLS[n].get(key):
                continue
            print()
            print("  # %s:" % tools.TOOLS[n]["label"])
            for line in tools.install_hint(n).splitlines():
                print("  " + line)
    if p["wsl"]:
        print()
        print("WSL: work on files in the Linux filesystem (~/...), not /mnt/c; it is much faster.")
    return 0


if __name__ == "__main__":
    tools.main_wrapper(main)
