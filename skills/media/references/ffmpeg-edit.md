# ffmpeg: editing

Commands for cutting and changing the picture by hand. For edits from a JSON spec use `scripts/video_edit.py` (`references/video-edit.md`). Baseline flags, encoding and the agent rules are in `references/ffmpeg.md`; every command here uses `-y -nostdin`.

---

## Trimming & Cutting

### Fast trim with stream copy

With `-ss` before `-i`, ffmpeg seeks to the nearest keyframe at or before the requested time. With `-c copy` the cut snaps to keyframes, so the start may be up to a few seconds early. This is instant.

```bash
ffmpeg -y -nostdin -ss 00:00:30 -to 00:01:45 -i input.mp4 -c copy clip.mp4    # 0:30 → 1:45
ffmpeg -y -nostdin -ss 60 -t 30 -i input.mp4 -c copy clip.mp4                 # 30 s from 1:00
ffmpeg -y -nostdin -sseof -60 -i input.mp4 -c copy tail.mp4                   # last 60 s
```

With `-ss` before `-i`, timestamps are reset, so `-to` refers to the original timeline in recent ffmpeg versions. If an output's length looks wrong, use `-t` (duration) instead; it is unambiguous.

### Frame-accurate trim (transcode)

Keep `-ss` before `-i` (fast seek) and re-encode. When transcoding, ffmpeg decodes from the prior keyframe and discards frames up to the exact time, so the cut is both fast and accurate.

```bash
ffmpeg -y -nostdin -ss 00:00:30 -i input.mp4 -t 75 -c:v libx264 -crf 18 -pix_fmt yuv420p -c:a aac clip.mp4
```

### Frame-accurate multi-range cut (keep several ranges)

```bash
# Keep 0–10 s and 20–30 s
ffmpeg -y -nostdin -i in.mp4 -filter_complex "
  [0:v]trim=0:10,setpts=PTS-STARTPTS[v0];[0:a]atrim=0:10,asetpts=PTS-STARTPTS[a0];
  [0:v]trim=20:30,setpts=PTS-STARTPTS[v1];[0:a]atrim=20:30,asetpts=PTS-STARTPTS[a1];
  [v0][a0][v1][a1]concat=n=2:v=1:a=1[v][a]" -map "[v]" -map "[a]" -c:v libx264 -crf 20 -c:a aac out.mp4
```

### Split into equal segments

```bash
ffmpeg -y -nostdin -i input.mp4 -c copy -f segment -segment_time 600 -reset_timestamps 1 part_%03d.mp4
```

Segments split on keyframes, so their lengths are approximate.

---

## Scaling, Cropping, Padding

Video filters apply with `-vf`; chain them with commas. Any filter forces a transcode of that stream (no `-c copy` on a filtered stream).

```bash
ffmpeg -y -nostdin -i in.mp4 -vf scale=1280:-2 -c:v libx264 -crf 23 -c:a copy out.mp4     # 1280 wide, keep aspect
ffmpeg -y -nostdin -i in.mp4 -vf scale=-2:720 -c:v libx264 -crf 23 -c:a copy out.mp4      # 720p
ffmpeg -y -nostdin -i in.mp4 -vf "scale='min(1920,iw)':-2" -c:v libx264 -crf 23 out.mp4   # cap width, never upscale
ffmpeg -y -nostdin -i in.mp4 -vf scale=iw/2:-2 -c:v libx264 -crf 23 out.mp4               # half size
```

`-2` computes the dimension from the aspect ratio and rounds it to an even number, useful for common 4:2:0 H.264/H.265 output. `-1` preserves aspect without enforcing even dimensions and is fine for formats that permit them. The explicitly supplied dimension must also meet the encoder's constraints. Add `:flags=lanczos` for sharper downscales.

### Fit inside a box with letterbox/pillarbox bars

```bash
ffmpeg -y -nostdin -i in.mp4 \
  -vf "scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1" \
  -c:v libx264 -crf 23 -c:a copy out.mp4
```

### Fill a box by cropping (e.g. 16:9 → 9:16 vertical)

```bash
ffmpeg -y -nostdin -i in.mp4 \
  -vf "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920" \
  -c:v libx264 -crf 23 -c:a copy vertical.mp4
```

### Crop

`crop=W:H:X:Y` (X and Y default to centered); expressions can use `iw`, `ih`.

```bash
ffmpeg -y -nostdin -i in.mp4 -vf crop=640:480:100:50 -c:v libx264 -crf 23 out.mp4
ffmpeg -y -nostdin -i in.mp4 -vf "crop=iw:ih-120:0:60" -c:v libx264 -crf 23 out.mp4      # trim 60px top and bottom
```

### Detect and remove black bars

```bash
ffmpeg -nostdin -hide_banner -ss 60 -i in.mp4 -t 10 -vf cropdetect -f null - 2>&1 | grep -o 'crop=[0-9:]*' | sort | uniq -c | sort -rn | head -1
# → e.g. "crop=1920:800:0:140" — apply it with -vf crop=1920:800:0:140
```

Sample from the middle of the file (`-ss`), not the start: openings are often black or have titles.

---

## Rotate, Flip, Frame Rate, Speed

```bash
ffmpeg -y -nostdin -i in.mp4 -vf transpose=1 -c:v libx264 -crf 23 -c:a copy out.mp4   # 90° clockwise
ffmpeg -y -nostdin -i in.mp4 -vf transpose=2 -c:v libx264 -crf 23 -c:a copy out.mp4   # 90° counter-clockwise
ffmpeg -y -nostdin -i in.mp4 -vf "transpose=1,transpose=1" -c:v libx264 -crf 23 out.mp4   # 180°
ffmpeg -y -nostdin -i in.mp4 -vf hflip -c:v libx264 -crf 23 out.mp4                   # mirror (vflip = upside down)
ffmpeg -y -nostdin -i in.mp4 -vf fps=30 -c:v libx264 -crf 23 -c:a copy out.mp4        # change frame rate
```

When transcoding, ffmpeg automatically applies the source's rotation metadata to the pixels. Don't also add `transpose` for the same rotation, or it is applied twice. Change only the rotation flag without re-encoding (ffmpeg 6.1+): `ffmpeg -y -nostdin -display_rotation 90 -i in.mp4 -c copy out.mp4`.

### Speed up / slow down

```bash
# 2× speed (video and audio)
ffmpeg -y -nostdin -i in.mp4 -filter_complex "[0:v]setpts=0.5*PTS[v];[0:a]atempo=2.0[a]" -map "[v]" -map "[a]" -c:v libx264 -crf 23 -c:a aac fast.mp4

# 0.5× slow motion
ffmpeg -y -nostdin -i in.mp4 -filter_complex "[0:v]setpts=2.0*PTS[v];[0:a]atempo=0.5[a]" -map "[v]" -map "[a]" -c:v libx264 -crf 23 -c:a aac slow.mp4

# Timelapse: keep every 30th frame, no audio
ffmpeg -y -nostdin -i in.mp4 -vf "setpts=PTS/30" -an -r 30 -c:v libx264 -crf 23 timelapse.mp4
```

`atempo` accepts 0.5–100; chain it for lower values (`atempo=0.5,atempo=0.5` = 0.25×). `setpts=F*PTS` with F = 1/speed.

---

## Text, Logo, and Picture-in-Picture Overlays

```bash
# Text / watermark with a background box
ffmpeg -y -nostdin -i in.mp4 \
  -vf "drawtext=fontfile=arial.ttf:text='© Example':fontsize=32:fontcolor=white@0.8:box=1:boxcolor=black@0.4:boxborderw=8:x=20:y=h-th-20" \
  -c:v libx264 -crf 23 -c:a copy out.mp4
```

- Variables: `w`/`h` (frame), `tw`/`th` (text), `t` (seconds). Center with `x=(w-tw)/2:y=(h-th)/2`.
- Running timestamp: `text='%{pts\:hms}'`. Frame number: `text='%{frame_num}'`.
- Show only between 5 and 10 s: append `:enable='between(t,5,10)'`.
- Text with `:` `'` `%` or `\` is messy to escape — write it to a file and use `textfile=caption.txt`.
- **Font:** pass `fontfile=` explicitly. Linux: `/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf` (`fonts-dejavu-core`); macOS: `/System/Library/Fonts/Supplemental/Arial.ttf`.
- **Homebrew's ffmpeg has no `drawtext`** (or `subtitles`): check with `ffmpeg -filters | grep drawtext`. `video_edit.py` draws titles, text overlays and captions with ImageMagick instead, so text works on every build.

```bash
# Logo bottom-right, 20px inset, scaled to 200px at 70% opacity
ffmpeg -y -nostdin -i in.mp4 -i logo.png -filter_complex \
  "[1:v]scale=200:-1,format=rgba,colorchannelmixer=aa=0.7[l];[0:v][l]overlay=W-w-20:H-h-20" \
  -c:v libx264 -crf 23 -c:a copy out.mp4

# Picture-in-picture (cam in top-right quarter-size)
ffmpeg -y -nostdin -i main.mp4 -i cam.mp4 -filter_complex "[1:v]scale=iw/4:-2[pip];[0:v][pip]overlay=W-w-20:20:shortest=1" -c:v libx264 -crf 23 -c:a copy pip.mp4

# Side by side
ffmpeg -y -nostdin -i left.mp4 -i right.mp4 -filter_complex "[0:v][1:v]hstack=inputs=2[v]" -map "[v]" -map 0:a? -c:v libx264 -crf 23 sbs.mp4
```

Uppercase `W`/`H` = main input, lowercase `w`/`h` = overlay (long forms: `main_w`/`overlay_w`). Corners with a 20px margin: `20:20`, `W-w-20:20`, `20:H-h-20`, `W-w-20:H-h-20`. `hstack` needs equal heights, `vstack` equal widths — scale first if they differ (`[0:v]scale=-2:1080[l];[1:v]scale=-2:1080[r];[l][r]hstack`); `xstack` builds custom grids. Only mapped audio survives — the overlay input's audio is dropped unless you map or `amix` it.

```bash
# PIP with a 3px white border
ffmpeg -y -nostdin -i main.mp4 -i cam.mp4 -filter_complex \
  "[1:v]scale=320:-2,pad=iw+6:ih+6:3:3:color=white[pip];[0:v][pip]overlay=W-w-20:H-h-20" \
  -c:v libx264 -crf 23 -c:a copy out.mp4

# Multiple insets: chain overlays, each stage feeding the next
ffmpeg -y -nostdin -i main.mp4 -i a.mp4 -i b.mp4 -filter_complex \
  "[1:v]scale=320:-2[p1];[2:v]scale=320:-2[p2];[0:v][p1]overlay=20:20[t];[t][p2]overlay=W-w-20:20[v]" \
  -map "[v]" -map 0:a -c:v libx264 -crf 23 -c:a copy out.mp4
```

### Fades, crossfades, region blur

```bash
# Fade in 1 s and fade out the last 2 s of a 60 s clip
ffmpeg -y -nostdin -i in.mp4 -vf "fade=t=in:st=0:d=1,fade=t=out:st=58:d=2" -af "afade=t=in:d=1,afade=t=out:st=58:d=2" -c:v libx264 -crf 23 -c:a aac out.mp4

# Crossfade two clips (offset = clip1 duration - transition duration)
ffmpeg -y -nostdin -i a.mp4 -i b.mp4 -filter_complex \
  "[0:v][1:v]xfade=transition=fade:duration=1:offset=9[v];[0:a][1:a]acrossfade=d=1[a]" \
  -map "[v]" -map "[a]" -c:v libx264 -crf 23 -c:a aac out.mp4

# Blur a region (e.g. a face or plate) at x=100,y=200, size 300x150
ffmpeg -y -nostdin -i in.mp4 -filter_complex \
  "[0:v]crop=300:150:100:200,boxblur=20[b];[0:v][b]overlay=100:200" -c:v libx264 -crf 23 -c:a copy out.mp4
```

- Get the `xfade` offset from ffprobe: `ffprobe -v error -of csv=p=0 -show_entries format=duration a.mp4`. Both inputs must already match in size, frame rate, and SAR (see concat filter below).
- Other `transition=` values include `wipeleft`, `slideup`, `circleopen`, `dissolve` — `ffmpeg -h filter=xfade` lists all.
- For 3+ clips, chain `xfade` pairwise; each offset is the cumulative duration so far minus the transitions already applied.

---

## Concatenation

### Concat demuxer (stream copy; inputs must match)

All parts need the same codecs, resolution, frame rate, pixel format, and audio layout. Pieces cut from the same source qualify.

```bash
printf "file '%s'\n" part1.mp4 part2.mp4 part3.mp4 > list.txt
ffmpeg -y -nostdin -f concat -safe 0 -i list.txt -c copy joined.mp4
```

Inside `list.txt`, a single quote in a filename must be written as `'\''`. Paths are relative to the list file's directory.

### Concat filter (re-encode; handles mismatched inputs)

Normalize every input to the same size, frame rate, and SAR first, or the filter errors:

```bash
ffmpeg -y -nostdin -i a.mp4 -i b.mov -filter_complex "
  [0:v]scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30,setpts=PTS-STARTPTS[v0];
  [1:v]scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30,setpts=PTS-STARTPTS[v1];
  [0:a]aformat=sample_rates=48000:channel_layouts=stereo,asetpts=PTS-STARTPTS[a0];
  [1:a]aformat=sample_rates=48000:channel_layouts=stereo,asetpts=PTS-STARTPTS[a1];
  [v0][a0][v1][a1]concat=n=2:v=1:a=1[v][a]" \
  -map "[v]" -map "[a]" -c:v libx264 -crf 23 -pix_fmt yuv420p -c:a aac joined.mp4
```

Clips from different devices (drone, phone, screen recording) rarely match. `setsar=1` matters as much as `scale` and `fps`: a mismatched sample aspect ratio is an easy-to-miss cause of `concat` failing even when width and height already match.

---

## Subtitles

Check subtitle codecs with ffprobe first. Text codecs (`subrip`, `ass`, `mov_text`, `webvtt`) convert freely. Bitmap codecs (`hdmv_pgs_subtitle`, `dvd_subtitle`) can only be copied or burned in.

```bash
ffmpeg -y -nostdin -i in.mkv -map 0:s:0 -c:s srt subs.srt                       # extract first subtitle track to SRT
ffmpeg -y -nostdin -i in.mkv -map 0:s:0 subs.vtt                                 # to WebVTT
ffmpeg -y -nostdin -i in.mp4 -i subs.srt -map 0 -map 1 -c copy -c:s mov_text -metadata:s:s:0 language=eng out.mp4   # soft subs in MP4
ffmpeg -y -nostdin -i in.mkv -i subs.srt -map 0 -map 1 -c copy out.mkv           # soft subs in MKV
```

### Burn in (hardcode)

```bash
ffmpeg -y -nostdin -i in.mp4 -vf "subtitles=subs.srt:force_style='FontSize=24,Outline=2'" -c:v libx264 -crf 23 -c:a copy out.mp4
ffmpeg -y -nostdin -i in.mkv -vf "subtitles=in.mkv:si=0" -c:v libx264 -crf 23 -c:a copy out.mp4          # embedded text track
```

The `subtitles` filter needs libass, which Homebrew's ffmpeg lacks (Debian and Ubuntu builds have it). The filename is parsed as filter syntax, so prefer a simple relative name. To burn in captions on any build, use `video_edit.py` with `"captions": {"srt": "subs.srt"}`.

---

## GIF Creation

Quality GIFs need a palette generated from the clip itself. One-command version using `split`:

```bash
ffmpeg -y -nostdin -ss 5 -t 3 -i in.mp4 \
  -filter_complex "fps=12,scale=480:-1:flags=lanczos,split[a][b];[a]palettegen=stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=4" \
  -loop 0 out.gif
```

- `fps` 10–15 and width ≤ 480 keep the size sane; GIF size grows fast with both.
- `-loop 0` loops forever and `-loop -1` plays once.
- For better compression, consider animated WebP (`-c:v libwebp -lossless 0 -q:v 70 -loop 0 out.webp`) or a muted MP4.

GIF → MP4 (much smaller): `ffmpeg -y -nostdin -i in.gif -movflags +faststart -pix_fmt yuv420p -vf "scale=trunc(iw/2)*2:trunc(ih/2)*2" out.mp4`.

---

## Images → video

```bash
ffmpeg -y -nostdin -framerate 24 -i frames/f_%04d.png -c:v libx264 -crf 18 -pix_fmt yuv420p out.mp4   # numbered sequence
ffmpeg -y -nostdin -loop 1 -i cover.jpg -i audio.mp3 -c:v libx264 -tune stillimage -pix_fmt yuv420p \
  -vf "scale=trunc(iw/2)*2:trunc(ih/2)*2" -c:a aac -b:a 192k -shortest out.mp4                         # still + audio
```

The sequence must be contiguous, or use `-pattern_type glob -i 'frames/*.png'`.

---

## Example: Editing Together Multiple Sources

`video_edit.py` does all of this from one JSON spec (trims, normalizing mismatched clips, picture-in-picture, transitions, music ducked under speech); see `references/video-edit.md`. The commands below show the same thing in plain ffmpeg, for when you need a step the spec does not cover.

A common multi-camera scenario: full-screen drone footage, a phone clip of takeoff/landing, and a screen recording of a controller app, combined into one edited video with the screen recording inset as PIP during the flight, all clips joined together, and audio mixed from multiple tracks.

General workflow:

1. **Trim each source to its usable range first** (fast, stream-copy where possible) — don't carry raw, untrimmed footage through every downstream step.
2. **Normalize before combining** — mismatched resolution, frame rate, or SAR across a phone/drone/screen recording will break `concat` and produce garbage with `overlay`. Scale, set `fps`, and `setsar=1` on every clip before combining.
3. **Composite PIP for the segments where the second angle matters** (e.g. the controller screen during flight), then `concat` that composited segment with plain full-screen segments (e.g. the takeoff shot alone).
4. **Mix audio last**, once the video timeline is locked — layer drone audio, phone audio, and/or a voiceover with `amix`, since drone motor noise typically needs to sit lower than a voiceover or the phone's audio.

```bash
# 1. Trim to usable ranges (stream copy, fast)
ffmpeg -y -nostdin -ss 00:00:05 -to 00:04:30 -i drone_raw.mp4 -c copy drone_trim.mp4
ffmpeg -y -nostdin -ss 00:00:10 -to 00:00:40 -i phone_raw.mp4 -c copy phone_trim.mp4
ffmpeg -y -nostdin -ss 00:00:00 -to 00:04:00 -i screen_raw.mp4 -c copy screen_trim.mp4

# 2 & 3. Normalize the drone clip and overlay the screen recording as PIP for its duration
ffmpeg -y -nostdin -i drone_trim.mp4 -i screen_trim.mp4 -filter_complex \
  "[0:v]scale=1920:1080,fps=30,setsar=1[main]; \
   [1:v]scale=480:-2,fps=30[pip]; \
   [main][pip]overlay=main_w-overlay_w-30:main_h-overlay_h-30[v]" \
  -map "[v]" -map 0:a -c:v libx264 -crf 23 -c:a aac flight_with_pip.mp4

# Normalize the phone takeoff clip separately (no PIP, just matching format)
ffmpeg -y -nostdin -i phone_trim.mp4 -vf "scale=1920:1080,fps=30,setsar=1" \
  -c:v libx264 -crf 23 -c:a aac phone_norm.mp4

# Concat the phone takeoff clip in front of the flight+PIP segment
ffmpeg -y -nostdin -i phone_norm.mp4 -i flight_with_pip.mp4 -filter_complex \
  "[0:v][0:a][1:v][1:a]concat=n=2:v=1:a=1[v][a]" \
  -map "[v]" -map "[a]" -c:v libx264 -crf 23 -c:a aac joined.mp4

# 4. Mix in a separately recorded voiceover, lowering the original audio underneath it
ffmpeg -y -nostdin -i joined.mp4 -i voiceover.wav -filter_complex \
  "[0:a]volume=0.4[bg]; [bg][1:a]amix=inputs=2:duration=first[a]" \
  -map 0:v -map "[a]" -c:v copy -c:a aac final.mp4
```

Writing an intermediate file at each stage means a mistake in one step doesn't force redoing the whole pipeline — cheap disk space is worth it against re-running a long transcode.
