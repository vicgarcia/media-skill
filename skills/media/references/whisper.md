# whisper.cpp: speech to text

[whisper.cpp](https://github.com/ggml-org/whisper.cpp) runs OpenAI's Whisper models locally, as one binary with no Python. `scripts/transcribe.py` wraps it: it converts any video or audio to the 16 kHz mono WAV whisper needs, picks a model for the machine, and writes:

- `NAME.srt`: captions, ready for `video_edit.py` or a video player
- `NAME.txt`: plain text, one segment per line
- `NAME.transcript.json`: segments and words with start/end times, for searching

```bash
python3 scripts/transcribe.py talk.mp4                       # prints a summary, not the transcript
python3 scripts/transcribe.py talk.mp4 --find "pricing"      # where is it said (reuses the transcript)
python3 scripts/transcribe.py talk.mp4 --range 10:00-12:30   # read one part
python3 scripts/transcribe.py talk.mp4 --text                # everything (long recordings: avoid)
python3 scripts/transcribe.py talk.mp4 --lang es             # non-English: say the language, or it is detected
python3 scripts/transcribe.py long.mp4 --progress /tmp/w.txt # long job: run in the background, read the file
```

**Read transcripts in parts.** An hour of speech is tens of thousands of words. Use `--find` to locate a topic and `--range` to read around it, rather than `--text` or reading the `.txt` whole.

The script never overwrites an existing `NAME.srt` or `NAME.txt` it did not write; use `-o OTHER` or `--force`.

## Models

Models are separate downloads in `~/.cache/whisper.cpp/` (`WHISPER_MODELS_DIR` changes the folder; `WHISPER_MODEL=/path/ggml-x.bin` points at one file). **Ask the user before downloading**: they are large.

```bash
python3 scripts/transcribe.py --list-models          # what is downloaded, what this machine should use
python3 scripts/transcribe.py --download small       # from huggingface.co/ggerganov/whisper.cpp
```

| Model | Download | RAM | Speed on a modern 8-core CPU | Quality |
|---|---|---|---|---|
| `tiny`, `tiny.en` | 75 MB | ~0.3 GB | ~30× realtime | Rough; fine for finding a moment |
| `base`, `base.en` | 142 MB | ~0.4 GB | ~15× | Usable for clear speech |
| `small`, `small.en` | 466 MB | ~0.9 GB | ~5× | **Default on CPU** |
| `medium`, `medium.en` | 1.5 GB | ~2 GB | ~1–2× | Good |
| `large-v3-turbo` | 1.6 GB | ~2.5 GB | ~1× on CPU; 10×+ on Apple Silicon or an NVIDIA GPU | Near the best. **Default with a GPU** |
| `large-v3-turbo-q5_0` | 547 MB | ~1 GB | a little faster than turbo | Nearly turbo's quality at a third of the size |

Realtime 5× means a 10-minute recording takes about 2 minutes. The figures are approximate.

`transcribe.py` picks, from the models that are downloaded: `large-v3-turbo` on Apple Silicon or when `nvidia-smi` is present, otherwise `small`. For `--lang en` it prefers an `.en` model of the same size (slightly more accurate for English). `.en` models cannot transcribe other languages. `--model NAME` overrides the choice.

## Hardware

- **Minimum:** an x86-64 CPU with AVX2 (about 2015 or later) or ARM64, 4 cores, 2 GB free RAM. Runs `small` faster than realtime: fine for clips and short videos.
- **Comfortable:** Apple Silicon (Metal is used automatically) or Linux with an NVIDIA GPU (a CUDA build), for `large-v3-turbo` on hour-long recordings.
- **Low end:** a Raspberry Pi 5 manages `tiny` or `base`.
- WSL: CUDA works if the Windows NVIDIA driver is installed; build with CUDA inside WSL.

## Install

macOS: `brew install whisper-cpp`. Debian/Ubuntu/WSL: build it (a few minutes), as in `references/install.md`. The binary is `whisper-cli` (older builds called it `main`; `transcribe.py` also finds `whisper-cpp`).

## Direct use

```bash
ffmpeg -i in.mp4 -ar 16000 -ac 1 -c:a pcm_s16le audio.wav        # whisper reads 16 kHz mono WAV only
whisper-cli -m ~/.cache/whisper.cpp/ggml-small.bin -f audio.wav -l auto -osrt -otxt -of out
whisper-cli ... -ojf            # full JSON: segments and tokens with millisecond offsets
whisper-cli ... -ml 42 -sow     # SRT lines of at most ~42 characters, split on words
whisper-cli ... --prompt "Acme, Kubernetes, Jane Example"   # spell names and jargon right
```

## Limits

- Music, crosstalk and heavy noise lower accuracy; `small` and up handle accents much better than `tiny`/`base`.
- In long silences or music, Whisper can invent text ("Thank you for watching"). Check segments that fall in silence (`silence.py` lists the pauses).
- Word times are from token timings: good to a few tenths of a second, enough for cuts with padding. Add half a second either side of a cut.
- There is no speaker labeling (who said what).
