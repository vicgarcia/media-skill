# Installing the tools

Nothing is strictly required: the skill uses what is installed and `scripts/check.py` lists what is missing, with the command for this machine. Never install anything without asking the user first.

| Tool | What it adds | macOS (Homebrew) | Debian / Ubuntu / WSL |
|---|---|---|---|
| ffmpeg + ffprobe | All video and audio work; reading any media file | `brew install ffmpeg` | `sudo apt install ffmpeg` |
| ImageMagick 7 | Images, HEIC, labels on contact sheets, titles and captions | `brew install imagemagick` | portable build, below |
| exiftool | Metadata, capture dates, GPS, privacy scrubs | `brew install exiftool` | `sudo apt install libimage-exiftool-perl` |
| tesseract | OCR | `brew install tesseract` | `sudo apt install tesseract-ocr` |
| poppler | PDF pages to images (`pdftoppm`), PDF text (`pdftotext`) | `brew install poppler` | `sudo apt install poppler-utils` |
| whisper.cpp | Speech to text | `brew install whisper-cpp` | build, below |
| Fonts | Text in titles and captions | built in | `sudo apt install fonts-dejavu-core` |
| Python 3.8+ | Runs the scripts | `xcode-select --install` | preinstalled |

All at once:

```bash
# macOS (Homebrew first, from https://brew.sh)
brew install ffmpeg imagemagick exiftool tesseract poppler whisper-cpp

# Debian / Ubuntu / WSL (then ImageMagick 7 and whisper.cpp below)
sudo apt install ffmpeg libimage-exiftool-perl tesseract-ocr poppler-utils fonts-dejavu-core
```

Minimum versions: ffmpeg 5.1 (Debian 12), ImageMagick 7, tesseract 4 (5 recommended).

## ImageMagick 7 on Debian / Ubuntu / WSL

apt's `imagemagick` is version 6 on Debian 12 and Ubuntu 24.04, and this skill needs 7 (`check.py` treats 6 as missing). ImageMagick publishes portable Linux builds for x86-64 and ARM64 on its GitHub releases. They need no FUSE, so they work in WSL and containers too:

```bash
sudo apt install curl xz-utils
arch=$(uname -m | sed 's/x86_64/x64/; s/aarch64/arm64/')
url=$(curl -fsSL https://api.github.com/repos/ImageMagick/ImageMagick/releases/latest | grep -o "https://[^\"]*portable-Q16-HDRI-linux-$arch.tar.xz")
curl -fsSL "$url" | sudo tar -xJ -C /opt
sudo ln -sf "$(ls -d /opt/ImageMagick-*-portable-Q16-HDRI-linux-$arch | tail -1)/bin/magick" /usr/local/bin/magick
magick -version      # Version: ImageMagick 7.x; the Delegates line should include heic, webp, freetype
```

To update, run the same commands again. The old version stays in `/opt` until you delete it. Having apt's ImageMagick 6 installed as well does no harm; the skill only runs `magick`.

## whisper.cpp on Debian / Ubuntu / WSL

```bash
sudo apt install build-essential cmake git
git clone https://github.com/ggml-org/whisper.cpp ~/src/whisper.cpp && cd ~/src/whisper.cpp
cmake -B build && cmake --build build -j --config Release --target whisper-cli
sudo cp build/bin/whisper-cli /usr/local/bin/
```

- **NVIDIA GPU:** install the CUDA toolkit and add `-DGGML_CUDA=1` to the first `cmake`. In WSL, the Windows NVIDIA driver provides the GPU; install the toolkit inside WSL.
- **ARM64 build errors** ("target specific option mismatch"): add `-DGGML_NATIVE=OFF` to the first `cmake`. Do not use it on x86-64, where it turns off AVX2 and makes transcription several times slower.

Then download a model (ask the user first; sizes are in `references/whisper.md`):

```bash
python3 scripts/transcribe.py --download small            # CPU
python3 scripts/transcribe.py --download large-v3-turbo   # Apple Silicon or NVIDIA GPU
```

## Languages for OCR

tesseract ships with English only. More languages: `brew install tesseract-lang` (all of them), or on Debian/Ubuntu `sudo apt install tesseract-ocr-spa tesseract-ocr-fra ...` (one package per language; `apt search tesseract-ocr-` lists them). `tesseract --list-langs` shows what is installed.

## WSL notes

- Keep media on the Linux filesystem (`~/...`). Files under `/mnt/c` are reached through a slow bridge, and the scripts warn about it.
- Open results from Windows with `explorer.exe .`, or reach the Linux files from Windows at `\\wsl$\<distro>\home\<user>`.
- Nothing in the skill needs a display.

## Checking

```bash
python3 scripts/check.py
```

prints each tool's version and what it enables (for example "drawtext no", "HDR tone-map full", "HEIC, WebP", the downloaded whisper models), and the install commands for anything missing.
