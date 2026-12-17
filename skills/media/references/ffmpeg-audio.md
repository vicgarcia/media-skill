# ffmpeg: audio

Audio codecs, loudness, analysis and mixing. For pauses use `scripts/silence.py`; for music under a video use `scripts/video_edit.py`. Baseline flags, encoding and the agent rules are in `references/ffmpeg.md`; every command here uses `-y -nostdin`.

---

## Audio Encoding

```bash
ffmpeg -y -nostdin -i input.wav -c:a aac -b:a 128k output.m4a          # AAC: 96k speech, 128k good, 192k+ high
ffmpeg -y -nostdin -i input.wav -c:a libmp3lame -q:a 2 output.mp3      # MP3 VBR (0 best … 9 worst)
ffmpeg -y -nostdin -i input.wav -c:a libmp3lame -b:a 192k output.mp3   # MP3 CBR
ffmpeg -y -nostdin -i input.wav -c:a libopus -b:a 96k output.opus      # Opus: best quality per bit
ffmpeg -y -nostdin -i input.wav -c:a flac output.flac                  # Lossless
```

### Sample rate and channels

```bash
ffmpeg -y -nostdin -i input.wav -ar 44100 output.wav              # Resample
ffmpeg -y -nostdin -i input.wav -ac 1 output.wav                  # Downmix to mono
ffmpeg -y -nostdin -i input.mp4 -vn -ar 16000 -ac 1 -c:a pcm_s16le speech.wav   # Speech-recognition input
```

---

## Audio Filters

```bash
ffmpeg -y -nostdin -i in.mp4 -af volume=2.0 -c:v copy out.mp4          # linear gain (0.5 = half)
ffmpeg -y -nostdin -i in.mp4 -af volume=6dB -c:v copy out.mp4          # gain in dB
ffmpeg -y -nostdin -i in.mp4 -af "highpass=f=80,lowpass=f=12000" -c:v copy out.mp4   # remove rumble and hiss band
ffmpeg -y -nostdin -i in.mp4 -af afftdn -c:v copy out.mp4              # FFT noise reduction
ffmpeg -y -nostdin -i in.mp4 -af adelay=250:all=1 -c:v copy out.mp4   # delay all audio 250 ms (shifts audio later)
```

`adelay` can only shift audio later. To make audio *earlier*, delay the video: `-itsoffset 0.25 -i in.mp4 -i in.mp4 -map 0:v -map 1:a -c copy out.mp4`.

### Loudness normalization (EBU R128)

```bash
# Single pass (good enough for most uses)
ffmpeg -y -nostdin -i in.mp4 -af loudnorm=I=-16:TP=-1.5:LRA=11 -c:v copy -c:a aac -b:a 192k out.mp4

# Two-pass: measure, then apply the measured values
ffmpeg -nostdin -hide_banner -i in.mp4 -af loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json -f null - 2>&1 | tail -12
ffmpeg -y -nostdin -i in.mp4 -af "loudnorm=I=-16:TP=-1.5:LRA=11:measured_I=-23.1:measured_LRA=7.2:measured_TP=-2.0:measured_thresh=-33.4:offset=0.3:linear=true" -c:v copy -c:a aac -b:a 192k out.mp4
```

Targets: -16 LUFS for podcasts and web, -14 for streaming music, -23 for broadcast (EBU).

### Analysis (prints to stderr, writes nothing)

```bash
ffmpeg -nostdin -hide_banner -i in.mp4 -af volumedetect -vn -f null - 2>&1 | grep -E 'mean_volume|max_volume'
ffmpeg -nostdin -hide_banner -i in.mp4 -af silencedetect=noise=-35dB:d=0.5 -vn -f null - 2>&1 | grep -E 'silence_(start|end)'
```

`silencedetect` output gives cut points for removing pauses or splitting tracks. Remove silence directly: `-af silenceremove=stop_periods=-1:stop_duration=0.7:stop_threshold=-35dB`.

### Mix / replace audio

```bash
# Mix background music under the original audio at 20% volume
ffmpeg -y -nostdin -i video.mp4 -i music.mp3 -filter_complex \
  "[1:a]volume=0.2[m];[0:a][m]amix=inputs=2:duration=first:dropout_transition=2[a]" \
  -map 0:v -map "[a]" -c:v copy -c:a aac out.mp4

# Replace audio entirely
ffmpeg -y -nostdin -i video.mp4 -i audio.m4a -map 0:v:0 -map 1:a:0 -c copy -shortest out.mp4
```

- `amix` averages its inputs, so each track comes out quieter — set the balance with `volume` on each input before mixing (e.g. drone motor noise at 0.3 under a voiceover).
- `duration=first` matches the first input's length; `duration=longest` keeps the longer one.
- `-shortest` ends the output with the shorter stream, avoiding trailing silence or a frozen last frame when the replacement audio and the video differ in length.

---

## Visualize audio

```bash
ffmpeg -y -nostdin -i in.mp3 -filter_complex "aformat=channel_layouts=mono,showwavespic=s=1600x300:colors=0x3b82f6" -frames:v 1 waveform.png
ffmpeg -y -nostdin -i in.mp3 -lavfi "showspectrumpic=s=1600x600:legend=1" spectrogram.png
```
