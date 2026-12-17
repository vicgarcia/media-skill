#!/usr/bin/env python3
"""Generate synthetic test media for the smoke tests and examples.

    python3 dev/make_fixtures.py OUTDIR

Everything is made from ffmpeg test sources, ImageMagick drawings, and the
system's text-to-speech (`say` on macOS, `espeak-ng` on Linux). No real media
is ever committed. Fixtures that need a missing tool are skipped with a note.
"""

import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "skills", "media", "scripts"))
import tools  # noqa: E402

FF = None
MG = None
made, skipped = [], []


def ff(*args):
    subprocess.run([FF, "-hide_banner", "-loglevel", "error", "-nostdin", "-y"] + list(args), check=True)


def mg(*args):
    subprocess.run([MG] + list(args), check=True)


def exif(*args):
    subprocess.run(["exiftool", "-q", "-overwrite_original"] + list(args), check=True)


def step(name, needs, fn):
    missing = [n for n in needs if not tools.have(n)]
    if missing:
        skipped.append("%s (needs %s)" % (name, ", ".join(missing)))
        return
    try:
        fn()
        made.append(name)
    except subprocess.CalledProcessError as e:
        skipped.append("%s (failed: %s)" % (name, e))


def main():
    global FF, MG
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    out = os.path.abspath(sys.argv[1])
    os.makedirs(out, exist_ok=True)
    os.chdir(out)
    FF = tools.require("ffmpeg", "making fixtures")["path"]
    MG = tools.magick_info().get("path") if tools.have("magick") else None
    font = tools.find_font()

    def x264(extra=None):
        return ["-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p"] + (extra or [])

    # landscape 16:9 with a tone
    step("landscape.mp4", ["ffmpeg"], lambda: ff(
        "-f", "lavfi", "-i", "testsrc2=s=1920x1080:r=30:d=6",
        "-f", "lavfi", "-i", "sine=f=440:d=6:sample_rate=44100",
        *x264(), "-c:a", "aac", "-b:a", "128k", "-shortest", "landscape.mp4"))

    # phone-style portrait: stored 1280x720, rotation metadata says display 720x1280
    def portrait():
        ff("-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=4",
           "-f", "lavfi", "-i", "sine=f=660:d=4", *x264(), "-c:a", "aac", "-shortest", "portrait-raw.mp4")
        try:
            ff("-display_rotation", "90", "-i", "portrait-raw.mp4", "-c", "copy", "portrait.mp4")
        except subprocess.CalledProcessError:
            shutil.copy("portrait-raw.mp4", "portrait.mp4")
            exif("-Rotation=90", "portrait.mp4")
        os.remove("portrait-raw.mp4")
    step("portrait.mp4", ["ffmpeg"], portrait)

    # variable frame rate: 24 fps then 60 fps in one stream
    def vfr():
        ff("-f", "lavfi", "-i", "testsrc2=s=1280x720:r=24:d=2", *x264(), "-video_track_timescale", "90000", "vfr-a.mp4")
        ff("-f", "lavfi", "-i", "testsrc2=s=1280x720:r=60:d=2", *x264(), "-video_track_timescale", "90000", "vfr-b.mp4")
        with open("vfr.txt", "w") as f:
            f.write("file 'vfr-a.mp4'\nfile 'vfr-b.mp4'\n")
        ff("-f", "concat", "-safe", "0", "-i", "vfr.txt", "-c", "copy", "vfr.mp4")
        for n in ("vfr-a.mp4", "vfr-b.mp4", "vfr.txt"):
            os.remove(n)
    step("vfr.mp4", ["ffmpeg"], vfr)

    # 10-bit HLG HDR, tagged like iPhone footage
    def hdr():
        tags = ["-vf", "setparams=color_primaries=bt2020:color_trc=arib-std-b67:colorspace=bt2020nc",
                "-color_primaries", "bt2020", "-color_trc", "arib-std-b67", "-colorspace", "bt2020nc"]
        try:
            ff("-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=3", "-c:v", "libx264", "-profile:v", "high10",
               "-pix_fmt", "yuv420p10le", "-preset", "veryfast", *tags, "hdr-hlg.mp4")
        except subprocess.CalledProcessError:
            ff("-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=3", "-c:v", "libx265", "-pix_fmt", "yuv420p10le",
               "-preset", "fast", "-tag:v", "hvc1", *tags, "hdr-hlg.mp4")
    step("hdr-hlg.mp4", ["ffmpeg"], hdr)

    step("noaudio.mp4", ["ffmpeg"], lambda: ff(
        "-f", "lavfi", "-i", "smptehdbars=s=1280x720:r=25:d=3", *x264(), "noaudio.mp4"))

    # music bed: a soft chord with tremolo
    step("song.m4a", ["ffmpeg"], lambda: ff(
        "-f", "lavfi", "-i", "sine=f=220:d=30", "-f", "lavfi", "-i", "sine=f=277:d=30",
        "-f", "lavfi", "-i", "sine=f=330:d=30",
        "-filter_complex", "amix=inputs=3,tremolo=f=2:d=0.6,volume=0.6,aformat=channel_layouts=stereo",
        "-c:a", "aac", "-b:a", "128k", "song.m4a"))

    # speech with pauses (for transcribe and silence removal)
    lines = ["Welcome to the quarterly demo.",
             "Today we talk about pricing and the new team plans.",
             "Thanks for watching, and see you next time."]

    def speech():
        parts = []
        for i, text in enumerate(lines):
            seg = "seg%d.wav" % i
            if shutil.which("say"):
                subprocess.run(["say", "-o", "seg%d.aiff" % i, text], check=True)
                ff("-i", "seg%d.aiff" % i, "-ar", "48000", "-ac", "1", seg)
                os.remove("seg%d.aiff" % i)
            elif shutil.which("espeak-ng"):
                subprocess.run(["espeak-ng", "-w", "raw.wav", text], check=True)
                ff("-i", "raw.wav", "-ar", "48000", "-ac", "1", seg)
                os.remove("raw.wav")
            else:
                ff("-f", "lavfi", "-i", "sine=f=300:d=2", "-ar", "48000", "-ac", "1", seg)
            parts.append(seg)
        # 1 s lead-in, 2 s and 1.5 s pauses between sentences, 1 s tail
        gaps = [1.0, 2.0, 1.5]
        lens = [tools.media_info(seg)["duration"] for seg in parts]
        inputs, chain = [], ""
        for i, seg in enumerate(parts):
            inputs += ["-i", seg]
            chain += "[%d]adelay=%d:all=1,apad=pad_dur=%s[s%d];" % (i, int(gaps[i] * 1000) if i == 0 else 0,
                                                                   gaps[i + 1] if i + 1 < len(gaps) else 1.0, i)
        chain += "".join("[s%d]" % i for i in range(len(parts))) + "concat=n=%d:v=0:a=1[a]" % len(parts)
        ff(*inputs, "-filter_complex", chain, "-map", "[a]", "speech.wav")
        # captions that match the sentences
        t, cues = gaps[0], []
        for i, (text, n) in enumerate(zip(lines, lens)):
            cues.append((t, t + n, text))
            t += n + (gaps[i + 1] if i + 1 < len(gaps) else 1.0)

        def ts(x):
            return "%02d:%02d:%02d,%03d" % (x // 3600, x % 3600 // 60, x % 60, round(x * 1000) % 1000)
        with open("talk.srt", "w") as f:
            for i, (a, b, text) in enumerate(cues, 1):
                f.write("%d\n%s --> %s\n%s\n\n" % (i, ts(a), ts(b), text))
        for seg in parts:
            os.remove(seg)
        dur = tools.media_info("speech.wav")["duration"]
        ff("-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=%.2f" % dur, "-i", "speech.wav",
           *x264(), "-c:a", "aac", "-shortest", "talk.mp4")
    step("speech.wav, talk.mp4, talk.srt", ["ffmpeg"], speech)

    with open("captions.srt", "w") as f:
        f.write("1\n00:00:00,500 --> 00:00:02,500\nA first caption line\n\n"
                "2\n00:00:03,000 --> 00:00:05,500\nA longer second caption that should wrap onto two lines when the frame is narrow\n\n")
    made.append("captions.srt")

    def tag_photos_fn():
        exif("-Orientation#=6", "photo-2.jpg")
        for p in ("photo-1.jpg", "photo-2.jpg"):
            exif("-Make=Acme", "-Model=Acme Cam 1", "-SerialNumber=SN-12345", "-LensSerialNumber=LS-999",
                 "-Artist=Jane Example", "-OwnerName=Jane Example", "-Copyright=(c) 2026 Example",
                 "-DateTimeOriginal=2026:07:04 14:03:22", "-CreateDate=2026:07:04 14:03:22",
                 "-OffsetTimeOriginal=-07:00",
                 "-GPSLatitude=39.0968", "-GPSLatitudeRef=N", "-GPSLongitude=120.0324",
                 "-GPSLongitudeRef=W", "-GPSAltitude=1897", p)

    if os.path.exists("landscape.mp4"):
        step("EXIF/GPS tags on landscape.mp4", ["exiftool"], lambda: exif(
            "-Make=Acme", "-Model=Acme Phone", "-GPSCoordinates=39.0968, -120.0324, 1897",
            "-CreationDate=2026:07:04 14:03:22-07:00", "landscape.mp4"))

    if MG:
        fargs = ["-font", font] if font else []

        def photos():
            mg("-size", "1500x1000", "-seed", "7", "plasma:steelblue-orange", "-blur", "0x2",
               *fargs, "-fill", "white", "-pointsize", "90", "-gravity", "center", "-annotate", "+0+0", "Photo 1",
               "-resize", "3000x2000", "-quality", "88", "photo-1.jpg")
            # stored landscape, tagged Orientation=6 so it displays portrait with UP at the top
            mg("-size", "1000x1500", "-seed", "11", "plasma:seagreen-khaki", "-blur", "0x2",
               *fargs, "-fill", "white", "-pointsize", "110", "-gravity", "north", "-annotate", "+0+80", "UP",
               "-gravity", "center", "-annotate", "+0+0", "Photo 2", "-resize", "2000x3000",
               "-rotate", "-90", "-quality", "88", "photo-2.jpg")
            mg("-size", "1200x1800", "-seed", "3", "plasma:purple-gold", "-blur", "0x2",
               *fargs, "-fill", "white", "-pointsize", "80", "-gravity", "center", "-annotate", "+0+0", "Photo 3",
               "photo-3.png")
        step("photo-1.jpg, photo-2.jpg, photo-3.png", ["magick"], photos)

        if os.path.exists("photo-1.jpg"):
            step("EXIF/GPS tags on photos", ["exiftool"], tag_photos_fn)

        if "heic" in tools.magick_info().get("delegates", set()):
            step("photo-4.heic", ["magick"], lambda: mg("photo-1.jpg", "-resize", "50%", "photo-4.heic"))

        step("logo.png", ["magick"], lambda: mg(
            "-size", "400x160", "xc:none", "-fill", "#ffffffdd", "-draw", "roundrectangle 0,0 399,159 30,30",
            *fargs, "-fill", "#1f3a93", "-pointsize", "84", "-gravity", "center", "-annotate", "+0+0", "ACME",
            "logo.png"))

        def slides():
            texts = ["Quarterly Review", "Revenue grew 12 percent", "Next steps: hire 3 engineers", "Questions?"]
            for i, t in enumerate(texts):
                mg("-size", "1280x720", "xc:#f4f4f0", *fargs, "-fill", "#222", "-pointsize", "64",
                   "-gravity", "center", "-annotate", "+0+0", t, "slide%d.png" % i)
            inputs, chain = [], ""
            for i in range(len(texts)):
                inputs += ["-loop", "1", "-framerate", "30", "-t", "3", "-i", "slide%d.png" % i]
                chain += "[%d:v]format=yuv420p,setsar=1[v%d];" % (i, i)
            chain += "".join("[v%d]" % i for i in range(len(texts))) + "concat=n=%d:v=1:a=0[v]" % len(texts)
            ff(*inputs, "-filter_complex", chain, "-map", "[v]", *x264(), "slides.mp4")
            for i in range(len(texts)):
                os.remove("slide%d.png" % i)
        step("slides.mp4", ["magick", "ffmpeg"], slides)

        def scan():
            body = ("INVOICE 2047\n\nAcme Supplies\n42 Example Road\n\n"
                    "Widgets x 12      $96.00\nGadgets x 3      $1,138.56\n\nTotal due: $1,234.56")
            mg("-size", "1700x2200", "xc:white", *fargs, "-fill", "#111", "-pointsize", "48",
               "-annotate", "+150+250", body, "-rotate", "0.8", "-background", "white", "-flatten",
               "-attenuate", "0.3", "+noise", "Gaussian", "-colorspace", "Gray", "scan.png")
            mg("scan.png", "-units", "PixelsPerInch", "-density", "200", "scan.pdf")
        step("scan.png, scan.pdf", ["magick"], scan)

        def screenshots():
            base = ["-size", "1280x800", "xc:#fafafa", "-fill", "#e5e7eb", "-draw", "rectangle 0,0 1280,64",
                    *fargs, "-fill", "#111", "-pointsize", "28", "-annotate", "+24+44", "Settings",
                    "-fill", "#d1d5db", "-draw", "rectangle 40,120 1240,180", "-draw", "rectangle 40,220 1240,280"]
            mg(*base, "-fill", "#2563eb", "-draw", "roundrectangle 1040,700 1240,760 8,8",
               "-fill", "white", "-pointsize", "26", "-annotate", "+1095+740", "Save", "shot-a.png")
            mg(*base, "-fill", "#dc2626", "-draw", "roundrectangle 1040,700 1240,760 8,8",
               "-fill", "white", "-pointsize", "26", "-annotate", "+1083+740", "Delete", "shot-b.png")
        step("shot-a.png, shot-b.png", ["magick"], screenshots)
    else:
        # No ImageMagick: draw what we can with ffmpeg, so the fallback paths get tested too
        dt = tools.has_filter("drawtext") and font

        def text(t, size, extra=""):
            return (",drawtext=fontfile='%s':text='%s':fontsize=%d:fontcolor=white:x=(w-text_w)/2:y=(h-text_h)/2%s"
                    % (font, t, size, extra)) if dt else ""

        def ff_photos():
            ff("-f", "lavfi", "-i", "mandelbrot=s=1500x1000", "-frames:v", "1", "-vf", "scale=3000:2000" + text("Photo 1", 180),
               "-q:v", "3", "photo-1.jpg")
            # stored rotated: rotate the portrait picture 90 degrees counter-clockwise, then tag Orientation=6
            ff("-f", "lavfi", "-i", "cellauto=s=1000x1500:rule=110", "-frames:v", "1",
               "-vf", "scale=2000:3000" + text("UP", 200, "-1000") + ",transpose=2", "-q:v", "3", "photo-2.jpg")
            ff("-f", "lavfi", "-i", "mandelbrot=s=1200x1800", "-frames:v", "1", "-vf", "format=rgb24" + text("Photo 3", 140),
               "photo-3.png")
        step("photo-1.jpg, photo-2.jpg, photo-3.png (ffmpeg)", ["ffmpeg"], ff_photos)
        if os.path.exists("photo-1.jpg"):
            step("EXIF/GPS tags on photos", ["exiftool"], tag_photos_fn)
        step("logo.png (ffmpeg)", ["ffmpeg"], lambda: ff(
            "-f", "lavfi", "-i", "color=c=0x1f3a93@0.85:s=400x160,format=rgba", "-frames:v", "1",
            "-vf", "format=rgba" + text("ACME", 84), "logo.png"))
        skipped.append("photo-4.heic, slides.mp4, scan.pdf, screenshots (need ImageMagick 7)")

    print("made in %s:" % out)
    for m in made:
        print("  " + m)
    if skipped:
        print("skipped:")
        for s in skipped:
            print("  " + s)
    return 0


if __name__ == "__main__":
    tools.main_wrapper(main)
