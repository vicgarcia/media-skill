# ffmpeg

ffmpeg is a universal multimedia processor. It reads one or more inputs, optionally decodes, filters, and re-encodes streams, and writes to one or more outputs.

```bash
ffmpeg [global options] [input options] -i INPUT [output options] OUTPUT
```

Options before `-i` apply to that input; options after the last `-i` and before the output path apply to the output. **Order matters.**

For the common multi-step jobs, use the skill's scripts instead of hand-written commands: `describe.py` (what is in a file), `contact_sheet.py` (see a video), `keyframes.py` (one frame per scene change), `fit_size.py` (hit a file size), `video_edit.py` (edits from a JSON spec), `silence.py` (find and cut pauses), `scrub.py` (strip metadata). This reference covers encoding, containers, streams, metadata and long jobs. For other jobs:

- `references/ffmpeg-edit.md`: trim, cut, scale, crop, rotate, speed, overlays, fades, concat, subtitles, GIF, images to video
- `references/ffmpeg-audio.md`: audio codecs, loudness, analysis, mixing, waveforms
- `references/ffmpeg-frames.md`: single frames, frame sets, scene changes, contact sheets

Baseline flags for every agent-run command:

```bash
ffmpeg -y -nostdin -hide_banner -loglevel error ...
```

- `-y` — overwrite outputs without prompting (otherwise ffmpeg hangs if the output exists).
- `-nostdin` — never read the keyboard. Prevents hangs, and stops ffmpeg from swallowing stdin inside `while read` loops.
- `-hide_banner -loglevel error` — keep output small. Use `-loglevel warning` while debugging, or add `-stats` for a single updating progress line.

Discover build capabilities before assuming a codec or filter exists: `ffmpeg -encoders`, `-decoders`, `-filters`, `-muxers`. Get help on one filter with `ffmpeg -hide_banner -h filter=NAME`.

---

## Stream Copy vs Transcode

This is the key decision: remux, or re-encode?

**Stream copy** (`-c copy`) moves encoded data into a new container without decoding. It is lossless and near-instant, but only works when the codec is legal in the target container, and it cannot be combined with filters.

```bash
ffmpeg -y -nostdin -i input.mov -c copy output.mp4
```

**Transcoding** decodes and re-encodes. You need it to change codec, bitrate, resolution, or frame rate, or to apply any filter. It is slow and lossy.

```bash
ffmpeg -y -nostdin -i input.mov -c:v libx264 -c:a aac output.mp4
```

Mix them per stream: `-c:v libx264 -c:a copy` re-encodes video and passes audio through.

### Container / codec compatibility

| Container | Video | Audio | Subtitles |
|-----------|-------|-------|-----------|
| MP4 / MOV | h264, hevc, av1, (prores in MOV) | aac, mp3, ac3, alac, opus* | mov_text |
| MKV | almost anything | almost anything | srt, ass, pgs |
| WebM | vp8, vp9, av1 | opus, vorbis | webvtt |

\*Opus in MP4 works in modern players but not everywhere. If `-c copy` fails with a muxer error ("codec not currently supported in container"), transcode the offending stream.

---

## Format Conversion & Remuxing

```bash
ffmpeg -y -nostdin -i input.mov -c copy output.mp4          # MOV → MP4
ffmpeg -y -nostdin -i input.mkv -c copy output.mp4          # MKV → MP4 (if codecs fit; subtitles may need -sn or -c:s mov_text)
ffmpeg -y -nostdin -i input.mp4 -vn -c:a copy output.m4a    # Extract AAC audio losslessly
ffmpeg -y -nostdin -i input.mp4 -vn -c:a libmp3lame -q:a 2 output.mp3  # Audio → MP3
```

`-vn` drops video, `-an` drops audio, `-sn` drops subtitles, `-dn` drops data streams.

Check the source audio codec before choosing the extension when extracting with `-c:a copy`: AAC → `.m4a`, MP3 → `.mp3`, Opus → `.opus`/`.ogg`, AC3 → `.ac3`, FLAC → `.flac`. If unsure, use `.mka`, which accepts any audio codec.

---

## Video Encoding

### H.264 (maximum compatibility)

```bash
ffmpeg -y -nostdin -i input.mov \
  -c:v libx264 -crf 23 -preset medium -pix_fmt yuv420p \
  -c:a aac -b:a 128k -movflags +faststart output.mp4
```

- `-crf` — constant quality. 0 is lossless and 51 is worst; 18–28 is the useful range and 23 is the default. Each ±6 roughly halves or doubles the file size.
- `-preset` — `ultrafast` … `medium` … `veryslow`. Slower presets give smaller files at the same quality. Use `fast`/`veryfast` when speed matters.
- `-pix_fmt yuv420p` — needed for browsers, phones, and QuickTime. Sources that are 10-bit, 4:2:2, or 4:4:4 (screen recordings, ProRes) otherwise produce files many players reject.
- `-movflags +faststart` — moves the index to the front so web playback can start before the download finishes. Use it for any MP4 meant for the web.
- `-tune film|animation|stillimage|grain` — optional content hint.

```bash
# High quality / archival
ffmpeg -y -nostdin -i input.mov -c:v libx264 -crf 18 -preset slow -pix_fmt yuv420p -c:a aac -b:a 192k output.mp4
# Small, for sharing
ffmpeg -y -nostdin -i input.mov -c:v libx264 -crf 28 -preset fast -pix_fmt yuv420p -c:a aac -b:a 96k output.mp4
```

### H.265 / HEVC (≈40% smaller, less compatible)

```bash
ffmpeg -y -nostdin -i input.mov -c:v libx265 -crf 28 -preset medium -tag:v hvc1 -c:a aac -b:a 128k output.mp4
```

At CRF 28, x265 is roughly equivalent to x264 at CRF 23. `-tag:v hvc1` is needed for Apple devices and QuickTime to play HEVC in MP4.

### VP9 / WebM

```bash
ffmpeg -y -nostdin -i input.mp4 -c:v libvpx-vp9 -crf 32 -b:v 0 -row-mt 1 -c:a libopus -b:a 96k output.webm
```

`-b:v 0` is required for VP9 constant-quality mode.

### AV1 (best compression, slowest to encode)

```bash
ffmpeg -y -nostdin -i input.mp4 -c:v libsvtav1 -crf 35 -preset 8 -c:a libopus -b:a 96k output.mkv
```

SVT-AV1 presets run 0 (slowest) to 13 (fastest); 6–10 is practical. Check availability with `ffmpeg -encoders | grep -i av1`.

### Hardware encoders

Much faster but lower quality per bit. Check what exists with `ffmpeg -hide_banner -encoders | grep -Ei 'nvenc|qsv|amf|videotoolbox'`.

```bash
ffmpeg -y -nostdin -i input.mp4 -c:v h264_nvenc -preset p5 -cq 23 -c:a copy output.mp4   # NVIDIA
```

### Target bitrate and two-pass (hit a file size)

```bash
# Single-pass average bitrate
ffmpeg -y -nostdin -i input.mp4 -c:v libx264 -b:v 2M -maxrate 2.5M -bufsize 4M -c:a aac -b:a 128k output.mp4

# Two-pass (accurate size targeting; isolated pass logs)
passdir=$(mktemp -d "${TMPDIR:-/tmp}/ffmpeg-pass.XXXXXX")
ffmpeg -y -nostdin -i input.mp4 -c:v libx264 -b:v 2M -preset medium -pass 1 -passlogfile "$passdir/encode" -an -f null - &&
ffmpeg -y -nostdin -i input.mp4 -c:v libx264 -b:v 2M -preset medium -pass 2 -passlogfile "$passdir/encode" -c:a aac -b:a 128k output.mp4
```

Video bitrate for a decimal MB target: `video_kbps = target_MB * 8000 / duration_s - audio_kbps` (use `8388.608` instead of `8000` for MiB with decimal kb/s). The default pass-log prefix is `ffmpeg2pass`; use a unique `-passlogfile` prefix for concurrent jobs. Remove only this job's pass directory after verifying the output.

#### Worked recipe: shrink a video to fit a size limit (e.g. an upload cap)

```bash
in=in.mp4; target_mb=25; audio_kbps=96
dur=$(ffprobe -v error -of csv=p=0 -show_entries format=duration "$in")
vk=$(awk -v t="$target_mb" -v d="$dur" -v a="$audio_kbps" 'BEGIN{if (d<=0) exit 1; printf "%d", (t*8000/d - a)*0.97}') || exit 1
[ "$vk" -gt 0 ] || { echo 'Size budget is too small for this duration/audio bitrate' >&2; exit 1; }
echo "video bitrate: ${vk}k"    # if under ~500k at 1080p, also downscale (scale=-2:720 or 480)

passdir=$(mktemp -d "${TMPDIR:-/tmp}/ffmpeg-pass.XXXXXX")
ffmpeg -y -nostdin -i "$in" -vf "scale='min(1280,iw)':-2" -c:v libx264 -preset medium -b:v ${vk}k -pass 1 -passlogfile "$passdir/encode" -an -f null - &&
ffmpeg -y -nostdin -i "$in" -vf "scale='min(1280,iw)':-2" -c:v libx264 -preset medium -b:v ${vk}k -pass 2 -passlogfile "$passdir/encode" \
  -pix_fmt yuv420p -c:a aac -b:a ${audio_kbps}k -movflags +faststart out.mp4
# Inspect errors and verify bytes/duration before removing this job's passdir.
ls -l out.mp4
```

The `0.97` factor leaves approximate headroom for container overhead, not a hard guarantee. Check the actual byte count against the upload service's limit (decimal MB and binary MiB differ). If the result exceeds it, lower the bitrate and rerun, or drop the resolution. For long inputs, run both passes in the background (see Long-Running Jobs).

---

## Stream Selection & Mapping

By default ffmpeg picks one "best" video, audio, and subtitle stream. Use `-map` for explicit control; once any `-map` is given, only mapped streams are included.

```bash
ffmpeg -y -nostdin -i input.mkv -map 0:v:0 -map 0:a:0 -c copy output.mp4        # first video + first audio
ffmpeg -y -nostdin -i input.mkv -map 0 -c copy output.mkv                         # everything
ffmpeg -y -nostdin -i input.mkv -map 0 -map -0:s -c copy output.mkv               # everything except subtitles
ffmpeg -y -nostdin -i input.mkv -map 0:v -map 0:a:m:language:eng -c copy out.mkv  # only English audio
```

Specifier syntax: `INPUT:TYPE:INDEX` (`0:a:1` = input 0, second audio stream). A leading `-` negates (`-map -0:s`). `m:key:value` matches stream metadata.

---

## Metadata

For rich photo/video metadata (GPS, camera, XMP), use exiftool. ffmpeg handles basic container tags:

```bash
ffmpeg -y -nostdin -i input.mp4 -metadata title="My Video" -metadata artist="Name" -metadata date="2026" -c copy output.mp4
ffmpeg -y -nostdin -i input.mp4 -map_metadata -1 -c copy output.mp4                 # strip global metadata
ffmpeg -y -nostdin -i input.mp4 -i src.mp4 -map 0 -map_metadata 1 -c copy out.mp4   # copy tags from another file
```

Use `date`, not `year`, for MP4. Transcoding does not carry all source metadata: GPS and camera tags in QuickTime boxes are often lost — copy them back with exiftool.

### Cover art and chapters

```bash
ffmpeg -y -nostdin -i audio.mp3 -i cover.jpg -map 0:a -map 1 -c copy -id3v2_version 3 -disposition:v attached_pic output.mp3
ffmpeg -y -nostdin -i input.mp4 -f ffmetadata meta.txt                              # export chapters/metadata to edit
ffmpeg -y -nostdin -i input.mp4 -i meta.txt -map 0 -map_metadata 1 -map_chapters 1 -c copy output.mp4  # re-import
```

---

## Long-Running Jobs & Progress Monitoring

Transcodes regularly outlast a 2-minute tool timeout. Estimate first, then background anything expected to exceed ~60 seconds.

```bash
dur=$(ffprobe -v error -of csv=p=0 -show_entries format=duration input.mp4)
res=$(ffprobe -v error -select_streams v:0 -show_entries stream=width,height -of csv=s=x:p=0 input.mp4)
```

Rough speeds (multiple of real time) on a modern CPU: `-c copy` 100–1000×; x264 `veryfast` 1080p 5–15×; x264 `medium` 1080p 2–6×; x265 `medium` 1080p 0.5–2×; SVT-AV1 preset 8 1080p 1–4×. Divide by ~4 for 4K.

### Background execution with a progress file

```bash
ffmpeg -y -nostdin -hide_banner -loglevel error \
  -progress progress.txt -stats_period 2 \
  -i input.mp4 -c:v libx264 -crf 23 -pix_fmt yuv420p -c:a aac output.mp4 \
  2> ffmpeg.log
```

Use the active harness's documented background facility if it has one; do not assume a `run_in_background` parameter exists. Otherwise use a bounded synchronous command or an explicitly managed shell process, retaining its PID, logs, and exit status. `-progress` appends key=value blocks every `-stats_period` seconds (`frame=`, `fps=`, `out_time=`, `speed=`, `progress=continue`/`end`). A `speed` below `1x` means the job takes longer than the video's duration.

### Check progress on demand

```bash
dur=$(ffprobe -v error -of csv=p=0 -show_entries format=duration input.mp4)
us=$(grep out_time_us progress.txt | tail -1 | cut -d= -f2)
spd=$(grep speed= progress.txt | tail -1 | cut -d= -f2 | tr -d 'x ')
awk -v d="$dur" -v u="$us" -v s="$spd" 'BEGIN{done=u/1e6; printf "%.1f%% done, ~%.0fs remaining\n", 100*done/d, (s>0)?(d-done)/s:0}'
```

After the job: check the exit status and error log, then confirm the output's expected duration and streams (edits may intentionally change them). Use a task-specific directory or unique `-passlogfile` prefix for two-pass logs; clean up only files from this job, not a shared `ffmpeg2pass-0.log*` glob.

---

## Batch Processing

Test on one file, then loop. Always quote `"$f"`, keep `-nostdin` (otherwise ffmpeg consumes the loop's stdin and skips files), and write to a separate output directory.

```bash
mkdir -p out
for f in *.mov; do
  out="out/${f%.*}.mp4"
  [ -e "$out" ] && continue                   # resumable: skip finished files
  tmp="out/${f%.*}.part.mp4"                  # keeps .mp4 so ffmpeg picks the muxer
  ffmpeg -y -nostdin -hide_banner -loglevel error -i "$f" \
    -c:v libx264 -crf 23 -pix_fmt yuv420p -c:a aac -movflags +faststart "$tmp" \
    && mv "$tmp" "$out" \
    || { rm -f "$tmp"; echo "FAILED: $f" >> out/failures.txt; }
done
```

Each file is written to a `.part.mp4` and renamed only when ffmpeg succeeds, so an interrupted run never leaves a half-written file that the skip check would treat as finished. For long batches, use the available harness background facility and append a line per finished file to a log so progress is visible with `wc -l`. x264/x265 already use every core, so parallel transcodes rarely help; parallelism does help many small light jobs (thumbnails, remuxes) via `xargs -P`.

---

## Agent Rules

1. **Always `-y -nostdin`**, and keep logs small with `-hide_banner -loglevel error`. Without `-y -nostdin`, a command that writes an existing output can hang forever waiting on a prompt.
2. **Probe first.** Duration decides whether to background the job; the codec decides whether `-c copy` is possible.
3. **Prefer `-c copy`** for container changes and keyframe-tolerant trims. Transcode only when you must change codec, bitrate, resolution, or apply a filter.
4. **Add `-pix_fmt yuv420p` and `-movflags +faststart`** to H.264/H.265 MP4 meant for sharing or the web.
5. **Prefer `-2` for computed dimensions** with 4:2:0 H.264/H.265 (`scale=1280:-2`); ensure both final dimensions meet encoder constraints.
6. **Don't combine `-c copy` with `-vf`/`-af`/`-filter_complex`** on the same stream. Filters require decoding.
7. **Plan for long jobs** with `-progress FILE` and the harness's supported timeout/background controls. Retain logs and exit status; do not invent tool parameters.
8. **Check build support** (`ffmpeg -encoders`, `-filters`, `-muxers`) rather than assuming `libx265`, `libsvtav1`, or `libass` exist.
9. **Verify every output** with ffprobe (duration, streams) after the job, and view a frame for visual changes.
10. **Create output directories first** and bound frame extraction with `-t`, `fps=1/N`, or `-frames:v N` so an unbounded `%04d.png` doesn't write hundreds of thousands of files.

---

## Further Reading

- [ffmpeg documentation](https://ffmpeg.org/ffmpeg.html) — full options, stream specifiers, filtergraph syntax
- [ffmpeg filters documentation](https://ffmpeg.org/ffmpeg-filters.html) — every filter with parameters
- Encoding guides: [H.264](https://trac.ffmpeg.org/wiki/Encode/H.264), [H.265](https://trac.ffmpeg.org/wiki/Encode/H.265), [VP9](https://trac.ffmpeg.org/wiki/Encode/VP9), [AV1](https://trac.ffmpeg.org/wiki/Encode/AV1)
- [Concatenation](https://trac.ffmpeg.org/wiki/Concatenate) and the [filtering guide](https://trac.ffmpeg.org/wiki/FilteringGuide)
