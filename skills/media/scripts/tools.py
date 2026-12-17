"""Shared helpers for the media skill scripts.

Finds the command-line tools, reads their versions and features, detects the
platform, gives install commands for what is missing, and runs commands
without a shell. Python 3.8+, standard library only.
"""

import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile

MAX_PREVIEW = 1500  # long edge, in pixels, of any image meant for the agent to look at

IMAGE_EXT = {
    ".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic", ".heif", ".avif", ".tif",
    ".tiff", ".bmp", ".jxl", ".dng", ".cr2", ".cr3", ".nef", ".arw", ".orf", ".rw2", ".raf",
}


def is_image_path(path):
    return os.path.splitext(path)[1].lower() in IMAGE_EXT


class MediaError(Exception):
    """An error with a message meant for the user, printed without a traceback."""


def fail(message):
    raise MediaError(message)


def main_wrapper(main):
    """Run main(), turning MediaError into one line on stderr and exit 1."""
    try:
        sys.exit(main() or 0)
    except MediaError as e:
        print("error: " + str(e), file=sys.stderr)
        sys.exit(1)
    except KeyboardInterrupt:
        print("interrupted", file=sys.stderr)
        sys.exit(130)


def warn(message):
    print("warning: " + message, file=sys.stderr)


# ---------------------------------------------------------------- platform

_platform = None


def platform_info():
    """{'os': 'macos'|'debian'|'linux', 'wsl': bool, 'arch': 'arm64'|'x86_64'|..., 'name': str}"""
    global _platform
    if _platform:
        return _platform
    system = platform.system()
    arch = platform.machine().lower()
    arch = {"aarch64": "arm64", "amd64": "x86_64"}.get(arch, arch)
    info = {"os": "other", "wsl": False, "arch": arch, "name": system}
    if system == "Darwin":
        info.update(os="macos", name="macOS " + platform.mac_ver()[0])
    elif system == "Linux":
        rel = {}
        try:
            with open("/etc/os-release") as f:
                for line in f:
                    k, _, v = line.strip().partition("=")
                    rel[k] = v.strip('"')
        except OSError:
            pass
        like = (rel.get("ID", "") + " " + rel.get("ID_LIKE", "")).split()
        info["os"] = "debian" if ("debian" in like or "ubuntu" in like) else "linux"
        info["name"] = rel.get("PRETTY_NAME", "Linux")
        try:
            with open("/proc/version") as f:
                info["wsl"] = "microsoft" in f.read().lower()
        except OSError:
            pass
        if info["wsl"]:
            info["name"] += " (WSL)"
    _platform = info
    return info


def has_nvidia():
    return shutil.which("nvidia-smi") is not None


# ---------------------------------------------------------------- running commands

def run(cmd, check=True, capture=True, timeout=None, input=None):
    """Run a command (a list, never a shell string). Returns CompletedProcess.

    On failure raises MediaError with the last lines of stderr.
    """
    cmd = [str(c) for c in cmd]
    try:
        p = subprocess.run(
            cmd,
            stdout=subprocess.PIPE if capture else None,
            stderr=subprocess.PIPE if capture else None,
            universal_newlines=True,
            errors="replace",
            timeout=timeout,
            input=input,
        )
    except FileNotFoundError:
        fail("command not found: " + cmd[0])
    except subprocess.TimeoutExpired:
        fail("timed out after %ss: %s" % (timeout, " ".join(cmd[:3])))
    if check and p.returncode != 0:
        err = (p.stderr or "").strip().splitlines()
        tail = "\n  ".join(err[-8:]) if err else "(no output)"
        fail("%s exited with %d:\n  %s" % (os.path.basename(cmd[0]), p.returncode, tail))
    return p


def quote_cmd(cmd):
    import shlex
    return " ".join(shlex.quote(str(c)) for c in cmd)


class WorkDir:
    """A temporary directory, removed on success and kept on failure for debugging."""

    def __init__(self, prefix="media-", keep=False):
        self.path = tempfile.mkdtemp(prefix=prefix)
        self.keep = keep
        self.keep_on_error = True

    def __enter__(self):
        return self.path

    def __exit__(self, exc_type, exc, tb):
        if not self.keep and (exc_type is None or not self.keep_on_error):
            shutil.rmtree(self.path, ignore_errors=True)
        else:
            print("kept work files in " + self.path, file=sys.stderr)
        return False


def check_output_path(inputs, out):
    """Refuse to write over an input file."""
    out_real = os.path.realpath(out)
    for i in inputs:
        if os.path.exists(i) and os.path.realpath(i) == out_real:
            fail("output %s is the same file as an input; choose another name" % out)
    parent = os.path.dirname(out_real)
    if not os.path.isdir(parent):
        fail("output directory does not exist: " + parent)


def check_space(directory, need_bytes):
    """Warn when the filesystem holding directory has less than need_bytes free."""
    try:
        free = shutil.disk_usage(directory).free
    except OSError:
        return
    if free < need_bytes:
        warn("only %s free in %s; this job may need about %s" % (
            human_bytes(free), directory, human_bytes(need_bytes)))


def warn_slow_path(path):
    """On WSL, files under /mnt/<drive> are on the Windows filesystem and slow to process."""
    if platform_info()["wsl"] and re.match(r"^/mnt/[a-z]/", os.path.realpath(path)):
        warn("%s is on the Windows filesystem (/mnt/...), which is slow from WSL; "
             "copy large files into the Linux filesystem (e.g. ~/) first" % path)


def human_bytes(n):
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1000 or unit == "TB":
            return ("%.0f %s" if unit == "B" else "%.1f %s") % (n, unit)
        n /= 1000.0


def human_time(seconds):
    seconds = max(0.0, float(seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    if h:
        return "%d:%02d:%04.1f" % (h, m, s)
    return "%d:%04.1f" % (m, s)


def parse_size(text):
    """'25MB' / '25M' / '8.5mb' / '700KB' / '1.5GB' -> bytes (decimal units)."""
    m = re.match(r"^\s*([\d.]+)\s*([kmg]?)i?b?\s*$", str(text), re.I)
    if not m:
        fail("cannot read size %r; use e.g. 25MB, 700KB, 1.5GB" % text)
    mult = {"": 1, "k": 1e3, "m": 1e6, "g": 1e9}[m.group(2).lower()]
    return int(float(m.group(1)) * mult)


def parse_time(value):
    """Seconds from 12.5, '12.5', '1:02.5', or '1:02:03'."""
    if isinstance(value, (int, float)):
        return float(value)
    parts = str(value).strip().split(":")
    try:
        total = 0.0
        for p in parts:
            total = total * 60 + float(p)
        return total
    except ValueError:
        fail("cannot read time %r; use seconds (12.5) or m:ss (1:02.5)" % value)


# ---------------------------------------------------------------- tool discovery

def _version_ffmpeg(out):
    m = re.search(r"version\s+n?(\d+)\.(\d+)(?:\.(\d+))?", out)
    if m:
        return tuple(int(x or 0) for x in m.groups())
    if re.search(r"version\s+N-|version\s+git", out):  # nightly builds
        return (99, 0, 0)
    return None


def _version_magick(out):
    m = re.search(r"ImageMagick (\d+)\.(\d+)\.(\d+)", out)
    return tuple(int(x) for x in m.groups()) if m else None


def _version_generic(out):
    m = re.search(r"(\d+)\.(\d+)(?:\.(\d+))?", out)
    return tuple(int(x) for x in m.groups() if x is not None) if m else None


def vstr(v):
    return ".".join(str(x) for x in v) if v else "?"


_cache = {}


def _probe_version(path, args):
    try:
        p = subprocess.run([path] + args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           universal_newlines=True, errors="replace", timeout=20)
        return p.returncode, p.stdout
    except (OSError, subprocess.TimeoutExpired) as e:
        return None, str(e)


def ffmpeg_info():
    if "ffmpeg" in _cache:
        return _cache["ffmpeg"]
    info = {"name": "ffmpeg", "ok": False, "path": shutil.which("ffmpeg"),
            "ffprobe": shutil.which("ffprobe")}
    if info["path"]:
        code, out = _probe_version(info["path"], ["-hide_banner", "-version"])
        v = _version_ffmpeg(out or "")
        if code == 0 and v:
            info.update(ok=True, version=v)
            _, filt = _probe_version(info["path"], ["-hide_banner", "-filters"])
            info["filters"] = set(re.findall(r"^\s*[A-Z.|]{2,3}\s+(\w+)\s", filt or "", re.M))
            _, enc = _probe_version(info["path"], ["-hide_banner", "-encoders"])
            info["encoders"] = set(re.findall(r"^\s*[VAS][A-Z.]{5}\s+(\w+)", enc or "", re.M))
            if v < (5, 1):
                info["ok"] = False
                info["why"] = "version %s is too old; 5.1 or newer is needed" % vstr(v)
            elif not info["ffprobe"]:
                info["ok"] = False
                info["why"] = "ffprobe not found next to ffmpeg"
        else:
            info["why"] = "found but would not run"
    _cache["ffmpeg"] = info
    return info


def magick_info():
    if "magick" in _cache:
        return _cache["magick"]
    info = {"name": "magick", "ok": False, "path": shutil.which("magick")}
    if info["path"]:
        code, out = _probe_version(info["path"], ["-version"])
        v = _version_magick(out or "")
        if code != 0 or not v:
            info["why"] = "found but would not run"
            if "fuse" in (out or "").lower() or "appimage" in (out or "").lower():
                info["why"] += " (an AppImage needs FUSE; the portable .tar.xz build does not, see references/install.md)"
        elif v[0] < 7:
            info["why"] = "ImageMagick %s found; this skill needs 7" % vstr(v)
        else:
            m = re.search(r"Delegates \(built-in\):(.*)", out)
            info.update(ok=True, version=v, delegates=set(m.group(1).split()) if m else set())
    _cache["magick"] = info
    return info


def exiftool_info():
    if "exiftool" in _cache:
        return _cache["exiftool"]
    info = {"name": "exiftool", "ok": False, "path": shutil.which("exiftool")}
    if info["path"]:
        code, out = _probe_version(info["path"], ["-ver"])
        v = _version_generic(out or "")
        if code == 0 and v:
            info.update(ok=True, version=v)
        else:
            info["why"] = "found but would not run"
    _cache["exiftool"] = info
    return info


def tesseract_info():
    if "tesseract" in _cache:
        return _cache["tesseract"]
    info = {"name": "tesseract", "ok": False, "path": shutil.which("tesseract")}
    if info["path"]:
        code, out = _probe_version(info["path"], ["--version"])
        v = _version_generic((out or "").splitlines()[0] if out else "")
        if code == 0 and v:
            info.update(ok=True, version=v)
            _, langs = _probe_version(info["path"], ["--list-langs"])
            info["langs"] = [l.strip() for l in (langs or "").splitlines()[1:]
                             if l.strip() and l.strip() != "osd"]
            if v[0] < 4:
                info["ok"] = False
                info["why"] = "version %s is too old; 5 is recommended" % vstr(v)
        else:
            info["why"] = "found but would not run"
    _cache["tesseract"] = info
    return info


WHISPER_PREFERENCE = ["large-v3-turbo", "large-v3-turbo-q5_0", "large-v3-turbo-q8_0", "large-v3",
                      "medium", "medium.en", "small", "small.en", "base", "base.en", "tiny", "tiny.en"]


def whisper_model_dir():
    return os.environ.get("WHISPER_MODELS_DIR") or os.path.join(
        os.path.expanduser("~"), ".cache", "whisper.cpp")


def whisper_models():
    """{name: path} for ggml models in the model directory (and WHISPER_MODEL if set)."""
    found = {}
    d = whisper_model_dir()
    if os.path.isdir(d):
        for f in sorted(os.listdir(d)):
            m = re.match(r"^ggml-(.+)\.bin$", f)
            if m:
                found[m.group(1)] = os.path.join(d, f)
    env = os.environ.get("WHISPER_MODEL")
    if env and os.path.isfile(env):
        m = re.match(r"^ggml-(.+)\.bin$", os.path.basename(env))
        found[m.group(1) if m else os.path.basename(env)] = env
    return found


def whisper_info():
    if "whisper" in _cache:
        return _cache["whisper"]
    path = None
    for name in ("whisper-cli", "whisper-cpp"):
        path = shutil.which(name)
        if path:
            break
    info = {"name": "whisper", "ok": False, "path": path, "models": whisper_models()}
    if path:
        code, out = _probe_version(path, ["--help"])
        if code is None:
            info["why"] = "found but would not run"
        else:
            info["ok"] = True
            if not info["models"]:
                info["note"] = "no model downloaded yet (transcribe.py --download small)"
    _cache["whisper"] = info
    return info


def pdftoppm_info():
    if "pdftoppm" in _cache:
        return _cache["pdftoppm"]
    info = {"name": "pdftoppm", "ok": False, "path": shutil.which("pdftoppm")}
    if info["path"]:
        code, out = _probe_version(info["path"], ["-v"])
        v = _version_generic(out or "")
        info.update(ok=v is not None, version=v)
        if not v:
            info["why"] = "found but would not run"
    _cache["pdftoppm"] = info
    return info


FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/Library/Fonts/Arial Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
]


def find_font(preferred=None):
    """A .ttf/.ttc path for text rendering, or None."""
    if preferred:
        if os.path.isfile(preferred):
            return preferred
        fail("font file not found: " + preferred)
    env = os.environ.get("MEDIA_FONT")
    if env and os.path.isfile(env):
        return env
    for f in FONT_CANDIDATES:
        if os.path.isfile(f):
            return f
    return None


def tool(name):
    return {"ffmpeg": ffmpeg_info, "magick": magick_info, "exiftool": exiftool_info,
            "tesseract": tesseract_info, "whisper": whisper_info,
            "pdftoppm": pdftoppm_info}[name]()


def have(name):
    return tool(name)["ok"]


def require(name, purpose):
    """Fail with an install hint when a tool is not usable."""
    info = tool(name)
    if info["ok"]:
        return info
    why = info.get("why") or "not installed"
    fail("%s needs %s (%s). Install: %s" % (purpose, TOOLS[name]["label"], why,
                                            install_hint(name, short=True)))


def has_filter(name):
    f = ffmpeg_info()
    return f["ok"] and name in f.get("filters", set())


# ---------------------------------------------------------------- install commands

TOOLS = {
    "ffmpeg": {"label": "ffmpeg", "role": "all video and audio work; ffprobe reads any media file",
               "brew": "ffmpeg", "apt": "ffmpeg"},
    "magick": {"label": "ImageMagick 7", "role": "images, contact sheet labels, titles and captions",
               "brew": "imagemagick", "apt": None},
    "exiftool": {"label": "exiftool", "role": "metadata, capture dates, GPS, privacy scrubs",
                 "brew": "exiftool", "apt": "libimage-exiftool-perl"},
    "tesseract": {"label": "tesseract", "role": "OCR: text from images, scans and video frames",
                  "brew": "tesseract", "apt": "tesseract-ocr"},
    "whisper": {"label": "whisper.cpp", "role": "speech to text: transcripts, captions, finding moments",
                "brew": "whisper-cpp", "apt": None},
    "pdftoppm": {"label": "poppler (pdftoppm)", "role": "PDF pages to images, for OCR and previews",
                 "brew": "poppler", "apt": "poppler-utils"},
}

MAGICK_PORTABLE = """\
# apt's imagemagick is version 6 on Debian 12 / Ubuntu 24.04; use ImageMagick's portable Linux build
sudo apt install curl xz-utils
arch=$(uname -m | sed 's/x86_64/x64/; s/aarch64/arm64/')
url=$(curl -fsSL https://api.github.com/repos/ImageMagick/ImageMagick/releases/latest | grep -o "https://[^\\"]*portable-Q16-HDRI-linux-$arch.tar.xz")
curl -fsSL "$url" | sudo tar -xJ -C /opt
sudo ln -sf "$(ls -d /opt/ImageMagick-*-portable-Q16-HDRI-linux-$arch | tail -1)/bin/magick" /usr/local/bin/magick"""

WHISPER_BUILD = """\
sudo apt install build-essential cmake git
git clone https://github.com/ggml-org/whisper.cpp ~/src/whisper.cpp && cd ~/src/whisper.cpp
cmake -B build && cmake --build build -j --config Release --target whisper-cli
# NVIDIA GPU: add -DGGML_CUDA=1 to the first cmake (needs the CUDA toolkit)
# ARM64 "target specific option mismatch" errors: add -DGGML_NATIVE=OFF to the first cmake
sudo cp build/bin/whisper-cli /usr/local/bin/"""


def install_hint(name, short=False):
    """The install command(s) for a tool on this platform."""
    p = platform_info()
    t = TOOLS[name]
    if p["os"] == "macos":
        cmd = "brew install " + t["brew"]
        if not shutil.which("brew"):
            cmd = "install Homebrew from https://brew.sh, then: " + cmd
        return cmd
    if p["os"] == "debian":
        if name == "magick":
            return ("ImageMagick 7's portable build (apt's imagemagick is version 6); see references/install.md"
                    if short else MAGICK_PORTABLE)
        if name == "whisper":
            return "build whisper.cpp from source (see references/install.md)" if short else WHISPER_BUILD
        return "sudo apt install " + t["apt"]
    return "see references/install.md"


# ---------------------------------------------------------------- ffprobe

def ffprobe(path, extra=None):
    """Full ffprobe JSON (format + streams) for a file."""
    require("ffmpeg", "reading " + os.path.basename(path))
    if not os.path.exists(path):
        fail("file not found: " + path)
    cmd = [ffmpeg_info()["ffprobe"], "-v", "error", "-protocol_whitelist", "file,pipe",
           "-show_format", "-show_streams", "-of", "json"] + (extra or []) + [path]
    p = run(cmd, check=False)
    if p.returncode != 0:
        fail("ffprobe cannot read %s: %s" % (path, (p.stderr or "").strip().splitlines()[-1:] or "unknown error"))
    return json.loads(p.stdout or "{}")


def _rotation(stream):
    for sd in stream.get("side_data_list", []) or []:
        if "rotation" in sd:
            try:
                return int(round(float(sd["rotation"])))
            except (TypeError, ValueError):
                pass
    try:
        return -int(stream.get("tags", {}).get("rotate", 0))
    except (TypeError, ValueError):
        return 0


def _rate(text):
    try:
        n, d = str(text).split("/")
        return float(n) / float(d) if float(d) else 0.0
    except (ValueError, ZeroDivisionError):
        return 0.0


HDR_TRANSFERS = {"smpte2084": "PQ", "arib-std-b67": "HLG"}


def media_info(path):
    """A compact, normalized description of a media file from ffprobe."""
    data = ffprobe(path)
    fmt = data.get("format", {})
    streams = data.get("streams", [])
    info = {
        "path": path,
        "format": fmt.get("format_name", ""),
        "duration": float(fmt.get("duration") or 0),
        "size": int(fmt.get("size") or os.path.getsize(path)),
        "bit_rate": int(fmt.get("bit_rate") or 0),
        "tags": fmt.get("tags", {}),
        "video": None, "audio": [], "subtitles": [], "data": [],
    }
    for s in streams:
        kind = s.get("codec_type")
        if kind == "video" and not (s.get("disposition", {}) or {}).get("attached_pic") and info["video"] is None:
            w, h = int(s.get("width") or 0), int(s.get("height") or 0)
            rot = _rotation(s)
            sar = s.get("sample_aspect_ratio", "1:1")
            try:
                sn, sd = [int(x) for x in sar.split(":")]
                sar_f = sn / sd if sn and sd else 1.0
            except ValueError:
                sar_f = 1.0
            dw, dh = int(round(w * sar_f)), h
            if abs(rot) % 180 == 90:
                dw, dh = dh, dw
            r, avg = _rate(s.get("r_frame_rate")), _rate(s.get("avg_frame_rate"))
            pix = s.get("pix_fmt", "")
            depth = 10 if re.search(r"10|p010", pix) else 12 if "12" in pix else 8
            trc = s.get("color_transfer", "")
            hdr = HDR_TRANSFERS.get(trc)
            for sd_ in s.get("side_data_list", []) or []:
                if "DOVI" in sd_.get("side_data_type", "") or "Dolby Vision" in sd_.get("side_data_type", ""):
                    hdr = (hdr + "+Dolby Vision") if hdr else "Dolby Vision"
            dur = float(s.get("duration") or 0) or info["duration"]
            info["video"] = {
                "codec": s.get("codec_name", "?"), "profile": s.get("profile", ""),
                "width": w, "height": h, "display_width": dw, "display_height": dh,
                "rotation": rot, "fps": avg or r, "vfr": bool(r and avg and abs(r - avg) / r > 0.02),
                "pix_fmt": pix, "bit_depth": depth, "hdr": hdr, "color_transfer": trc,
                "color_primaries": s.get("color_primaries", ""), "duration": dur,
                "frames": int(s.get("nb_frames") or 0),
                "image": is_image_path(path) or info["format"] == "image2" or info["format"].endswith("_pipe"),
            }
        elif kind == "audio":
            info["audio"].append({
                "codec": s.get("codec_name", "?"), "sample_rate": int(s.get("sample_rate") or 0),
                "channels": int(s.get("channels") or 0), "layout": s.get("channel_layout", ""),
                "language": s.get("tags", {}).get("language", ""),
            })
        elif kind == "subtitle":
            info["subtitles"].append({"codec": s.get("codec_name", "?"),
                                      "language": s.get("tags", {}).get("language", "")})
        else:
            info["data"].append(s.get("codec_tag_string") or s.get("codec_name") or kind)
    return info


def even(n):
    n = int(round(n))
    return n - (n % 2)


def fit_box(w, h, max_w, max_h):
    """Scale (w, h) down to fit in (max_w, max_h), keeping aspect; never up."""
    s = min(1.0, max_w / float(w), max_h / float(h))
    return max(2, even(w * s)), max(2, even(h * s))


def sdr_filter(video):
    """Filter chain that tone-maps an HDR stream to SDR BT.709, or '' for SDR input.

    Returns (chain, note). Uses zscale+tonemap when available; otherwise an
    approximate colorspace conversion, which is fine for HLG (iPhone) footage.
    """
    hdr = (video or {}).get("hdr")
    if not hdr:
        return "", None
    if has_filter("zscale") and has_filter("tonemap"):
        if "PQ" in hdr or ("Dolby" in hdr and "HLG" not in hdr):
            chain = ("zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,"
                     "tonemap=tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv420p")
        else:  # HLG
            chain = ("zscale=tin=arib-std-b67:min=bt2020nc:pin=bt2020:t=linear:npl=100,format=gbrpf32le,"
                     "zscale=p=bt709,tonemap=tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv420p")
        return chain, "tone-mapped %s HDR to SDR" % hdr
    if has_filter("colorspace"):
        chain = "format=yuv420p10le,colorspace=all=bt709:iall=bt2020:itrc=bt2020-10:fast=1:format=yuv420p"
        note = "converted %s HDR to SDR approximately (this ffmpeg has no zscale)" % hdr
        if "PQ" in hdr:
            note += "; PQ footage may look dim or flat"
        return chain, note
    return "", "%s HDR input; this ffmpeg cannot tone-map, so colors may look washed out" % hdr


def ffmpeg_cmd():
    return [require("ffmpeg", "this job")["path"], "-hide_banner", "-nostdin", "-y"]


def safe_input(path, pre=None):
    """Input args for a local file, with network protocols disabled."""
    return (pre or []) + ["-protocol_whitelist", "file,pipe", "-i", path]


def magick_cmd():
    return [require("magick", "this job")["path"]]


def filter_script_args(graph, workdir):
    """Pass a filter graph inline, or through a file when it is long."""
    if len(graph) < 60000:
        return ["-filter_complex", graph]
    path = os.path.join(workdir, "graph.txt")
    with open(path, "w") as f:
        f.write(graph)
    if ffmpeg_info()["version"] >= (7, 0):
        return ["-/filter_complex", path]
    return ["-filter_complex_script", path]
