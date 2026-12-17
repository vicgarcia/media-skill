# media-skill

An agent skill for video, audio, photos and images. The agent can look at a video (contact sheets, scene keyframes, transcripts), edit one from a short JSON spec, shrink it to an upload limit, read text out of slides and scans, and clean private metadata before sharing. Before handing anything over, it checks the result. Works the same in [Claude Code](https://claude.com/claude-code) and [pi](https://pi.dev), on macOS, Debian/Ubuntu and WSL.

It replaces the single-tool `ffmpeg`, `ffprobe`, `magick`, `exiftool`, `tesseract` and `editly` skills from [agent-skills](https://github.com/vicgarcia/agent-skills) with one skill that knows how the tools work together.

## What's in it

- **Scripts** for the jobs that take several steps and are easy to get wrong. They are Python 3.8+ with the standard library only, and call the tools directly.
  - `check.py`: which tools are installed, what each enables, and the install command for anything missing
  - `describe.py`: one summary of any file or folder: streams, duration, rotation, HDR, variable frame rate, capture date, device, GPS
  - `contact_sheet.py`: a labeled grid of frames from a video of any length, sized for the agent to view
  - `keyframes.py`: one frame per scene or slide change, near-duplicates removed
  - `video_edit.py`: renders a JSON edit spec with one ffmpeg command. It covers trims, joins, about 50 transitions, photo slideshows with Ken Burns, title cards, lower thirds, logos, picture-in-picture, burned-in captions, music ducked under speech, vertical reframes, and GIFs. It normalizes mismatched phone, screen and camera clips, and converts HDR to SDR.
  - `fit_size.py`: a two-pass encode to a size limit (25 MB, 100 MB, ...), whose output plays everywhere
  - `transcribe.py`: speech to SRT captions and a searchable transcript with whisper.cpp. Use `--find` to locate where something is said.
  - `silence.py`: finds pauses and writes an edit spec that cuts them out
  - `scrub.py`: strips GPS, device, serial and name tags, turns rotated photos upright, and reads every output back to prove the tags are gone
- **References**, loaded only when needed: ffmpeg, ffprobe, ImageMagick, exiftool, tesseract, whisper.cpp, the edit spec, cross-tool workflows, and install steps.
- **Templates** for `video_edit.py`: slideshow, vertical reframe, highlights reel, captioned talk.
- **No hard requirements.** The skill uses whatever is installed, falls back where it can (for example ffmpeg's drawtext when ImageMagick is missing, or ffmpeg to scrub video when exiftool is missing), and tells you what to install for the rest.

## Examples

An edit from `video_edit.py`: a title card, photos with Ken Burns (one stored rotated by EXIF and turned upright), a phone clip with rotation metadata in a blurred fill, transitions, and music:

![Contact sheet of an edit](examples/edit-sheet.jpg)

Overlays: a logo, a lower third, picture-in-picture with a border, and captions from an SRT:

![Overlays and captions](examples/overlays.jpg)

`keyframes.py` on a slide recording, one frame per slide, ready for OCR. On the right, a landscape clip reframed for vertical with `"fit": "blur"`:

![Keyframes](examples/keyframes.jpg) ![Vertical reframe](examples/vertical.jpg)

## Install the tools

Install what you want to use. Each tool adds capabilities, and `check.py` shows what is enabled.

| Tool | Adds | macOS | Debian / Ubuntu / WSL |
|---|---|---|---|
| ffmpeg (with ffprobe) | All video and audio work | `brew install ffmpeg` | `sudo apt install ffmpeg` |
| ImageMagick 7 | Images, HEIC, titles and captions, sheet labels | `brew install imagemagick` | portable build, below |
| exiftool | Metadata, dates, GPS, privacy scrubs | `brew install exiftool` | `sudo apt install libimage-exiftool-perl` |
| tesseract | OCR | `brew install tesseract` | `sudo apt install tesseract-ocr` |
| poppler | PDF pages to images, PDF text | `brew install poppler` | `sudo apt install poppler-utils` |
| whisper.cpp | Speech to text | `brew install whisper-cpp` | build, below |
| fonts | Text rendering | built in | `sudo apt install fonts-dejavu-core` |

**macOS** (with [Homebrew](https://brew.sh), and Python from `xcode-select --install`):

```bash
brew install ffmpeg imagemagick exiftool tesseract poppler whisper-cpp
```

**Debian / Ubuntu / WSL:**

```bash
sudo apt install ffmpeg libimage-exiftool-perl tesseract-ocr poppler-utils fonts-dejavu-core curl xz-utils
```

apt's `imagemagick` is version 6 on Debian 12 and Ubuntu 24.04. Install ImageMagick 7's portable build from its GitHub release instead. It works on x86-64 and ARM64, and needs no FUSE, so it also works in WSL and containers:

```bash
arch=$(uname -m | sed 's/x86_64/x64/; s/aarch64/arm64/')
url=$(curl -fsSL https://api.github.com/repos/ImageMagick/ImageMagick/releases/latest | grep -o "https://[^\"]*portable-Q16-HDRI-linux-$arch.tar.xz")
curl -fsSL "$url" | sudo tar -xJ -C /opt
sudo ln -sf "$(ls -d /opt/ImageMagick-*-portable-Q16-HDRI-linux-$arch | tail -1)/bin/magick" /usr/local/bin/magick
```

whisper.cpp builds in a few minutes:

```bash
sudo apt install build-essential cmake git
git clone https://github.com/ggml-org/whisper.cpp ~/src/whisper.cpp && cd ~/src/whisper.cpp
cmake -B build && cmake --build build -j --config Release --target whisper-cli   # NVIDIA: add -DGGML_CUDA=1 to the first cmake
sudo cp build/bin/whisper-cli /usr/local/bin/
```

On ARM64, if the build fails with "target specific option mismatch", add `-DGGML_NATIVE=OFF` to the first `cmake`.

**Whisper models** are downloaded separately into `~/.cache/whisper.cpp/`:

```bash
python3 skills/media/scripts/transcribe.py --download small            # 466 MB, for CPUs
python3 skills/media/scripts/transcribe.py --download large-v3-turbo   # 1.6 GB, for Apple Silicon or an NVIDIA GPU
```

| Model | Size | RAM | Speed on an 8-core CPU | Good for |
|---|---|---|---|---|
| tiny | 75 MB | 0.3 GB | ~30× realtime | Finding a moment |
| base | 142 MB | 0.4 GB | ~15× | Clear speech |
| small | 466 MB | 0.9 GB | ~5× | Default on CPU |
| medium | 1.5 GB | 2 GB | ~1–2× | Good accuracy |
| large-v3-turbo | 1.6 GB | 2.5 GB | ~1× (10×+ with a GPU or Apple Silicon) | Near the best; default with a GPU |

The minimum useful machine is a 4-core x86-64 (AVX2) or ARM64 CPU with 2 GB free RAM, running `small`. Apple Silicon or an NVIDIA GPU handles `large-v3-turbo` on hour-long recordings.

**WSL:** keep media in the Linux filesystem (`~/...`), because `/mnt/c` is much slower. CUDA works when the Windows NVIDIA driver is installed.

More detail, including OCR languages: [references/install.md](skills/media/references/install.md).

## Install the skill

```bash
git clone https://github.com/vicgarcia/media-skill.git
cd media-skill
./install.sh all      # or: ./install.sh claude, ./install.sh pi
```

This copies `skills/media` to `~/.claude/skills/media` and/or `~/.pi/agent/skills/media`, replacing any existing copy. It then runs `check.py` to show what is installed. If the older single-tool skills (`ffmpeg`, `magick`, ...) are installed there, it offers to remove them, since they would trigger on the same requests. `CLAUDE_CONFIG_DIR` and `PI_CODING_AGENT_DIR` override the targets. To update, `git pull` and run it again.

## Use

Ask in plain words:

- "What's in this video?"
- "Make a 30-second vertical clip of the part where she explains the setup, with captions"
- "Turn these 40 photos into a slideshow with this song"
- "Get this under 25 MB for Slack"
- "Pull the text out of this screen recording"
- "Strip location data from everything in this folder before I share it"
- "Sort my camera dump into year/month folders"

You can also run the scripts yourself:

```bash
python3 skills/media/scripts/check.py
python3 skills/media/scripts/describe.py ~/Movies/IMG_1234.MOV
python3 skills/media/scripts/contact_sheet.py talk.mp4
python3 skills/media/scripts/video_edit.py skills/media/templates/slideshow.json --preview
python3 skills/media/scripts/fit_size.py clip.mov --size 25MB
python3 skills/media/scripts/transcribe.py talk.mp4 --find "pricing"
python3 skills/media/scripts/scrub.py photos/ -o shared/
```

## Development

`dev/make_fixtures.py` generates synthetic test media: a rotated phone clip, variable frame rate, 10-bit HLG HDR, speech with pauses, photos with EXIF and GPS, slides, and a scanned PDF. `dev/smoke.py` runs every script on that media and checks the outputs. CI runs the smoke test on macOS, Ubuntu 24.04, Debian 12, and an ffmpeg-only machine, with a weekly whisper.cpp job. See [AGENTS.md](AGENTS.md).
