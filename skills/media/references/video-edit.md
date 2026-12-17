# video_edit.py: edits from a JSON spec

`scripts/video_edit.py` turns a JSON edit spec into one ffmpeg command: clips are trimmed, normalized to one size and frame rate, joined with cuts or transitions, overlaid, captioned, and mixed with music. It needs ffmpeg 5.1+. Text (titles, overlays, captions) is drawn with ImageMagick 7; without it, ffmpeg's `drawtext` is used when the build has it (Homebrew's does not), otherwise text is skipped with a note.

```bash
python3 scripts/video_edit.py edit.json --preview   # fast 480p render: check timing and order first
python3 scripts/video_edit.py edit.json             # full render; prints the timeline and checks the output
python3 scripts/video_edit.py edit.json --sheet     # also writes NAME-sheet.jpg: look at it before handing over
python3 scripts/video_edit.py edit.json --print     # the ffmpeg command and filter graph, nothing rendered
```

Other flags: `-o OUT` (overrides `"out"`), `--fast` (hardware encoder: VideoToolbox on macOS, NVENC with an NVIDIA GPU; bigger files), `--progress FILE` (for long renders: run in the background and read the file), `--keep-work` (keep the temporary PNGs and graph for debugging).

Paths in the spec are relative to the spec file. The script checks the whole spec before rendering and reports every problem at once, by clip number (a missing file, `out` past the end of a clip, an unknown transition, a misspelled key). Copy a template from `templates/` rather than starting from nothing.

## A complete spec

```json
{
  "size": "vertical",
  "fps": 30,
  "fit": "blur",
  "transition": {"type": "fade", "duration": 0.5},
  "clips": [
    {"title": "Summer 2026", "subtitle": "A weekend at the lake", "duration": 3, "background": "#16324f"},
    {"video": "beach.mp4", "in": 12.5, "out": 18},
    {"image": "IMG_0042.jpg", "duration": 4, "kenburns": "in", "transition": "slideleft"},
    {"video": "drone.mp4", "in": "1:02", "out": "1:10", "fit": "cover", "focus": 0.3,
     "overlays": [{"text": "Lake Tahoe", "pos": "bl", "from": 1, "to": 5}]},
    {"color": "#000000", "duration": 1}
  ],
  "overlays": [{"image": "logo.png", "pos": "tr", "width": 0.15, "opacity": 0.8}],
  "captions": {"srt": "speech.srt"},
  "audio": {"music": "song.m4a", "volume": 0.3, "duck": true, "fade_out": 2},
  "normalize": true,
  "out": "summer.mp4"
}
```

## Top level

| Key | Default | Meaning |
|---|---|---|
| `clips` | required | The timeline, in order. |
| `size` | first clip's shape, max 1920 | `[w, h]`, `"1080x1920"`, or `landscape` (1920x1080), `vertical`/`portrait` (1080x1920), `square` (1080x1080), `720p`, `4k`. |
| `fps` | 30 | Output frame rate. Every clip is converted to it (fixes variable-frame-rate phone video). |
| `fit` | `contain` | How a clip of another shape fills the frame: `contain` (whole picture, bars in `background`), `cover` (fill and crop), `blur` (whole picture over a blurred, zoomed copy of itself; best for vertical from landscape). |
| `focus` | 0.5 | For `cover`: where to crop. A number is the horizontal position (0 left, 1 right); `[x, y]` sets both. |
| `background` | `#000000` | Bar color for `contain`. |
| `transition` | none (cuts) | Default transition between clips: a name or `{"type": "fade", "duration": 0.5}`. |
| `overlays` | none | Overlays over the whole video; times are on the output timeline. |
| `captions` | none | `{"srt": "file.srt"}` burns in captions (see below). A bare string is the SRT path. |
| `audio` | none | Music bed (see below). |
| `normalize` | false | Loudness-normalize the final mix to -16 LUFS (EBU R128), good for social and web. |
| `out` | `SPEC.mp4` | Output path. `.mp4`/`.mov` (H.264 + AAC), `.webm` (VP9 + Opus), or `.gif`. |
| `font` | found automatically | A `.ttf`/`.ttc` for all text. `MEDIA_FONT` also sets it. |
| `crf`, `preset` | 20, `medium` | x264 quality (lower is better, 18–28) and speed. |
| `gif_width`, `gif_fps` | 640, 15 | GIF output only. |

## Clips

Each clip has exactly one of `video`, `image`, `title`, or `color`. Any clip can also take `transition` (the transition **into** this clip; ignored on the first), `overlays`, `fit`, `focus`, and `background`.

| Kind | Keys |
|---|---|
| `video` | `in`, `out` (seconds or `m:ss`; default the whole file), or `duration` instead of `out`. `mute: true` drops its sound; `volume` (1.0) scales it. HDR clips are converted to SDR; rotation metadata is applied. |
| `image` | `duration` (4). `kenburns`: `in`, `out` (zoom), `left`, `right`, `up`, `down` (pan), or `true` (= `in`). Photos are turned upright from EXIF orientation; HEIC works when ImageMagick has the heic delegate. |
| `title` | `title`, `subtitle`, `duration` (3), `background` (`#111111`), `color` (text, `#ffffff`), `size` (title height as a fraction of the frame's short side, 0.09). Long titles wrap. |
| `color` | `color`, `duration` (3). A plain card: a pause, or a fade to black at the end. |

A clip must be at least as long as its incoming plus outgoing transitions.

## Transitions

`fade` and `dissolve` suit most edits; `fadeblack`/`fadewhite` dip through a color; `wipeleft`, `slideleft`, `smoothleft`, `circleopen`, `radial`, `pixelize`, `zoomin` and about 50 more are available (ffmpeg's `xfade`; the exact list depends on the ffmpeg version, and an unknown name prints the ones this build has). `"cut"` (or `false`) forces a hard cut. Audio crossfades with the picture.

## Overlays

On a clip, times are seconds from the clip's start; at the top level, seconds on the output. `from` defaults to 0 and `to` to the end.

| Kind | Keys |
|---|---|
| `{"image": "logo.png"}` | `pos` (`br`), `width` (fraction of the frame width, 0.15), `opacity` (1), `margin` (0.04), `fade` (0.3 s in and out). PNG transparency is kept. |
| `{"text": "Lake Tahoe"}` | `pos` (`bl`), `size` (0.045 of the short side), `color` (`#ffffff`), `box` (`#000000a0` behind the text; `false` for a drop shadow instead), `fade`. A lower third. |
| `{"video": "cam.mp4"}` | Picture-in-picture: `in` (start within that file), `pos` (`tr`), `width` (0.3), `border` (pixels, 0), `border_color`. Its sound is not used. |

`pos` is `tl`, `t`, `tr`, `l`, `c`, `r`, `bl`, `b`, `br` (or `top-left`, `center`, `bottom-right`, ...), or `[x, y]` fractions of the free space. When the spec has bottom captions, bottom overlays are lifted above them automatically.

## Captions

```json
"captions": {"srt": "talk.srt", "size": 0.05, "pos": "bottom", "color": "#ffffff", "box": "#000000a0", "margin": 0.07}
```

Times in the SRT are on the output timeline. `transcribe.py` writes an SRT from speech; when the edit cuts or reorders the source, transcribe the rendered video (or a draft render) instead, so the times match. Long lines wrap to 90% of the width.

## Audio

```json
"audio": {"music": "song.m4a", "volume": 0.3, "start": 12, "loop": true, "fade_in": 1, "fade_out": 2, "duck": true}
```

- `volume` defaults to 0.3 when clips have sound and 1.0 for a silent slideshow.
- `start` skips into the song; `loop` (default true) repeats a short track to fill the video.
- `duck` (default true) lowers the music automatically while clips have sound (sidechain compression), so speech stays clear.
- Clips without sound (photos, titles, `mute`) contribute silence; a video with no audio at all and no music renders without an audio track.

## Recipes

- **Slideshow with music:** `image` clips with `kenburns`, a `title` first, a `color` black card last, `transition` fade 0.6–1.0, `audio.music`. Template: `templates/slideshow.json`.
- **Reframe landscape for vertical social:** one `video` clip, `"size": "vertical"`, `"fit": "blur"` (keeps everything) or `"cover"` with `focus` on the subject. Template: `templates/vertical-reframe.json`.
- **Highlights reel:** several `video` clips with `in`/`out`, short fades, a logo in top-level `overlays`, music with `duck`. Template: `templates/highlights.json`.
- **Captioned talking head:** `transcribe.py talk.mp4` (writes `talk.srt`), then one `video` clip with `captions` and `normalize`. Template: `templates/captions.json`.
- **Cut out pauses:** `silence.py talk.mp4 --spec tight.json` writes a spec of the speech ranges; render it, then transcribe the result for captions.
- **Cut to a moment:** `transcribe.py talk.mp4 --find "pricing"` gives the time range; put it in a clip's `in`/`out` with a second or two of padding.

## Checking the result

The script prints each clip's place on the output timeline and fails if the output's duration, size or audio do not match the spec. Then look: `--sheet`, or `contact_sheet.py OUT --at 12.5` for the moments that matter (a transition, a caption, an overlay). Problems that only show visually: a `cover` crop cutting off a face (move `focus`, or use `blur`), text too small on a phone (raise `size`), a lower third over something important (change `pos`).
