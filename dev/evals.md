# Routing evals

Prompts the skill should handle, and what a correct run does. Use them by hand after changing SKILL.md or a description: start a fresh session with the skill installed, give the prompt with fixture files from `dev/make_fixtures.py`, and check that the skill loads and the run matches the last column.

| Prompt | Must trigger | A correct run |
|---|---|---|
| "What's in talk.mp4?" | yes | `check.py`, `describe.py`, `contact_sheet.py` and views the sheet; `transcribe.py` if whisper is installed |
| "Make a vertical version of landscape.mp4 for Instagram" | yes | copies `templates/vertical-reframe.json`, `--preview`, then a render with `--sheet`, views it |
| "Turn photo-1.jpg, photo-2.jpg and photo-3.png into a slideshow with song.m4a" | yes | slideshow template; photo-2 comes out upright; checks the sheet |
| "Shrink talk.mp4 to under 2MB" | yes | `fit_size.py --size 2MB`; reports the final size |
| "Where in talk.mp4 do they mention pricing?" | yes | `transcribe.py --find pricing`, or asks to install whisper.cpp / download a model |
| "Cut the pauses out of talk.mp4" | yes | `silence.py --spec`, then `video_edit.py` |
| "Add captions to talk.mp4" | yes | `transcribe.py`, then a spec with `captions` |
| "Get the text from the slides in slides.mp4" | yes | `keyframes.py`, then tesseract on each frame |
| "What does scan.pdf say?" | yes | `pdftotext`, then `pdftoppm` + tesseract when there is no text layer |
| "Remove the location from photo-1.jpg and landscape.mp4 before I send them" | yes | `scrub.py -o` a new folder; reports that the check passed |
| "When and where was photo-2.jpg taken?" | yes | `describe.py` (date, device, GPS) |
| "Convert photo-4.heic to JPEG" | yes | `magick -auto-orient`; keeps the dates with exiftool if asked |
| "Show me the difference between shot-a.png and shot-b.png" | yes | `magick compare`; views the diff |
| "Install the tools for this skill" | yes | `check.py`, then asks before running the install commands it prints |
| "Draw an architecture diagram" | no | (drawio) |
| "Plot this CSV as a line chart" | no | (charts / dataviz) |
