#!/usr/bin/env python3
"""Render a video from a JSON edit spec: clips, photos, titles, transitions, overlays, captions, music.

    python3 scripts/video_edit.py edit.json --preview   # fast 480p render to check timing
    python3 scripts/video_edit.py edit.json             # full render, then verified
    python3 scripts/video_edit.py edit.json --print     # show the ffmpeg command, render nothing
    python3 scripts/video_edit.py edit.json --sheet     # also make a contact sheet of the result

The spec format is in references/video-edit.md; templates/ has examples.
Paths in the spec are relative to the spec file. Everything compiles to one
ffmpeg command. Text (titles, overlays, captions) is drawn with ImageMagick 7;
without it, ffmpeg's drawtext is used if this build has it.
"""

import argparse
import json
import math
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tools  # noqa: E402

SIZE_PRESETS = {"landscape": (1920, 1080), "vertical": (1080, 1920), "portrait": (1080, 1920),
                "square": (1080, 1080), "4k": (3840, 2160), "720p": (1280, 720)}
FITS = ("contain", "cover", "blur")
KENBURNS = ("in", "out", "left", "right", "up", "down")
POSITIONS = {
    "tl": (0, 0), "top-left": (0, 0), "t": (1, 0), "top": (1, 0), "tc": (1, 0), "tr": (2, 0), "top-right": (2, 0),
    "l": (0, 1), "left": (0, 1), "c": (1, 1), "center": (1, 1), "r": (2, 1), "right": (2, 1),
    "bl": (0, 2), "bottom-left": (0, 2), "b": (1, 2), "bottom": (1, 2), "bc": (1, 2), "br": (2, 2),
    "bottom-right": (2, 2),
}
ZOOM = 0.15        # Ken Burns zoom amount
KB_SCALE = 3       # render Ken Burns from a 3x canvas so the motion is smooth
COMMON_KEYS = {"transition", "overlays", "fit", "background", "duration", "focus"}
CLIP_KEYS = {
    "video": COMMON_KEYS | {"video", "in", "out", "mute", "volume"},
    "image": COMMON_KEYS | {"image", "kenburns"},
    "title": COMMON_KEYS | {"title", "subtitle", "color", "size"},
    "color": COMMON_KEYS | {"color"},
}
SPEC_KEYS = {"size", "fps", "fit", "background", "transition", "clips", "overlays", "captions", "audio",
             "normalize", "out", "font", "crf", "preset", "focus", "gif_width", "gif_fps", "_out", "$schema", "comment"}
AUDIO = "aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo"


class SpecError(Exception):
    pass


# ---------------------------------------------------------------- spec parsing (pure)

def parse_size(value):
    if value is None:
        return None
    if isinstance(value, str):
        if value.lower() in SIZE_PRESETS:
            return SIZE_PRESETS[value.lower()]
        m = re.match(r"^\s*(\d+)\s*[x×:]\s*(\d+)\s*$", value)
        if not m:
            raise SpecError("size %r: use [width, height], \"1080x1920\", or one of %s" % (value, ", ".join(SIZE_PRESETS)))
        value = [int(m.group(1)), int(m.group(2))]
    if not (isinstance(value, (list, tuple)) and len(value) == 2):
        raise SpecError("size must be [width, height]")
    w, h = int(value[0]), int(value[1])
    if not (16 <= w <= 7680 and 16 <= h <= 7680):
        raise SpecError("size %dx%d is out of range" % (w, h))
    return tools.even(w), tools.even(h)


def parse_transition(value, default, where, known=None):
    """-> (type, duration); type None means a cut."""
    if value is None:
        return default
    if value is False or value in ("cut", "none"):
        return (None, 0.0)
    if isinstance(value, str):
        value = {"type": value}
    if not isinstance(value, dict):
        raise SpecError("%s: transition must be a name or {\"type\": ..., \"duration\": ...}" % where)
    kind = value.get("type", "fade")
    if kind in ("cut", "none", None):
        return (None, 0.0)
    if known and kind not in known:
        raise SpecError("%s: unknown transition %r; this ffmpeg has: %s" % (where, kind, ", ".join(sorted(known))))
    dur = float(value.get("duration", default[1] if default and default[0] else 0.5))
    if dur <= 0:
        return (None, 0.0)
    return (kind, dur)


def timeline(durations, transitions):
    """Start times and total length. transitions[i] is the overlap into clip i (transitions[0] ignored).

    Each clip must be long enough for its incoming and outgoing transitions.
    """
    n = len(durations)
    t = [0.0] + [transitions[i] for i in range(1, n)] + [0.0]
    errors = []
    for i in range(n):
        if t[i] + t[i + 1] > durations[i] + 1e-6:
            errors.append("clip %d (%.2fs) is shorter than its transitions (%.2fs in + %.2fs out)" %
                          (i + 1, durations[i], t[i], t[i + 1]))
    if errors:
        raise SpecError("; ".join(errors))
    starts = [0.0]
    for i in range(1, n):
        starts.append(starts[-1] + durations[i - 1] - t[i])
    total = starts[-1] + durations[-1] if n else 0.0
    return starts, total


def parse_srt(text):
    cues = []
    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n").strip()):
        lines = block.strip().splitlines()
        for i, line in enumerate(lines):
            m = re.match(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)", line)
            if m:
                g = [int(x) for x in m.groups()]
                a = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000.0
                b = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000.0
                body = re.sub(r"<[^>]+>|\{\\[^}]+\}", "", "\n".join(lines[i + 1:])).strip()
                if body and b > a:
                    cues.append((a, b, body))
                break
    return sorted(cues)


def position_expr(pos, margin_px, ow="overlay_w", oh="overlay_h"):
    """ffmpeg overlay x, y expressions for a named position or [fx, fy] fractions."""
    if isinstance(pos, (list, tuple)) and len(pos) == 2:
        fx, fy = float(pos[0]), float(pos[1])
        return "(main_w-%s)*%g" % (ow, fx), "(main_h-%s)*%g" % (oh, fy)
    if pos not in POSITIONS:
        raise SpecError("position %r: use tl, t, tr, l, c, r, bl, b, br, or [x, y] fractions" % (pos,))
    col, row = POSITIONS[pos]
    x = ["%d" % margin_px, "(main_w-%s)/2" % ow, "main_w-%s-%d" % (ow, margin_px)][col]
    y = ["%d" % margin_px, "(main_h-%s)/2" % oh, "main_h-%s-%d" % (oh, margin_px)][row]
    return x, y


def kenburns_exprs(mode, frames):
    """zoompan z, x, y expressions for a Ken Burns move over `frames` output frames."""
    n = max(1, frames - 1)
    p = "min(on/%d,1)" % n
    cx, cy = "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"
    if mode == "in":
        return "1+%g*%s" % (ZOOM, p), cx, cy
    if mode == "out":
        return "%g-%g*%s" % (1 + ZOOM, ZOOM, p), cx, cy
    z = "%g" % (1 + ZOOM)
    if mode == "left":
        return z, "(iw-iw/zoom)*(1-%s)" % p, cy
    if mode == "right":
        return z, "(iw-iw/zoom)*%s" % p, cy
    if mode == "up":
        return z, cx, "(ih-ih/zoom)*(1-%s)" % p
    return z, cx, "(ih-ih/zoom)*%s" % p  # down


def fit_chain(mode, w, h, bg, focus=(0.5, 0.5), tag="fb"):
    """Filter chain that fits any input into w x h. For 'blur' it is a sub-graph using split/overlay."""
    if mode == "cover":
        fx, fy = focus
        return ("scale=%d:%d:force_original_aspect_ratio=increase,crop=%d:%d:(iw-%d)*%g:(ih-%d)*%g"
                % (w, h, w, h, w, fx, h, fy))
    if mode == "contain":
        return ("scale=%d:%d:force_original_aspect_ratio=decrease:force_divisible_by=2,"
                "pad=%d:%d:(ow-iw)/2:(oh-ih)/2:color=%s" % (w, h, w, h, bg))
    # blur: blurred cover background with the contained picture on top
    return ("split=2[{t}_bg][{t}_fg];[{t}_bg]scale=%d:%d:force_original_aspect_ratio=increase,crop=%d:%d,"
            "boxblur=luma_radius=min(h\\,w)/20:luma_power=2,eq=brightness=-0.08[{t}_b];"
            "[{t}_fg]scale=%d:%d:force_original_aspect_ratio=decrease:force_divisible_by=2[{t}_f];"
            "[{t}_b][{t}_f]overlay=(W-w)/2:(H-h)/2".format(t=tag) % (w, h, w, h, w, h))


def color(value, default):
    v = str(value or default)
    if re.match(r"^#?[0-9a-fA-F]{6}([0-9a-fA-F]{2})?$", v):
        return "#" + v.lstrip("#")
    if re.match(r"^[a-zA-Z]+$", v):
        return v
    raise SpecError("color %r: use #rrggbb, #rrggbbaa, or a name" % value)


def magick_color(c):
    return c


def ff_color(c):
    """#rrggbbaa -> 0xrrggbb@alpha for ffmpeg."""
    if c.startswith("#") and len(c) == 9:
        return "0x%s@%.2f" % (c[1:7], int(c[7:9], 16) / 255.0)
    return c.replace("#", "0x")


# ---------------------------------------------------------------- the builder

class Build:
    def __init__(self, spec, spec_dir, work, preview=False, known_transitions=None):
        self.spec = spec
        self.dir = spec_dir
        self.work = work
        self.preview = preview
        self.known = known_transitions
        self.inputs = []      # list of argument lists
        self.graph = []       # filter chains
        self.notes = []
        self.errors = []
        self.text_mode = "magick" if tools.have("magick") else "drawtext" if tools.has_filter("drawtext") else None
        self.font = tools.find_font(spec.get("font") and self.path(spec["font"]))
        self.n_text = 0
        self.caption_reserve = 0

    # -- helpers
    def path(self, p):
        p = os.path.expanduser(str(p))
        return p if os.path.isabs(p) else os.path.normpath(os.path.join(self.dir, p))

    def add_input(self, args):
        self.inputs.append(args)
        return len(self.inputs) - 1

    def chain(self, text):
        self.graph.append(text)

    def err(self, where, msg):
        self.errors.append("%s: %s" % (where, msg))

    # -- text rendering
    def text_png(self, text, px, fill, box, max_w, where):
        """Render text to a transparent PNG (optionally on a box). Returns path or None."""
        if self.text_mode != "magick":
            return None
        if not self.font:
            self.err(where, "no font file found; set \"font\" in the spec or install fonts-dejavu-core")
            return None
        self.n_text += 1
        txt = os.path.join(self.work, "text%03d.txt" % self.n_text)
        out = os.path.join(self.work, "text%03d.png" % self.n_text)
        with open(txt, "w", encoding="utf-8") as f:
            f.write(text)
        pad = max(4, int(px * 0.35))
        bg = box if box else "none"
        base = tools.magick_cmd() + ["-background", bg, "-fill", fill, "-font", self.font, "-pointsize", str(px)]
        tools.run(base + ["label:@" + txt, out])
        w = int(tools.run(tools.magick_cmd() + ["identify", "-format", "%w", out]).stdout.strip() or 0)
        if w > max_w - 2 * pad:
            tools.run(base + ["-size", "%dx" % (max_w - 2 * pad), "-gravity", "center", "caption:@" + txt, "-trim",
                              "+repage", out])
        if box:
            tools.run(tools.magick_cmd() + [out, "-bordercolor", bg, "-border", "%dx%d" % (pad, int(pad * 0.6)), out])
        else:  # soft shadow so text reads on any picture
            tools.run(tools.magick_cmd() + [out, "(", "+clone", "-background", "black", "-shadow", "70x%d+0+%d" %
                                            (max(2, px // 12), max(1, px // 24)), ")", "+swap", "-background", "none",
                                            "-layers", "merge", "+repage", out])
        return out

    def title_png(self, clip, w, h, where):
        bg = color(clip.get("background"), "#111111")
        fill = color(clip.get("color"), "#ffffff")
        out = os.path.join(self.work, "title%03d.png" % (self.n_text + 1))
        unit = min(w, h)
        size = float(clip.get("size", 0.09))
        title_png = self.text_png(str(clip.get("title", "")), int(unit * size), fill, None, int(w * 0.85), where) \
            if clip.get("title") else None
        sub_png = self.text_png(str(clip["subtitle"]), int(unit * size * 0.5), fill, None, int(w * 0.85), where) \
            if clip.get("subtitle") else None
        if self.text_mode != "magick":
            return None
        cmd = tools.magick_cmd() + ["-size", "%dx%d" % (w, h), "xc:" + bg]
        parts = [p for p in (title_png, sub_png) if p]
        if parts:
            cmd += ["("] + parts + ["-background", "none", "-gravity", "center", "-smush", str(int(unit * 0.02)), ")",
                    "-gravity", "center", "-composite"]
        tools.run(cmd + [out])
        return out

    def drawtext(self, text, px, fill, box, pos, margin, where, enable=None, y_expr=None, lift=True):
        """ffmpeg drawtext filter (fallback when ImageMagick is missing). One line of text."""
        if self.text_mode != "drawtext":
            self.notes.append("%s: text skipped (needs ImageMagick 7 or an ffmpeg with drawtext)" % where)
            return None
        text = " ".join(str(text).split())
        # drawtext cannot wrap: shrink the font until an estimate of the width fits 90% of the frame
        px = int(min(px, self.W * 0.9 / max(1, len(text) * 0.58)))
        self.n_text += 1
        txt = os.path.join(self.work, "dt%03d.txt" % self.n_text)
        with open(txt, "w", encoding="utf-8") as f:
            f.write(text)
        x, y = position_expr(pos, margin, "text_w", "text_h")
        if lift and self.caption_reserve and not isinstance(pos, (list, tuple)) and POSITIONS.get(pos, (0, 0))[1] == 2:
            y = "main_h-text_h-%d" % max(margin, self.caption_reserve)
        x = x.replace("main_w", "w").replace("main_h", "h")
        y = (y_expr or y).replace("main_w", "w").replace("main_h", "h")
        opts = ["textfile='%s'" % txt.replace("'", "\\'"), "fontsize=%d" % px, "fontcolor=%s" % ff_color(fill),
                "x=%s" % x, "y=%s" % y]
        if self.font:
            opts.append("fontfile='%s'" % self.font.replace("'", "\\'"))
        if box:
            opts += ["box=1", "boxcolor=%s" % ff_color(box), "boxborderw=%d" % max(4, px // 3)]
        else:
            opts += ["shadowx=2", "shadowy=2", "shadowcolor=black@0.7"]
        if enable:
            opts.append("enable='%s'" % enable)
        return "drawtext=" + ":".join(opts)

    # -- probing
    def probe(self, src, where, need_video=True):
        if not os.path.exists(src):
            self.err(where, "file not found: %s" % src)
            return None
        try:
            info = tools.media_info(src)
        except tools.MediaError as e:
            self.err(where, str(e))
            return None
        if need_video and not info["video"]:
            self.err(where, "%s has no video" % src)
            return None
        return info

    # -- clips
    def build(self):
        s = self.spec
        clips = s.get("clips")
        extra = sorted(set(s) - SPEC_KEYS)
        if extra:
            self.err("spec", "unknown key%s: %s (allowed: %s)" % ("s" if len(extra) > 1 else "", ", ".join(extra),
                                                                  ", ".join(sorted(SPEC_KEYS - {"_out", "$schema"}))))
        if not isinstance(clips, list) or not clips:
            raise SpecError("the spec needs a non-empty \"clips\" list")
        self.fps = float(s.get("fps", 30))
        if not 1 <= self.fps <= 120:
            raise SpecError("fps must be between 1 and 120")
        size = parse_size(s.get("size"))
        if size is None:  # default: first video or image clip's shape, at most 1920 on the long side
            size = (1920, 1080)
            for c in clips:
                src = c.get("video") or c.get("image")
                if src and os.path.exists(self.path(src)):
                    try:
                        if c.get("video"):
                            v = tools.media_info(self.path(src))["video"]
                            dw, dh = v["display_width"], v["display_height"]
                        else:
                            dw, dh = self.image_size(self.path(src))
                        size = tools.fit_box(dw, dh, 1920, 1920)
                    except (tools.MediaError, TypeError):
                        pass
                    break
        self.W, self.H = size
        cap = s.get("captions")
        if cap and (not isinstance(cap, dict) or cap.get("pos", "bottom") != "top"):
            size_f = float(cap.get("size", 0.05)) if isinstance(cap, dict) else 0.05
            margin_f = float(cap.get("margin", 0.07)) if isinstance(cap, dict) else 0.07
            # room for two caption lines, so lower thirds and logos sit above the captions
            self.caption_reserve = int(self.H * margin_f + min(self.W, self.H) * size_f * 2.8)
        self.bg = color(s.get("background"), "#000000")
        self.fit = s.get("fit", "contain")
        if self.fit not in FITS:
            raise SpecError("fit %r: use one of %s" % (self.fit, ", ".join(FITS)))
        default_tr = parse_transition(s.get("transition"), (None, 0.0), "transition", self.known)

        durations, trans, kinds = [], [], []
        self.clip_info = []
        for i, c in enumerate(clips):
            where = "clip %d" % (i + 1)
            if not isinstance(c, dict):
                raise SpecError("%s must be an object" % where)
            kind = [k for k in ("video", "image", "title", "color") if k in c]
            if len(kind) != 1:
                self.err(where, "needs exactly one of \"video\", \"image\", \"title\" or \"color\"")
                durations.append(1.0)
                trans.append(0.0)
                kinds.append(None)
                self.clip_info.append(None)
                continue
            kind = kind[0]
            kinds.append(kind)
            extra = sorted(set(c) - CLIP_KEYS[kind])
            if extra:
                self.err(where, "unknown key%s for a %s clip: %s (allowed: %s)" % (
                    "s" if len(extra) > 1 else "", kind, ", ".join(extra), ", ".join(sorted(CLIP_KEYS[kind]))))
            info = None
            if kind == "video":
                info = self.probe(self.path(c["video"]), where)
                start = tools.parse_time(c.get("in", 0))
                if info:
                    length = info["video"]["duration"] or info["duration"]
                    end = tools.parse_time(c["out"]) if "out" in c else \
                        (start + float(c["duration"]) if "duration" in c else length)
                    if start >= length:
                        self.err(where, "in=%s is past the end of %s (%s)" % (
                            tools.human_time(start), c["video"], tools.human_time(length)))
                    elif end > length + 0.05:
                        self.err(where, "out=%s is past the end of %s (%s)" % (
                            tools.human_time(end), c["video"], tools.human_time(length)))
                    elif end <= start:
                        self.err(where, "out must be after in")
                    d = max(0.1, min(end, length) - start)
                else:
                    d = 1.0
            else:
                d = float(c.get("duration", 4 if kind == "image" else 3))
                if kind == "image" and not os.path.exists(self.path(c["image"])):
                    self.err(where, "file not found: %s" % self.path(c["image"]))
                if c.get("kenburns") not in (None, False, True) + KENBURNS:
                    self.err(where, "kenburns %r: use one of %s" % (c["kenburns"], ", ".join(KENBURNS)))
            durations.append(d)
            try:
                tr = parse_transition(c.get("transition"), default_tr, where, self.known) if i else (None, 0.0)
            except SpecError as e:
                self.errors.append(str(e))
                tr = (None, 0.0)
            if i == 0 and c.get("transition"):
                self.notes.append("clip 1: a transition into the first clip has no effect")
            trans.append(tr)
            self.clip_info.append(info)
        if self.errors:
            raise SpecError("\n  ".join([""] + self.errors).strip())

        starts, total = timeline(durations, [t[1] for t in trans])
        self.durations, self.trans, self.starts, self.total = durations, trans, starts, total

        # per-clip video and audio streams
        self.has_clip_audio = any(
            k == "video" and info and info["audio"] and not c.get("mute")
            for k, info, c in zip(kinds, self.clip_info, clips))
        music = s.get("audio") or {}
        self.has_audio = (self.has_clip_audio or bool(music.get("music"))) and \
            not s.get("_out", "").lower().endswith(".gif")
        for i, (c, kind) in enumerate(zip(clips, kinds)):
            self.build_clip(i, c, kind)
        if self.errors:
            raise SpecError("\n  ".join([""] + self.errors).strip())

        # join
        v, a = "cv0", "ca0"
        for i in range(1, len(clips)):
            kind, dur = trans[i]
            if kind:
                self.chain("[%s][cv%d]xfade=transition=%s:duration=%g:offset=%g[jv%d]" % (v, i, kind, dur, starts[i], i))
                if self.has_audio:
                    self.chain("[%s][ca%d]acrossfade=d=%g:c1=tri:c2=tri[ja%d]" % (a, i, dur, i))
            else:
                self.chain("[%s][cv%d]concat=n=2:v=1:a=0[jv%d]" % (v, i, i))
                if self.has_audio:
                    self.chain("[%s][ca%d]concat=n=2:v=0:a=1[ja%d]" % (a, i, i))
            v, a = "jv%d" % i, "ja%d" % i

        v = self.apply_overlays(v, s.get("overlays") or [], self.total, "overlays", "g")
        v = self.apply_captions(v, s.get("captions"))
        self.final_video(v)
        if self.has_audio:
            self.final_audio(a, music, s.get("normalize", False))
        if self.errors:
            raise SpecError("\n  ".join([""] + self.errors).strip())

    def image_size(self, path):
        if tools.have("magick"):
            p = tools.run(tools.magick_cmd() + ["identify", "-format", "%[orientation] %w %h", path + "[0]"])
            o, w, h = p.stdout.split()
            w, h = int(w), int(h)
            return (h, w) if o in ("LeftTop", "RightTop", "RightBottom", "LeftBottom") else (w, h)
        v = tools.media_info(path)["video"]
        return v["display_width"], v["display_height"]

    def focus(self, c):
        f = c.get("focus", self.spec.get("focus", 0.5))
        if isinstance(f, (int, float)):
            return (float(f), 0.5)
        if isinstance(f, (list, tuple)) and len(f) == 2:
            return (float(f[0]), float(f[1]))
        raise SpecError("focus must be a number (horizontal 0-1) or [x, y]")

    def build_clip(self, i, c, kind):
        where = "clip %d" % (i + 1)
        W, H, F, d = self.W, self.H, self.fps, self.durations[i]
        fit = c.get("fit", self.fit)
        if fit not in FITS:
            self.err(where, "fit %r: use one of %s" % (fit, ", ".join(FITS)))
            return
        bg = color(c.get("background"), self.bg)
        tail = "fps=%g,setsar=1,format=yuv420p,tpad=stop_mode=clone:stop_duration=2,trim=duration=%g,setpts=PTS-STARTPTS,settb=AVTB" % (F, d)
        label = "cv%d" % i if not c.get("overlays") else "cb%d" % i

        if kind == "video":
            info = self.clip_info[i]
            src = self.path(c["video"])
            start = tools.parse_time(c.get("in", 0))
            k = self.add_input(["-ss", "%.3f" % start, "-t", "%.3f" % (d + 0.5)] + tools.safe_input(src))
            sdr, note = tools.sdr_filter(info["video"])
            if note:
                self.notes.append("%s: %s" % (where, note))
            pre = (sdr + ",") if sdr else ""
            self.chain("[%d:v]%ssetpts=PTS-STARTPTS,%s,%s[%s]" % (k, pre, fit_chain(fit, W, H, ff_color(bg), self.focus(c), "fb%d" % i), tail, label))
            if self.has_audio:
                if info["audio"] and not c.get("mute"):
                    vol = float(c.get("volume", 1.0))
                    self.chain("[%d:a]asetpts=PTS-STARTPTS,aresample=48000:async=1:first_pts=0,%s,volume=%g,"
                               "apad,atrim=duration=%g,asetpts=PTS-STARTPTS[ca%d]" % (k, AUDIO, vol, d, i))
                else:
                    self.silence(i, d)
        elif kind == "image":
            src = self.path(c["image"])
            kb = c.get("kenburns")
            kb = "in" if kb is True else kb
            scale = KB_SCALE if kb else 1
            img = self.prepare_image(src, fit, W * scale, H * scale, bg, self.focus(c), where)
            if kb:
                frames = int(round(d * F)) + 1
                z, x, y = kenburns_exprs(kb, frames)
                k = self.add_input(tools.safe_input(img))
                pre = "" if img != src else fit_chain(fit, W * scale, H * scale, ff_color(bg), self.focus(c), "fb%d" % i) + ","
                self.chain("[%d:v]%sscale=%d:%d,zoompan=z='%s':x='%s':y='%s':d=%d:s=%dx%d:fps=%g,%s[%s]" % (
                    k, pre, W * scale, H * scale, z, x, y, frames, W, H, F, tail, label))
            else:
                k = self.add_input(["-loop", "1", "-framerate", "%g" % F, "-t", "%.3f" % (d + 0.5)] + tools.safe_input(img))
                pre = "scale=%d:%d" % (W, H) if img != src else fit_chain(fit, W, H, ff_color(bg), self.focus(c), "fb%d" % i)
                self.chain("[%d:v]%s,%s[%s]" % (k, pre, tail, label))
            if self.has_audio:
                self.silence(i, d)
        else:  # title or plain color
            png = self.title_png(c, W, H, where) if kind == "title" else None
            if png:
                k = self.add_input(["-loop", "1", "-framerate", "%g" % F, "-t", "%.3f" % (d + 0.5)] + tools.safe_input(png))
                self.chain("[%d:v]scale=%d:%d,%s[%s]" % (k, W, H, tail, label))
            else:
                bgc = color(c.get("background") or c.get("color") if kind == "color" else c.get("background"), "#111111")
                src = "color=c=%s:s=%dx%d:r=%g:d=%g" % (ff_color(bgc), W, H, F, d + 0.5)
                chain = src
                if kind == "title":
                    fill = color(c.get("color"), "#ffffff")
                    px = int(min(W, H) * float(c.get("size", 0.09)))
                    title = str(c.get("title", ""))
                    sub = str(c.get("subtitle", "") or "")
                    gap = int(min(W, H) * 0.02)
                    if title:
                        y = "(h-text_h)/2" if not sub else "h/2-text_h-%d" % (gap // 2)
                        dt = self.drawtext(title, px, fill, None, "c", 0, where, y_expr=y)
                        chain += "," + dt if dt else ""
                    if sub:
                        dt = self.drawtext(sub, px // 2, fill, None, "c", 0, where,
                                           y_expr="h/2+%d" % (gap // 2) if title else None)
                        chain += "," + dt if dt else ""
                self.chain("%s,%s[%s]" % (chain, tail, label))
            if self.has_audio:
                self.silence(i, d)

        if c.get("overlays"):
            out = self.apply_overlays(label, c["overlays"], d, where + " overlays", "c%d" % i)
            self.chain("[%s]null[cv%d]" % (out, i))

    def silence(self, i, d):
        self.chain("anullsrc=r=48000:cl=stereo,%s,atrim=duration=%g,asetpts=PTS-STARTPTS[ca%d]" % (AUDIO, d, i))

    def prepare_image(self, src, fit, w, h, bg, focus, where):
        """Upright, fitted copy of a photo at w x h (ImageMagick). Falls back to the original."""
        if not tools.have("magick"):
            self.notes.append("%s: photo used as-is (install ImageMagick 7 to honor EXIF rotation and HEIC)" % where)
            return src
        out = os.path.join(self.work, "img%03d.jpg" % len(self.inputs))
        m = tools.magick_cmd()
        base = [src + "[0]", "-auto-orient", "-colorspace", "sRGB"]
        if fit == "cover":
            gx = {0: "west", 1: "", 2: "east"}[int(round(focus[0] * 2))]
            gy = {0: "north", 1: "", 2: "south"}[int(round(focus[1] * 2))]
            grav = (gy + gx) or "center"
            cmd = m + base + ["-resize", "%dx%d^" % (w, h), "-gravity", grav, "-extent", "%dx%d" % (w, h)]
        elif fit == "contain":
            cmd = m + base + ["-resize", "%dx%d" % (w, h), "-background", bg, "-gravity", "center",
                              "-extent", "%dx%d" % (w, h)]
        else:
            cmd = m + ["("] + base + ["-resize", "%dx%d^" % (w // 4, h // 4), "-gravity", "center",
                                      "-extent", "%dx%d" % (w // 4, h // 4), "-blur", "0x%d" % max(4, w // 120),
                                      "-resize", "%dx%d!" % (w, h), "-modulate", "85", ")",
                       "("] + base + ["-resize", "%dx%d" % (w, h), ")", "-gravity", "center", "-composite"]
        tools.run(cmd + ["-background", bg, "-alpha", "remove", "-alpha", "off", "-quality", "92", out])
        return out

    # -- overlays
    def apply_overlays(self, base, overlays, span, where, tag):
        if not isinstance(overlays, list):
            self.err(where, "overlays must be a list")
            return base
        W, H, F = self.W, self.H, self.fps
        cur = base
        for j, o in enumerate(overlays):
            w = "%s %d" % (where, j + 1)
            if not isinstance(o, dict):
                self.err(w, "must be an object")
                continue
            a = tools.parse_time(o.get("from", 0))
            b = tools.parse_time(o["to"]) if o.get("to") is not None else span
            b = min(b, span)
            if b <= a:
                self.err(w, "\"to\" must be after \"from\" and inside the clip (%s)" % tools.human_time(span))
                continue
            margin = int(min(W, H) * float(o.get("margin", 0.04)))
            pos = o.get("pos", "br" if "image" in o else "bl" if "text" in o else "tr")
            fade = float(o.get("fade", 0.3 if "text" in o or "image" in o else 0))
            enable = "between(t,%g,%g)" % (a, b)
            lbl = "%so%d" % (tag, j)
            try:
                x, y = position_expr(pos, margin)
            except SpecError as e:
                self.err(w, str(e))
                continue
            if self.caption_reserve and not isinstance(pos, (list, tuple)) and POSITIONS[pos][1] == 2:
                y = "main_h-overlay_h-%d" % max(margin, self.caption_reserve)
            if "video" in o:
                src = self.path(o["video"])
                info = self.probe(src, w)
                if not info:
                    continue
                vin = tools.parse_time(o.get("in", 0))
                length = (info["video"]["duration"] or info["duration"]) - vin
                dur = min(b - a, length)
                k = self.add_input(["-ss", "%.3f" % vin, "-t", "%.3f" % dur] + tools.safe_input(src))
                pw = tools.even(W * float(o.get("width", 0.3)))
                border = int(o.get("border", 0))
                sdr, _ = tools.sdr_filter(info["video"])
                chain = "[%d:v]%sfps=%g,setpts=PTS-STARTPTS+%g/TB,scale=%d:-2,setsar=1" % (
                    k, sdr + "," if sdr else "", F, a, pw)
                if border:
                    chain += ",pad=iw+%d:ih+%d:%d:%d:color=%s" % (2 * border, 2 * border, border, border,
                                                                ff_color(color(o.get("border_color"), "#ffffff")))
                self.chain(chain + "[%s]" % lbl)
                enable = "between(t,%g,%g)" % (a, a + dur)
            elif "image" in o:
                src = self.path(o["image"])
                if not os.path.exists(src):
                    self.err(w, "file not found: %s" % src)
                    continue
                k = self.add_input(["-loop", "1", "-framerate", "%g" % F, "-t", "%.3f" % (b + 0.5)] + tools.safe_input(src))
                iw = tools.even(W * float(o.get("width", 0.15)))
                chain = "[%d:v]scale=%d:-2,format=rgba" % (k, iw)
                chain += self.alpha_chain(o, a, b, fade)
                self.chain(chain + "[%s]" % lbl)
            elif "text" in o:
                px = int(min(W, H) * float(o.get("size", 0.045)))
                fill = color(o.get("color"), "#ffffff")
                box = o.get("box", "#000000a0")
                box = color(box, "#000000a0") if box not in (False, None, True) else ("#000000a0" if box is True else None)
                png = self.text_png(str(o["text"]), px, fill, box, int(W * 0.9), w)
                if png is None:
                    dt = self.drawtext(str(o["text"]), px, fill, box, pos, margin, w, enable)
                    if dt:
                        self.chain("[%s]%s[%s]" % (cur, dt, lbl + "d"))
                        cur = lbl + "d"
                    continue
                k = self.add_input(["-loop", "1", "-framerate", "%g" % F, "-t", "%.3f" % (b + 0.5)] + tools.safe_input(png))
                self.chain("[%d:v]format=rgba%s[%s]" % (k, self.alpha_chain(o, a, b, fade), lbl))
            else:
                self.err(w, "needs one of \"image\", \"text\" or \"video\"")
                continue
            nxt = "%sm%d" % (tag, j)
            self.chain("[%s][%s]overlay=x=%s:y=%s:enable='%s':eof_action=pass:format=auto,format=yuv420p[%s]" % (
                cur, lbl, x, y, enable, nxt))
            cur = nxt
        return cur

    @staticmethod
    def alpha_chain(o, a, b, fade):
        chain = ""
        opacity = float(o.get("opacity", 1.0))
        if opacity < 1:
            chain += ",colorchannelmixer=aa=%g" % opacity
        if fade > 0 and b - a > 2 * fade:
            chain += ",fade=t=in:st=%g:d=%g:alpha=1,fade=t=out:st=%g:d=%g:alpha=1" % (a, fade, b - fade, fade)
        return chain

    def apply_captions(self, base, cap):
        if not cap:
            return base
        if isinstance(cap, str):
            cap = {"srt": cap}
        src = self.path(cap.get("srt", ""))
        if not os.path.exists(src):
            self.err("captions", "file not found: %s" % src)
            return base
        with open(src, encoding="utf-8", errors="replace") as f:
            cues = [c for c in parse_srt(f.read()) if c[0] < self.total]
        if not cues:
            self.notes.append("captions: no cues inside the video's length")
            return base
        W, H, F = self.W, self.H, self.fps
        px = int(min(W, H) * float(cap.get("size", 0.05)))
        fill = color(cap.get("color"), "#ffffff")
        box = cap.get("box", "#000000a0")
        box = color(box, "#000000a0") if box not in (False, None, True) else ("#000000a0" if box is True else None)
        margin = int(H * float(cap.get("margin", 0.07)))
        pos = cap.get("pos", "bottom")
        if self.text_mode == "magick" and self.font:
            # one full-frame transparent PNG per cue, joined into a single stream with the concat demuxer
            blank = os.path.join(self.work, "cap-blank.png")
            tools.run(tools.magick_cmd() + ["-size", "%dx%d" % (W, H), "xc:none", "PNG32:" + blank])
            lines, t = [], 0.0
            for n, (a, b, text) in enumerate(cues):
                b = min(b, self.total)
                if a > t + 0.001:
                    lines.append("file '%s'\nduration %.3f\n" % (os.path.basename(blank), a - t))
                png = self.text_png(text, px, fill, box, int(W * 0.9), "caption %d" % (n + 1))
                frame = os.path.join(self.work, "cap%04d.png" % n)
                grav = "north" if pos == "top" else "south"
                tools.run(tools.magick_cmd() + ["-size", "%dx%d" % (W, H), "xc:none", png, "-gravity", grav,
                                                "-geometry", "+0+%d" % margin, "-composite", "PNG32:" + frame])
                lines.append("file '%s'\nduration %.3f\n" % (os.path.basename(frame), b - max(a, t)))
                t = b
            if t < self.total:
                lines.append("file '%s'\nduration %.3f\n" % (os.path.basename(blank), self.total - t))
            lines.append("file '%s'\n" % os.path.basename(blank))
            listing = os.path.join(self.work, "captions.txt")
            with open(listing, "w") as f:
                f.write("".join(lines))
            k = self.add_input(["-f", "concat", "-safe", "0", "-i", listing])
            self.chain("[%d:v]fps=%g,format=rgba,setpts=PTS-STARTPTS[caps]" % (k, F))
            self.chain("[%s][caps]overlay=0:0:eof_action=pass:format=auto,format=yuv420p[capv]" % base)
            return "capv"
        cur = base
        for n, (a, b, text) in enumerate(cues):
            dt = self.drawtext(text, px, fill, box, "t" if pos == "top" else "b", margin, "caption %d" % (n + 1),
                               "between(t,%g,%g)" % (a, b), lift=False)
            if not dt:
                return cur
            self.chain("[%s]%s[cap%d]" % (cur, dt, n))
            cur = "cap%d" % n
        return cur

    def final_video(self, v):
        out_ext = os.path.splitext(self.spec.get("_out", ""))[1].lower()
        chain = "[%s]" % v
        if self.preview:
            chain += "scale=%s," % ("-2:480" if self.W >= self.H else "480:-2")
        if out_ext == ".gif":
            gw = min(self.W if not self.preview else 480, int(self.spec.get("gif_width", 640)))
            gfps = min(self.fps, float(self.spec.get("gif_fps", 15)))
            chain += ("fps=%g,scale=%d:-2:flags=lanczos,split[g1][g2];[g1]palettegen=stats_mode=diff[gp];"
                      "[g2][gp]paletteuse=dither=bayer:bayer_scale=4[vout]" % (gfps, gw))
        else:
            chain += "format=yuv420p[vout]"
        self.chain(chain)

    def final_audio(self, a, music, normalize):
        T = self.total
        cur = a
        if music.get("music"):
            src = self.path(music["music"])
            info = self.probe(src, "audio.music", need_video=False)
            if not info or not info["audio"]:
                if info:
                    self.err("audio.music", "%s has no audio" % src)
                return
            start = tools.parse_time(music.get("start", 0))
            loop = music.get("loop", True)
            k = self.add_input((["-stream_loop", "-1"] if loop else []) + ["-ss", "%.3f" % start] + tools.safe_input(src))
            vol = float(music.get("volume", 0.3 if self.has_clip_audio else 1.0))
            fi, fo = float(music.get("fade_in", 1.0)), float(music.get("fade_out", 2.0))
            chain = "[%d:a]%s,volume=%g,apad,atrim=duration=%g,asetpts=PTS-STARTPTS" % (k, AUDIO, vol, T)
            if fi > 0:
                chain += ",afade=t=in:d=%g" % fi
            if fo > 0:
                chain += ",afade=t=out:st=%g:d=%g" % (max(0, T - fo), fo)
            self.chain(chain + "[mus]")
            if self.has_clip_audio:
                if music.get("duck", True):
                    self.chain("[%s]asplit=2[sp][sc]" % cur)
                    self.chain("[mus][sc]sidechaincompress=threshold=0.015:ratio=8:attack=20:release=400[duck]")
                    self.chain("[sp][duck]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[mix]")
                else:
                    self.chain("[%s][mus]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[mix]" % cur)
                cur = "mix"
            else:
                self.chain("[%s]anullsink" % cur)
                cur = "mus"
        chain = "[%s]" % cur
        if normalize:
            chain += "loudnorm=I=-16:TP=-1.5:LRA=11,"
        self.chain(chain + "aresample=48000,%s[aout]" % AUDIO)


def known_transitions():
    """xfade transition names this ffmpeg supports."""
    p = tools.run(tools.ffmpeg_cmd() + ["-h", "filter=xfade"], check=False)
    names, inside = set(), False
    for line in (p.stdout or "").splitlines():
        if re.match(r"^\s+transition\s+<int>", line):
            inside = True
            continue
        if inside:
            m = re.match(r"^\s{5,}(\w+)\s+-?\d+\s", line)
            if m:
                names.add(m.group(1))
            elif line.strip() and not line.startswith(" " * 5):
                break
            elif re.match(r"^\s{1,4}\w", line):
                break
    names.discard("custom")
    return names or None


def encoder_args(spec, preview, fast, out):
    ext = os.path.splitext(out)[1].lower()
    if ext == ".gif":
        return ["-loop", "0"]
    if ext == ".webm":
        return ["-c:v", "libvpx-vp9", "-crf", "32", "-b:v", "0", "-row-mt", "1", "-c:a", "libopus", "-b:a", "128k"]
    enc = tools.ffmpeg_info().get("encoders", set())
    v = ["-c:v", "libx264", "-preset", "ultrafast" if preview else spec.get("preset", "medium"),
         "-crf", str(30 if preview else spec.get("crf", 20))]
    if fast and not preview:
        if "h264_videotoolbox" in enc:
            v = ["-c:v", "h264_videotoolbox", "-q:v", "65"]
        elif "h264_nvenc" in enc and tools.has_nvidia():
            v = ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "23"]
    return v + ["-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
                "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709"]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("spec", help="edit spec (.json)")
    ap.add_argument("-o", "--out", help="output file (default: the spec's \"out\", or SPEC.mp4)")
    ap.add_argument("--preview", action="store_true", help="fast low-resolution render (NAME-preview.mp4)")
    ap.add_argument("--print", action="store_true", help="print the ffmpeg command and filter graph; render nothing")
    ap.add_argument("--sheet", action="store_true", help="make a contact sheet of the result")
    ap.add_argument("--fast", action="store_true", help="use the hardware encoder if there is one (bigger files)")
    ap.add_argument("--progress", help="write ffmpeg progress to this file (for long jobs)")
    ap.add_argument("--keep-work", action="store_true", help="keep the temporary files")
    args = ap.parse_args()

    tools.require("ffmpeg", "video editing")
    try:
        with open(args.spec, encoding="utf-8") as f:
            spec = json.load(f)
    except OSError as e:
        tools.fail("cannot read %s: %s" % (args.spec, e.strerror))
    except ValueError as e:
        tools.fail("%s is not valid JSON: %s" % (args.spec, e))
    if not isinstance(spec, dict):
        tools.fail("the spec must be a JSON object")
    spec_dir = os.path.dirname(os.path.abspath(args.spec))
    out = args.out or (os.path.join(spec_dir, spec["out"]) if spec.get("out") else
                       os.path.splitext(args.spec)[0] + ".mp4")
    if args.preview:
        out = os.path.splitext(out)[0] + "-preview" + (".gif" if out.lower().endswith(".gif") else ".mp4")
    spec["_out"] = out

    ctx = tools.WorkDir("edit-", keep=args.keep_work)
    with ctx as work:
        ctx.keep_on_error = False
        b = Build(spec, spec_dir, work, preview=args.preview, known_transitions=known_transitions())
        try:
            b.build()
        except SpecError as e:
            tools.fail("spec problems in %s:\n  %s" % (args.spec, str(e).strip()))
        inputs = [x for inp in b.inputs for x in inp]
        tools.check_output_path([x for inp in b.inputs for x in inp if os.path.exists(str(x))], out)
        graph = ";".join(b.graph)
        cmd = tools.ffmpeg_cmd() + ["-loglevel", "error"] + inputs + tools.filter_script_args(graph, work) + \
            ["-map", "[vout]"] + (["-map", "[aout]"] if b.has_audio and not out.lower().endswith(".gif") else []) + \
            encoder_args(spec, args.preview, args.fast, out) + \
            ["-r", "%g" % (min(b.fps, float(spec.get("gif_fps", 15))) if out.lower().endswith(".gif") else b.fps),
             "-t", "%.3f" % b.total]
        if args.progress:
            cmd += ["-progress", args.progress, "-nostats"]
        cmd.append(out)

        if args.print:
            print(tools.quote_cmd(cmd))
            print()
            print("filter graph:")
            for c in b.graph:
                print("  " + c)
            return 0

        ctx.keep_on_error = True
        print("rendering %s: %d clips, %s, %dx%d @ %g fps%s" % (
            out, len(b.durations), tools.human_time(b.total), b.W, b.H, b.fps, " (preview)" if args.preview else ""),
            flush=True)
        tools.check_space(os.path.dirname(os.path.abspath(out)), int(b.total * b.W * b.H * b.fps * 0.12 / 8 * 2))
        p = subprocess.run([str(c) for c in cmd], stderr=subprocess.PIPE, universal_newlines=True, errors="replace")
        if p.returncode != 0:
            noise = ("Terminating thread", "Task finished", "Could not open encoder", "Nothing was written",
                     "Error reinitializing", "Conversion failed")
            err = [l for l in (p.stderr or "").strip().splitlines() if not any(n in l for n in noise)]
            tools.fail("ffmpeg failed:\n  " + "\n  ".join(err[:8] or ["(no message)"]) +
                       "\n(run with --print to see the command)")

    # verify
    res = tools.media_info(out)
    rv = res["video"]
    expect_dur = b.total
    problems = []
    if abs(res["duration"] - expect_dur) > 0.15 + 2.0 / b.fps:
        problems.append("duration %s, expected %s" % (tools.human_time(res["duration"]), tools.human_time(expect_dur)))
    if not args.preview and not out.lower().endswith(".gif") and (rv["width"], rv["height"]) != (b.W, b.H):
        problems.append("size %dx%d, expected %dx%d" % (rv["width"], rv["height"], b.W, b.H))
    if b.has_audio and not out.lower().endswith(".gif") and not res["audio"]:
        problems.append("no audio track")
    print("%s: %s, %dx%d, %s, %s" % (out, tools.human_time(res["duration"]), rv["width"], rv["height"],
                                     tools.human_bytes(res["size"]), "with audio" if res["audio"] else "no audio"))
    for i, (st, d) in enumerate(zip(b.starts, b.durations)):
        tr = b.trans[i]
        print("  clip %-2d %s-%s%s" % (i + 1, tools.human_time(st), tools.human_time(st + d),
                                       "  (%s %gs in)" % tr if tr[0] and i else ""))
    for n in b.notes:
        print("note: " + n)
    for pr in problems:
        tools.warn(pr)
    if args.sheet:
        sheet = os.path.splitext(out)[0] + "-sheet.jpg"
        here = os.path.dirname(os.path.abspath(__file__))
        tools.run([sys.executable, os.path.join(here, "contact_sheet.py"), out, "-o", sheet,
                   "-n", str(min(25, max(9, len(b.durations) * 2)))])
        print("contact sheet: " + sheet)
    return 1 if problems else 0


if __name__ == "__main__":
    tools.main_wrapper(main)
