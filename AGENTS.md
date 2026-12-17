# media-skill

An agent skill for video, audio and images, installed by copying `skills/media/` into Claude Code's or pi's skills directory (`install.sh`). There is no plugin or package manifest. The same files must work unchanged in both harnesses, on macOS, Debian/Ubuntu and WSL.

## Layout

```
skills/media/
├── SKILL.md          # short router: check.py first, rules, job → script/reference table, fallbacks
├── references/       # loaded on demand: one per tool (ffprobe, magick, exiftool, tesseract, whisper);
│                     # ffmpeg split into core, edit, audio and frames;
│                     # video-edit (the spec format), workflows (cross-tool jobs), install
├── templates/        # video_edit.py specs: slideshow, vertical-reframe, highlights, captions
└── scripts/          # python 3.8+, standard library only
    ├── tools.py      # shared: finds tools and versions, platform, install hints, ffprobe, run(), SDR filter
    └── check.py describe.py contact_sheet.py keyframes.py video_edit.py fit_size.py transcribe.py silence.py scrub.py
dev/
├── make_fixtures.py  # synthetic test media (never commit real media)
├── smoke.py          # runs every script on the fixtures; skips what the machine lacks
├── specs/            # edit specs the smoke test renders
├── make_examples.py  # renders examples/ for the README
└── docker/           # Debian 12 and Ubuntu 24.04 images for testing Linux locally
tests/                # unittest: logic that needs no tools (timeline maths, parsing, planning)
examples/             # README gallery, from make_examples.py
install.sh            # all | claude | pi
```

## Rules

- **No hard requirements.** Every script checks for the tools it needs through `tools.require()` / `tools.have()`, falls back where a fallback exists, and otherwise fails with one line naming the tool and its install command for this OS (`tools.install_hint`). Keep `check.py`, `install.md`, the README table and `tools.TOOLS` in agreement.
- **ImageMagick means version 7** (`magick`). Never call `convert`; `tools.magick_info()` treats 6 as missing. Always pass `-font` with a file path for any text: Homebrew's build has no default font.
- **Portability.** Write paths in SKILL.md and the references relative to the skill directory, never `${CLAUDE_SKILL_DIR}`. Keep `description` under 1024 characters. No Windows-native support: do not add Git Bash notes.
- **Scripts:** Python 3.8+ (Debian 12 has 3.11, macOS CLT 3.9; CI checks 3.8 syntax), standard library only. Run tools with argument lists through `tools.run`, never a shell. Each script puts its directory on `sys.path` and imports `tools`. Never name a script after a stdlib module (`inspect.py` would shadow `inspect`). Errors go through `tools.fail` as one readable line; no tracebacks for user mistakes.
- **Scripts never overwrite their inputs** (`tools.check_output_path`), print summaries rather than dumps, keep images for the agent within 1500px (`tools.MAX_PREVIEW`), and take `--progress FILE` when they can run long.
- **ffmpeg 5.1 is the floor** (Debian 12). Check filters before using newer ones (`tools.has_filter`); `zscale` is missing from Homebrew's build, `drawtext` and `subtitles` too.
- **video_edit.py:** expressions inside single quotes in the filter graph must not escape commas (ffmpeg keeps the backslash). Every clip stream ends `settb=AVTB` so `xfade` and `concat` agree. Every labeled sub-graph needs a per-clip label (`fb%d`). New spec keys go in `SPEC_KEYS`/`CLIP_KEYS` and `references/video-edit.md`.
- **Everything is tested by running it.** A new recipe in a reference is run on macOS and Linux first (`dev/docker/`). A new script feature gets a smoke test, and pure logic gets a unit test. Look at rendered output, not just exit codes.
- **Fixtures are synthetic.** Test media comes from ffmpeg test sources, ImageMagick drawings and text-to-speech. Never commit the owner's real photos, video or audio.

## Checks

```bash
python3 -m unittest discover tests
python3 dev/smoke.py                                       # this machine
docker build -t media-skill-debian12 -f dev/docker/debian12.Dockerfile dev/docker
docker run --rm -v "$PWD":/repo:ro media-skill-debian12 python3 /repo/dev/smoke.py --expect-missing magick
docker build -t media-skill-ubuntu24 -f dev/docker/ubuntu24.Dockerfile dev/docker
docker run --rm -v "$PWD":/repo:ro media-skill-ubuntu24 python3 /repo/dev/smoke.py
CLAUDE_CONFIG_DIR=/tmp/c PI_CODING_AGENT_DIR=/tmp/p ./install.sh all </dev/null
```

After changing anything that shows in `examples/`, run `python3 dev/make_examples.py` and look at the images.

## Commits

- One logical change per commit. The message is a single line: lowercase, imperative, terse, no trailing period, no body.
- Never credit a coding agent, model, or harness: no `Co-Authored-By`, no "Generated with".
- Don't commit or push unless asked.
