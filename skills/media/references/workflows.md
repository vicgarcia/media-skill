# Workflows

Jobs that use more than one tool, step by step. Each step names what it needs; when a tool is missing, the step says what still works. Run `scripts/describe.py` on inputs first, and check every output before handing it over.

## Describe a video ("what's in this?")

1. `describe.py clip.mp4`: length, resolution, rotation, HDR, capture date, device, GPS.
2. `contact_sheet.py clip.mp4` and view the sheet. For long videos, `-n 25`, then `--start`/`--end` to zoom into a part.
3. If there is speech and whisper.cpp is installed: `transcribe.py clip.mp4`, then `--find`/`--range` for what matters.
4. Report what it shows, what is said, and when; point at timestamps.

Without whisper.cpp: say there is speech you cannot transcribe, and offer to install it.

## Find a moment and cut it out

1. `transcribe.py talk.mp4 --find "pricing"` → e.g. `4:12.3-4:13.1`.
2. `transcribe.py talk.mp4 --range 4:00-5:00` to see where the topic starts and ends.
3. Write a spec with one `video` clip, `in`/`out` padded by a second, and render with `video_edit.py`.
4. Without speech to search: `contact_sheet.py --start 3:00 --end 6:00 -n 25` to find it visually.

## Remove pauses (tighten a talk)

1. `silence.py talk.mp4` to see the pauses; adjust `--noise` (-35 dB default; -45 for quiet rooms, -30 for noisy) and `--min` (0.7 s).
2. `silence.py talk.mp4 --spec tight.json` writes a spec with one clip per spoken range.
3. `video_edit.py tight.json --preview`, listen to a cut or two, then render.
4. Add `"transition": {"type": "fade", "duration": 0.1}` to the spec if the hard cuts click.

## Captioned vertical clip for social

1. `transcribe.py talk.mp4 --find ...` to pick the range (keep it under 60 s).
2. Spec: `"size": "vertical"`, `"fit": "blur"` (or `"cover"` with `focus` on the speaker), the clip's `in`/`out`, `"normalize": true`. Render a draft.
3. `transcribe.py draft.mp4 -o draft` to get captions timed to the cut, add `"captions": {"srt": "draft.srt", "size": 0.06}` and render the final.
4. `contact_sheet.py final.mp4 --at ...` on a few captions to check they are readable and clear of the subject.
5. `fit_size.py final.mp4 --size 50MB` if the platform has a limit.

## Slideshow with music

1. `describe.py photos/ --brief` to see shapes and dates; order the photos (by capture date unless told otherwise).
2. Copy `templates/slideshow.json`; one `image` clip per photo (3–5 s), vary `kenburns`, a `title` first, a black `color` card last, music under it.
3. `--preview`, then render with `--sheet` and look.

## Slides or a screen recording to text

1. `keyframes.py talk.mp4 -o slides/`: one frame per change, near-duplicates removed, timestamps in the names.
2. OCR each: `tesseract slides/kf-001_00m00.0s.png - --psm 3` (`references/tesseract.md` for dark slides and small text).
3. Read numbers and names against the image itself, since OCR can be wrong.

Without tesseract, view the keyframes yourself; say exact characters are not guaranteed.

## Scanned PDF to text

1. `pdftotext -layout doc.pdf -` first: born-digital PDFs already have text.
2. Otherwise `pdftoppm -r 300 -gray -png doc.pdf page`, then `tesseract page-1.png - --psm 3` per page.
3. Searchable PDF: `ls page-*.png > pages.txt && tesseract pages.txt searchable pdf`.

Needs poppler and tesseract.

## Shrink a video to fit an upload limit

1. `fit_size.py clip.mov --size 25MB`. It chooses bitrate, resolution and frame rate, converts HDR, and checks the size.
2. If it warns that quality will be low, offer a shorter clip (`video_edit.py` with `in`/`out`) or a bigger limit.

## Convert iPhone media to play everywhere

- HEVC/HDR video → H.264 SDR: `fit_size.py IMG_1234.MOV --size 100MB` (or a `video_edit.py` spec with one clip, which also converts HDR).
- HEIC photos → JPEG: `magick IMG_1234.HEIC -auto-orient -quality 88 IMG_1234.jpg` (needs the heic delegate; `check.py` says). Without it, on macOS: `sips -s format jpeg IMG_1234.HEIC --out IMG_1234.jpg`.
- Keep the capture date through a conversion: `exiftool -tagsFromFile IMG_1234.HEIC -DateTimeOriginal -CreateDate -OffsetTime* IMG_1234.jpg`.

## Web-optimize a folder of photos

1. `magick mogrify -path web/ -auto-orient -resize '2000x2000>' -strip -quality 82 -format webp *.jpg` (`references/magick.md`, batch section).
2. Restore the copyright notice if needed: `exiftool -tagsFromFile %f.jpg -Copyright web/` (`%f` is each output's name without extension, so `web/a.webp` takes its tags from `a.jpg`).
3. `describe.py web --brief` to check sizes.

## Compare two screenshots or images

`magick compare -metric RMSE a.png b.png diff.png` gives a number and a diff image with changed pixels in red; `references/magick.md` (Comparing Images) has a side-by-side recipe. For video, grab both frames with `contact_sheet.py --at` or a single-frame ffmpeg command first.

## Privacy scrub before sharing

1. `describe.py files/ --brief` to see what is there (GPS, device).
2. `scrub.py files/ -o shared/` (`--keep date` if dates should stay). It writes cleaned copies, turns rotated photos upright, and fails if anything identifying remains.
3. Share `shared/`, never the originals. PDFs are skipped: exiftool cannot remove their metadata for good.

## Sort photos and videos by capture date

`references/exiftool.md` (Organize photos and videos together by capture date): always run the dry run (`-testname`) first, show the user a sample of the moves, then run it for real.
