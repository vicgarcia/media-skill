# ffmpeg: frames and seeing a video

The agent can view still images but cannot watch video. To understand a video, run `scripts/describe.py` and `scripts/contact_sheet.py` (labeled, fast on any length, fits 1500px), then extract single frames at the interesting timestamps. The commands below are for anything those don't cover. **Output directories must exist** (`mkdir -p frames`); ffmpeg will not create them.

### Single frames

```bash
ffmpeg -y -nostdin -ss 00:01:23.5 -i in.mp4 -frames:v 1 frame.png              # lossless PNG at a known time
ffmpeg -y -nostdin -ss 83.5 -i in.mp4 -frames:v 1 -vf scale=1280:-2 frame.jpg   # downscaled for viewing
ffmpeg -y -nostdin -sseof -1 -i in.mp4 -frames:v 1 last.png                     # near-last frame
ffmpeg -y -nostdin -ss 30 -i in.mp4 -vf "thumbnail=n=150,scale=1280:-2" -frames:v 1 poster.jpg  # representative poster
```

### Many frames

```bash
ffmpeg -y -nostdin -i in.mp4 -vf "fps=1/10,scale=640:-2" frames/f_%04d.jpg      # one frame every 10 s
ffmpeg -y -nostdin -skip_frame nokey -i in.mp4 -fps_mode vfr -frame_pts true frames/kf_%d.jpg  # keyframes only (fast)
ffmpeg -y -nostdin -i in.mp4 -vf "select='gt(scene,0.3)',scale=1280:-2" -fps_mode vfr frames/scene_%03d.jpg  # scene changes
```

Use scene threshold 0.3–0.4 for camera cuts and 0.1–0.2 for subtle changes. **Text-only slides on a plain background need far lower: ~0.02–0.03.** Tested on a 3-slide white-background deck: `0.15` caught 1 slide, `0.05` caught 2, `0.03` caught all 3, because text barely moves the pixel difference. Check the frame count after extracting, and expect to dedupe the extras a low threshold lets in. List scene-change timestamps without writing images:

```bash
ffmpeg -nostdin -hide_banner -i in.mp4 -vf "select='gt(scene,0.3)',showinfo" -an -f null - 2>&1 | grep -o 'pts_time:[0-9.]*' | cut -d: -f2
```

### N frames evenly spaced (fast on any length)

Seeking with `-ss` before `-i` is near-instant at any position, so this is cheap even on a feature-length video. The midpoint of each slice avoids black first/last frames, and the timestamp is encoded in the filename.

```bash
in=in.mp4; n=12; mkdir -p frames
dur=$(ffprobe -v error -of csv=p=0 -show_entries format=duration "$in")
for i in $(seq 0 $((n-1))); do
  t=$(awk -v d="$dur" -v i="$i" -v n="$n" 'BEGIN{printf "%.2f", d*(i+0.5)/n}')
  ffmpeg -y -nostdin -hide_banner -loglevel error -ss "$t" -i "$in" -frames:v 1 -vf scale=480:-2 \
    "frames/$(printf '%02d' "$i")_$(awk -v t="$t" 'BEGIN{printf "%02d-%02d-%02d", t/3600, t%3600/60, t%60}').jpg"
done
```

### Contact sheet (one image summarizing the whole video)

```bash
# Single ffmpeg command — 16 frames, 4x4 grid (decodes the whole file; fine under ~10 min)
dur=$(ffprobe -v error -of csv=p=0 -show_entries format=duration in.mp4)
ffmpeg -y -nostdin -i in.mp4 -vf "fps=16/$dur,scale=320:-2,tile=4x4:padding=4:color=black" -frames:v 1 sheet.jpg

# Any length, labeled with timestamps — after the "N frames evenly spaced" loop above (needs ImageMagick)
args=(); for f in frames/*.jpg; do b=$(basename "$f" .jpg); args+=(-label "${b#*_}" "$f"); done
magick montage "${args[@]}" -tile 4x -geometry +4+4 -background '#111' -fill white -pointsize 14 sheet.jpg
```

Keep contact sheets ≤ ~1600 px on the long edge so details stay legible. View the sheet, pick an interesting cell, then extract that timestamp at full resolution.

---

## Describe an unknown video without watching it

```bash
python3 scripts/describe.py input.mp4          # streams, duration, rotation, HDR, capture date, device, GPS
python3 scripts/contact_sheet.py input.mp4     # input-sheet.jpg: 16 labeled frames; view it
python3 scripts/transcribe.py input.mp4        # if whisper.cpp is installed: what is said, with timestamps
```

View the sheet, pick an interesting cell, then extract that timestamp at full resolution with a single-frame command. Without the scripts, the same with plain ffmpeg:

```bash
ffprobe -v error -show_entries format=duration,size:stream=index,codec_type,codec_name,width,height,avg_frame_rate,channels -of compact input.mp4
dur=$(ffprobe -v error -of csv=p=0 -show_entries format=duration input.mp4)
ffmpeg -y -nostdin -hide_banner -loglevel error -i input.mp4 -vf "fps=16/$dur,scale=320:-2,tile=4x4:padding=4:color=black" -frames:v 1 sheet.jpg
```

The `tile` route decodes the whole file; it is fine under ~10 minutes. For speech versus silence use `scripts/silence.py` or `silencedetect` (`references/ffmpeg-audio.md`).
