#!/usr/bin/env python3
"""Speech to text with whisper.cpp: SRT captions plus JSON with segment and word timestamps.

    python3 scripts/transcribe.py VIDEO_OR_AUDIO   # NAME.srt, NAME.txt, NAME.transcript.json here
    python3 scripts/transcribe.py talk.mp4 --find "pricing"    # where is it said? (reuses the transcript)
    python3 scripts/transcribe.py talk.transcript.json --range 1:00-2:30   # read part of it
    python3 scripts/transcribe.py --list-models
    python3 scripts/transcribe.py --download small             # ask the user first: 466 MB download

The model is chosen for the machine: large-v3-turbo on Apple Silicon or with
an NVIDIA GPU, small otherwise, from those downloaded to ~/.cache/whisper.cpp
(override with WHISPER_MODELS_DIR, or WHISPER_MODEL for one file). Prints a
short summary, not the transcript: use --find, --range or --text to read it.
"""

import argparse
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tools  # noqa: E402

MODEL_SIZES = {
    "tiny": "75 MB", "tiny.en": "75 MB", "base": "142 MB", "base.en": "142 MB",
    "small": "466 MB", "small.en": "466 MB", "medium": "1.5 GB", "medium.en": "1.5 GB",
    "large-v3": "2.9 GB", "large-v3-turbo": "1.6 GB", "large-v3-turbo-q5_0": "547 MB",
    "large-v3-turbo-q8_0": "874 MB",
}
MODEL_URL = "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-%s.bin"
GPU_ORDER = ["large-v3-turbo", "large-v3-turbo-q8_0", "large-v3-turbo-q5_0", "large-v3", "medium", "medium.en",
             "small", "small.en", "base", "base.en", "tiny", "tiny.en"]
CPU_ORDER = ["small", "small.en", "large-v3-turbo-q5_0", "base", "base.en", "medium", "medium.en",
             "large-v3-turbo", "large-v3-turbo-q8_0", "large-v3", "tiny", "tiny.en"]


def has_gpu():
    p = tools.platform_info()
    return (p["os"] == "macos" and p["arch"] == "arm64") or tools.has_nvidia()


def pick_model(requested, lang, available):
    """Return (name, path) of the model to use."""
    if requested:
        if os.path.isfile(requested):
            return os.path.basename(requested), requested
        if requested in available:
            name = requested
        else:
            tools.fail("model %s is not downloaded; run: transcribe.py --download %s%s" % (
                requested, requested, " (%s)" % MODEL_SIZES[requested] if requested in MODEL_SIZES else ""))
    else:
        if not available:
            suggestion = "large-v3-turbo" if has_gpu() else "small"
            tools.fail("no whisper model downloaded yet. Ask the user, then run: transcribe.py --download %s (%s)"
                       % (suggestion, MODEL_SIZES[suggestion]))
        order = GPU_ORDER if has_gpu() else CPU_ORDER
        usable = [m for m in order if m in available and not (m.endswith(".en") and lang not in ("en", "auto"))]
        others = sorted(m for m in available if m not in order)
        candidates = usable + others
        if lang == "en":  # .en models are a little better for English-only speech
            for i, m in enumerate(candidates):
                if m + ".en" in available and m + ".en" not in candidates[:i]:
                    candidates[i] = m + ".en"
                    break
        if not candidates:
            tools.fail("only English (.en) models are downloaded; download a multilingual one, e.g. --download small")
        name = candidates[0]
    if name.endswith(".en") and lang not in ("en", "auto"):
        tools.fail("model %s is English-only; use a multilingual model for --lang %s" % (name, lang))
    return name, available.get(name, name)


def download(name):
    import urllib.request
    if name not in MODEL_SIZES:
        tools.fail("unknown model %s; choose one of: %s" % (name, ", ".join(MODEL_SIZES)))
    d = tools.whisper_model_dir()
    os.makedirs(d, exist_ok=True)
    dest = os.path.join(d, "ggml-%s.bin" % name)
    if os.path.exists(dest):
        print("%s is already downloaded: %s" % (name, dest))
        return 0
    part = dest + ".part"
    print("downloading %s (%s) to %s" % (name, MODEL_SIZES[name], dest))
    req = urllib.request.Request(MODEL_URL % name, headers={"User-Agent": "media-skill"})
    last = 0.0
    try:
        with urllib.request.urlopen(req, timeout=60) as r, open(part, "wb") as f:
            total = int(r.headers.get("Content-Length") or 0)
            done = 0
            while True:
                chunk = r.read(1 << 20)
                if not chunk:
                    break
                f.write(chunk)
                done += len(chunk)
                if time.time() - last > 5:
                    last = time.time()
                    pct = " (%d%%)" % (done * 100 // total) if total else ""
                    print("  %s%s" % (tools.human_bytes(done), pct), flush=True)
    except Exception as e:  # network errors come in many types
        if os.path.exists(part):
            os.remove(part)
        tools.fail("download failed: %s" % e)
    os.replace(part, dest)
    print("done: %s" % dest)
    return 0


def tokens_to_words(segments_raw):
    """Merge whisper.cpp subword tokens into words with millisecond offsets."""
    words = []
    for seg in segments_raw:
        for tok in seg.get("tokens", []):
            text = tok.get("text", "")
            if not text or text.startswith(("[_", "<|")) or re.match(r"^\[.*\]$", text.strip()):
                continue
            off = tok.get("offsets", {})
            start, end = off.get("from", 0) / 1000.0, off.get("to", 0) / 1000.0
            if words and not text.startswith(" ") and not re.match(r"^[\"'(\[]", text):
                words[-1]["word"] += text
                words[-1]["end"] = max(words[-1]["end"], end)
            else:
                words.append({"start": round(start, 2), "end": round(end, 2), "word": text.strip()})
    for w in words:
        w["end"] = round(w["end"], 2)
    return [w for w in words if w["word"]]


def parse_whisper_json(data):
    segs = []
    raw = data.get("transcription", [])
    for s in raw:
        off = s.get("offsets", {})
        text = s.get("text", "").strip()
        if text:
            segs.append({"start": round(off.get("from", 0) / 1000.0, 2),
                         "end": round(off.get("to", 0) / 1000.0, 2), "text": text})
    return segs, tokens_to_words(raw), data.get("result", {}).get("language", "")


def srt_time(t):
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return "%02d:%02d:%02d,%03d" % (h, m, s, ms)


def write_srt(segments, path):
    with open(path, "w", encoding="utf-8") as f:
        for i, s in enumerate(segments, 1):
            f.write("%d\n%s --> %s\n%s\n\n" % (i, srt_time(s["start"]), srt_time(s["end"]), s["text"]))


def norm(text):
    return re.sub(r"[^\w']+", " ", text.lower()).strip()


def find(transcript, phrase, context=6):
    """Matches of phrase in the words (or segments), as (start, end, snippet)."""
    target = norm(phrase).split()
    if not target:
        return []
    hits = []
    words = transcript.get("words") or []
    if words:
        normed = [norm(w["word"]) for w in words]
        for i in range(len(words) - len(target) + 1):
            window = normed[i:i + len(target)]
            if all(window[j] == target[j] or (j == len(target) - 1 and window[j].startswith(target[j]))
                   for j in range(len(target))):
                a, b = max(0, i - context), min(len(words), i + len(target) + context)
                snippet = " ".join(w["word"] for w in words[a:b])
                hits.append((words[i]["start"], words[i + len(target) - 1]["end"], snippet))
    else:
        for s in transcript["segments"]:
            if " ".join(target) in norm(s["text"]):
                hits.append((s["start"], s["end"], s["text"]))
    return hits


def parse_range(text):
    a, _, b = text.partition("-")
    return tools.parse_time(a) if a else 0.0, tools.parse_time(b) if b else float("inf")


def transcribe(media, base, model_name, model_path, lang, progress, threads):
    w = tools.require("whisper", "transcription")
    tools.require("ffmpeg", "reading audio for transcription")
    info = tools.media_info(media)
    if not info["audio"]:
        tools.fail("%s has no audio track" % media)
    with tools.WorkDir("whisper-") as work:
        wav = os.path.join(work, "audio.wav")
        tools.run(tools.ffmpeg_cmd() + ["-loglevel", "error"] + tools.safe_input(media) +
                  ["-map", "0:a:0", "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", wav])
        outbase = os.path.join(work, "out")
        cmd = [w["path"], "-m", model_path, "-f", wav, "-l", lang, "-ojf", "-of", outbase,
               "-t", str(threads)]
        if progress:
            cmd.append("-pp")
            with open(progress, "w") as pf:
                import subprocess
                p = subprocess.run(cmd, stdout=pf, stderr=subprocess.STDOUT)
            if p.returncode != 0:
                tools.fail("whisper failed; see " + progress)
        else:
            cmd.append("-np")
            tools.run(cmd)
        with open(outbase + ".json", encoding="utf-8", errors="replace") as f:
            data = json.load(f)
    segments, words, detected = parse_whisper_json(data)
    transcript = {"source": os.path.abspath(media), "source_size": info["size"], "model": model_name,
                  "language": detected or lang, "duration": round(info["duration"], 2),
                  "segments": segments, "words": words}
    with open(base + ".transcript.json", "w", encoding="utf-8") as f:
        json.dump(transcript, f, indent=1, ensure_ascii=False)
    write_srt(segments, base + ".srt")
    with open(base + ".txt", "w", encoding="utf-8") as f:
        f.write("\n".join(s["text"] for s in segments) + "\n")
    return transcript


def load_existing(path, media):
    try:
        with open(path, encoding="utf-8") as f:
            t = json.load(f)
    except (OSError, ValueError):
        return None
    if media is None:
        return t
    if t.get("source") == os.path.abspath(media) and t.get("source_size") == os.path.getsize(media):
        return t
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input", nargs="?", help="video or audio file, or a .transcript.json from this script")
    ap.add_argument("-o", "--out", help="output base name (default: input name in the current directory)")
    ap.add_argument("--model", help="model name (see --list-models) or a ggml .bin path")
    ap.add_argument("--lang", default="auto", help="spoken language code, e.g. en, es (default: detect)")
    ap.add_argument("--find", help="print where this word or phrase is said")
    ap.add_argument("--range", help="print the transcript between two times, e.g. 1:00-2:30")
    ap.add_argument("--text", action="store_true", help="print the whole transcript")
    ap.add_argument("--force", action="store_true",
                    help="transcribe again, overwriting NAME.srt/.txt/.transcript.json")
    ap.add_argument("--progress", help="write whisper progress to this file (for long jobs)")
    ap.add_argument("--threads", type=int, default=min(8, os.cpu_count() or 4))
    ap.add_argument("--list-models", action="store_true", help="show downloaded and available models")
    ap.add_argument("--download", metavar="MODEL", help="download a model (ask the user first)")
    args = ap.parse_args()

    if args.download:
        return download(args.download)
    if args.list_models:
        have = tools.whisper_models()
        print("model folder: " + tools.whisper_model_dir())
        for name, size in MODEL_SIZES.items():
            print("  %-22s %8s  %s" % (name, size, "downloaded" if name in have else ""))
        print("this machine: " + ("GPU (Metal or CUDA): large-v3-turbo recommended" if has_gpu()
                                  else "CPU only: small recommended"))
        return 0
    if not args.input:
        ap.error("give a video or audio file")

    if args.input.lower().endswith(".json"):
        transcript = load_existing(args.input, None)
        if not transcript or "segments" not in transcript:
            tools.fail("%s is not a transcript made by this script" % args.input)
        made = False
    else:
        base = args.out or os.path.splitext(os.path.basename(args.input))[0]
        base = re.sub(r"\.(transcript\.json|json|srt|txt)$", "", base)
        tools.check_output_path([args.input], base + ".srt")
        transcript = None if args.force else load_existing(base + ".transcript.json", args.input)
        if transcript is None and not args.force:
            ours = os.path.exists(base + ".transcript.json")
            clash = [base + ext for ext in (".srt", ".txt") if os.path.exists(base + ext)]
            if clash and not ours:
                tools.fail("%s already exist%s; use -o to pick another name, or --force to overwrite" % (
                    " and ".join(clash), "s" if len(clash) == 1 else ""))
        made = transcript is None
        if made:
            tools.warn_slow_path(args.input)
            name, path = pick_model(args.model, args.lang, tools.whisper_models())
            print("transcribing %s with %s%s..." % (args.input, name, " (GPU)" if has_gpu() else ""), flush=True)
            t0 = time.time()
            transcript = transcribe(args.input, base, name, path, args.lang, args.progress, args.threads)
            took = time.time() - t0
            speed = transcript["duration"] / took if took else 0
            print("%s.srt, %s.txt, %s.transcript.json: %d segments, %s, language %s, %.0fx realtime" % (
                base, base, base, len(transcript["segments"]), tools.human_time(transcript["duration"]),
                transcript["language"] or "?", speed))
            if not transcript["segments"]:
                print("no speech found")

    segs = transcript["segments"]
    if args.find:
        hits = find(transcript, args.find)
        print('%d match%s for "%s"' % (len(hits), "" if len(hits) == 1 else "es", args.find))
        for a, b, snippet in hits[:50]:
            print("  %s-%s  …%s…" % (tools.human_time(a), tools.human_time(b), snippet))
    elif args.range:
        lo, hi = parse_range(args.range)
        for s in segs:
            if s["end"] >= lo and s["start"] <= hi:
                print("[%s] %s" % (tools.human_time(s["start"]), s["text"]))
    elif args.text:
        for s in segs:
            print("[%s] %s" % (tools.human_time(s["start"]), s["text"]))
    elif made and segs:
        preview = " ".join(s["text"] for s in segs)
        print("starts: " + (preview[:240] + "…" if len(preview) > 240 else preview))
    elif not made:
        print("%s: %d segments, %s, model %s (use --find, --range or --text to read it)" % (
            args.input, len(segs), tools.human_time(transcript.get("duration", 0)), transcript.get("model", "?")))
    return 0


if __name__ == "__main__":
    tools.main_wrapper(main)
