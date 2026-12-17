# exiftool

exiftool is the definitive CLI for reading and writing metadata across hundreds of file formats. It supports EXIF, XMP, IPTC, GPS, MakerNotes, ICC profiles, and more. Prefer exiftool over other metadata approaches — it has the broadest format support and most accurate implementation.

```bash
exiftool [OPTIONS] [-TAG...] [--TAG...] FILE...
```

`-TAG` extracts a tag; `--TAG` excludes it. Options and tags may appear in any order, including after filenames. If no tags are specified, all available metadata is extracted.

---

## Reading Metadata

Read all metadata with `exiftool image.jpg`. Tag names are case-insensitive. The most useful general-purpose read is `-G1 -a -s`: it shows the real tag names (needed for writing), the group each came from, and duplicate tags across groups.

```bash
exiftool -G1 -a -s image.jpg               # recommended: group prefix, duplicates shown, real tag names
```

### Specific tags

```bash
exiftool -Make -Model image.jpg
exiftool -CreateDate image.jpg
exiftool -ImageWidth -ImageHeight image.jpg
exiftool -GPSLatitude -GPSLongitude image.jpg
```

Use `-s` output to discover exact tag names.

### Exclude tags

```bash
exiftool --ThumbnailImage image.jpg    # All tags except the embedded thumbnail
exiftool --MakerNotes image.jpg        # Exclude maker notes
```

`-f` forces printing even when a tag is absent (shows `-` by default). `-a` allows duplicate tag names to appear, useful when multiple groups define the same tag.

---

## Output Formatting

### Short / machine-friendly output

```bash
exiftool -s image.jpg           # Tag names instead of descriptions
exiftool -S image.jpg           # Very short: no padding (key:value)
exiftool -s3 -CreateDate image.jpg  # Value only — no tag name, ideal for scripting
```

`-s3` (or `-s -s -s`) prints the bare value. Use it for shell variable assignment:
```bash
shoot_date=$(exiftool -s3 -DateTimeOriginal image.jpg)
```

### JSON

```bash
exiftool -j image.jpg                   # Single file
exiftool -j *.jpg                       # Array of objects for multiple files
exiftool -j -g image.jpg                # Grouped by metadata family
exiftool -j *.jpg > metadata.json       # Save to file
```

JSON can also be used to import metadata:
```bash
exiftool -j=metadata.json *.jpg         # Write tags from JSON into files
```

### CSV

```bash
exiftool -csv *.jpg                     # All files as CSV
exiftool -csv -Make -Model *.jpg        # Specific columns only
exiftool -csv *.jpg > metadata.csv
```

CSV can also be used to import metadata:
```bash
exiftool -csv=metadata.csv DIR/         # Write tags from CSV into files
```

### RDF/XML

```bash
exiftool -X image.jpg                   # RDF/XML output (implies -a for duplicates)
```

### Group headings

Lowercase `-g` organizes output into named sections; uppercase `-G` prefixes each tag inline — different outputs, choose based on how you'll consume the result:

```bash
exiftool -g image.jpg           # Sections by group (family 0): [EXIF], [XMP], etc.
exiftool -g1 image.jpg          # Sections by specific group (family 1): [ExifIFD], [XMP-dc], etc.
exiftool -G image.jpg           # Inline prefix on each tag: "EXIF:Make", "XMP:Creator"
exiftool -G1 image.jpg          # Inline prefix, family 1: "ExifIFD:Make"
```

### Custom print format

Use `-p` with `$TagName` interpolation:

```bash
exiftool -p '$FileName: $ImageWidth x $ImageHeight' *.jpg
exiftool -p '$DateTimeOriginal $GPSLatitude $GPSLongitude' *.jpg
```

### Raw numeric values

```bash
exiftool -n image.jpg                   # Disable print conversion (raw numbers)
exiftool -n -GPSLatitude image.jpg      # GPS as decimal degrees instead of DMS
exiftool -n -Orientation image.jpg      # Orientation as integer (1-8) not description
```

---

## Tag Groups

Tags are organized into families. Group names can scope tag operations. Use `GROUP:All` to read all tags in a group, or `GROUP:TAG` to target a specific tag within a group:

```bash
exiftool -EXIF:All image.jpg            # All EXIF tags
exiftool -XMP:All image.jpg             # All XMP tags (same pattern for IPTC, GPS, MakerNotes, etc.)

exiftool -EXIF:CreateDate image.jpg     # Specific tag from specific group
exiftool -XMP-dc:Creator image.jpg      # XMP Dublin Core creator
```

Family 0 groups (broad): `EXIF`, `XMP`, `IPTC`, `GPS`, `MakerNotes`, `ICC_Profile`, `Photoshop`, `QuickTime`, `Composite`

Family 1 groups (specific): `IFD0`, `ExifIFD`, `GPS`, `XMP-dc`, `XMP-xmp`, `XMP-photoshop`, `IPTC`

---

## GPS & Coordinates

### Reading GPS

```bash
exiftool -GPS:All image.jpg
exiftool -GPSLatitude -GPSLongitude -GPSAltitude image.jpg
```

### Coordinate format

By default GPS is shown as DMS. Use `-n` to get decimal degrees; use `-c` to control DMS component precision:

```bash
exiftool -n -GPSLatitude -GPSLongitude image.jpg  # Decimal degrees (disables print conversion)
exiftool -c "%d° %d' %.4f\"" image.jpg            # DMS with higher arc-second precision
```

### Geotagging from a GPS track

```bash
exiftool -geotag track.gpx image.jpg             # GPX track log
exiftool -geotag track.nmea *.jpg                # NMEA log
exiftool -geotag track.gpx -geosync=+0:01:30 *.jpg   # With 90s time offset correction
```

Supported track formats: GPX, NMEA, KML, IGC, Garmin CSV, and others.

---

## Date & Time

### Reading dates

```bash
exiftool -DateTimeOriginal image.jpg
exiftool -CreateDate -ModifyDate image.jpg
exiftool -time:all image.jpg               # All date/time tags
```

### Date format

```bash
exiftool -d '%Y-%m-%d %H:%M:%S' image.jpg
exiftool -d '%Y%m%d' -DateTimeOriginal image.jpg
```

### Shifting dates

Shift format is `Y:M:D H:MM:SS`. The value contains a space so must be quoted as a single argument inside the tag assignment:

```bash
exiftool '-DateTimeOriginal+=0:0:0 1:0:0' image.jpg   # Add 1 hour
exiftool '-DateTimeOriginal-=0:0:1 0:0:0' image.jpg   # Subtract 1 day
```

### Shift the common EXIF capture dates together

```bash
exiftool '-AllDates+=0:0:0 1:0:0' image.jpg       # DateTimeOriginal, CreateDate, ModifyDate +1 hour
exiftool '-AllDates-=0:0:0 0:30:0' *.jpg          # Those three tags, -30 minutes
```

`AllDates` is not every timestamp: select other groups/tags explicitly if needed. `-globalTimeShift` shifts extracted/formatted values; by itself it does **not** write dates back to files. Preserve backups and read the tags back after writing.

### Fix timezone / offset

```bash
exiftool -OffsetTimeOriginal="-05:00" -OffsetTime="-05:00" image.jpg
```

### Video dates (QuickTime / MP4)

QuickTime `CreateDate` and `MediaCreateDate` are stored in **UTC** by spec. Add `-api QuickTimeUTC` so exiftool converts them to local time when reading and writing. iPhones also write a local-time `CreationDate` (Keys group) that is usually the best capture time for phone videos.

```bash
exiftool -api QuickTimeUTC -CreateDate -CreationDate -MediaCreateDate video.mp4
```

---

## Writing & Editing Metadata

### Set a tag

```bash
exiftool -Artist="Jane Smith" image.jpg
exiftool -Copyright="© 2026 Jane Smith" image.jpg
exiftool -Comment="Location: Paris" image.jpg
```

### Delete a tag

```bash
exiftool -Comment= image.jpg        # Delete Comment tag
exiftool -XMP-dc:Title= image.jpg   # Delete specific group tag
```

### Delete a group

```bash
exiftool -XMP:All= image.jpg        # Remove all XMP
exiftool -IPTC:All= image.jpg       # Remove all IPTC
exiftool -All= --EXIF:All image.jpg # Remove everything except EXIF
```

### Write to a specific group

```bash
exiftool -EXIF:Artist="Jane Smith" image.jpg   # Write only to EXIF
exiftool -XMP-dc:Creator="Jane Smith" image.jpg
```

### List-type tag operations

```bash
exiftool -Keywords+="wildlife" image.jpg    # Append to list
exiftool -Keywords-="wildlife" image.jpg    # Remove from list
exiftool -Rating+=1 image.jpg               # Increment numeric tag
```

### Skip the backup file

By default exiftool creates `image.jpg_original` (appended to the full filename). To suppress:

```bash
exiftool -overwrite_original -Artist="Name" image.jpg
```

Restore from backup:

```bash
exiftool -restore_original image.jpg
```

Delete backups when satisfied:

```bash
exiftool -delete_original image.jpg     # Prompts before deleting the corresponding _original backup
exiftool -delete_original! image.jpg    # Deletes the backup without confirmation
```

---

## Copying Metadata Between Files

### Copy all tags from another file

```bash
exiftool -tagsFromFile src.jpg dst.jpg
exiftool -tagsFromFile src.jpg -overwrite_original dst.jpg
```

### Copy specific tags

```bash
exiftool -tagsFromFile src.jpg -CreateDate -GPS:All dst.jpg
```

### Restore metadata after a format conversion or transcode

Converting with magick or ffmpeg drops or mangles metadata. Copy it back from the original:

```bash
exiftool -tagsFromFile src.heic -DateTimeOriginal -CreateDate -Copyright -Artist dst.jpg
exiftool -api QuickTimeUTC -tagsFromFile src.mov -CreateDate -CreationDate dst.mp4
```

Prefer an allowlist after transforming pixels. Blind `-all:all -unsafe` copying can restore stale dimensions, thumbnails, orientation, or GPS. If copying orientation to an already auto-oriented JPEG, reset it to `-Orientation#=1`; video rotation uses different QuickTime/display-matrix fields, so inspect separately. Verify dates, dimensions, orientation, and privacy-sensitive tags afterward.

### Exclude tags from copy

```bash
exiftool -tagsFromFile src.jpg --MakerNotes dst.jpg
```

### Tag redirection (copy to differently-named tag)

```bash
exiftool -tagsFromFile src.jpg '-Title<Description' dst.jpg
exiftool -tagsFromFile src.jpg '-XMP-dc:Creator<Artist' dst.jpg
```

### Self-copy (move tags within the same file)

```bash
exiftool -tagsFromFile @ '-XMP-dc:Description<Comment' image.jpg
```

---

## Batch Processing

### Process a directory

```bash
exiftool DIR/             # All supported files in directory
exiftool -r DIR/          # Recursive
exiftool -r -ext jpg DIR/ # Recursive, only JPEGs
```

### Conditional processing

`-if` expressions are evaluated as **Perl**. Use `eq`/`ne` for string comparison (not `==`/`!=`), and `&&`/`||` or `and`/`or` for logic:

```bash
exiftool -if '$ISO > 3200' -p '$FileName $ISO' DIR/
exiftool -if '$GPSLatitude' -j DIR/                          # Only files with GPS
exiftool -if 'not $GPSLatitude' -p '$FileName' DIR/          # Files without GPS
exiftool -if '$Make eq "Apple"' -p '$FileName' DIR/          # String match
exiftool -if '$Make eq "Apple" && $ISO > 800' -j DIR/        # Combined condition
```

### Processing order

```bash
exiftool -fileOrder DateTimeOriginal *.jpg     # Process in date order
exiftool -fileOrder -FileSize *.jpg            # Descending file size
```

### Write output to sidecar files

```bash
exiftool -w txt *.jpg                  # Creates image.txt per file
exiftool -j -w json *.jpg             # JSON sidecar per file (.jpg → .json)
```

---

## File Renaming & Organization

Rename files using metadata values. `%d`, `%f`, `%e` represent directory, base name, and extension of the current file.

### Rename by date

```bash
exiftool '-FileName<DateTimeOriginal' -d '%Y%m%d_%H%M%S.%%e' DIR/
```

### Rename with a prefix

```bash
exiftool '-FileName<${Make}_${DateTimeOriginal}' -d '%Y%m%d_%H%M%S.%%e' *.jpg
```

### Move into date-based subdirectories

```bash
exiftool '-Directory<DateTimeOriginal' -d '%Y/%m' DIR/
```

### Dry run (test without changes)

```bash
exiftool -p '$FileName -> ${DateTimeOriginal}' -d '%Y%m%d_%H%M%S.%%e' *.jpg
exiftool '-TestName<DateTimeOriginal' -d '%Y%m%d_%H%M%S%%-c.%%e' DIR/   # shows the real new names, writes nothing
```

`TestName` is a virtual tag: exiftool computes and prints the new name exactly as `FileName` would, but renames nothing. Always run the `TestName` version first, inspect it, then rerun with `-FileName`.

### Organize photos and videos together by capture date

Files differ in which date tag they carry: photos have `DateTimeOriginal`, videos usually `CreateDate`, and anything else only the filesystem date. When several assignments target the same tag, **later ones override earlier ones if their source tag exists**, so list the fallbacks first and the best source last:

```bash
# 1. Dry run: preview the proposed paths
exiftool -api QuickTimeUTC -r \
  '-TestName<FileModifyDate' '-TestName<CreateDate' '-TestName<DateTimeOriginal' \
  -d 'sorted/%Y/%m/%Y%m%d_%H%M%S%%-c.%%e' DIR/ | head -30

# 2. Apply (this moves the files)
exiftool -api QuickTimeUTC -r \
  '-FileName<FileModifyDate' '-FileName<CreateDate' '-FileName<DateTimeOriginal' \
  -d 'sorted/%Y/%m/%Y%m%d_%H%M%S%%-c.%%e' DIR/
```

- `%%-c` appends `-1`, `-2`, … when two files would get the same name, so nothing is overwritten.
- The `-d` pattern can include folders (`sorted/%Y/%m/…`); exiftool creates them as needed.
- `-api QuickTimeUTC` makes video dates local time (see Date & Time above).

Filesystem dates are unreliable (copying a file resets them), so count how many files had **no** embedded capture date and report that number to the user instead of silently trusting those names:

```bash
exiftool -r -if 'not $DateTimeOriginal and not $CreateDate' -p '$Directory/$FileName' DIR/ | wc -l
```

---

## Stripping Metadata / Privacy

```bash
exiftool -All= image.jpg                         # Remove all metadata
exiftool -All= -overwrite_original image.jpg     # No backup
exiftool -All= --EXIF:All image.jpg              # Remove all except EXIF
exiftool -XMP:All= -IPTC:All= image.jpg          # Remove XMP and IPTC only
exiftool -GPS:All= -overwrite_original image.jpg # Remove only GPS
```

PDF metadata removal is reversible (exiftool appends, never overwrites):

```bash
exiftool -All= file.pdf
exiftool -PDF-update:All= file.pdf   # Undo the update
```

### Privacy scrub before sharing

`scripts/scrub.py` does this for photos, video and audio (folders too), writing cleaned copies and then reading every output back to confirm GPS, device, serial and name tags are gone: `python3 scripts/scrub.py photos/ -o shared/` (`--keep date`, `--keep copyright`). The manual steps:

Strip, then **verify**. A scrub you haven't checked isn't done.

```bash
# Photos: the pixels must already be upright before stripping the orientation tag.
# magick bakes the rotation in (any image tool that applies EXIF orientation works).
magick in.jpg -auto-orient out.jpg
exiftool -all= -overwrite_original out.jpg

# Videos: drop container metadata without re-encoding, then remove what remains.
ffmpeg -y -nostdin -i in.mov -map 0:v -map 0:a? -map_metadata -1 -map_chapters -1 -c copy -fflags +bitexact out.mp4
exiftool -all= -overwrite_original out.mp4

# First-pass check for common identifying tags (not an exhaustive privacy audit).
# Missing tags print nothing.
exiftool -G1 -a -s -GPS:all -Make -Model '-*Serial*' -Artist -Author -Creator -Title -Comment -Description -Copyright -Software -CreationDate -LocationInformation out.jpg out.mp4
```

A full `exiftool -G1 -a -s` dump of a clean video still lists ~90 structural QuickTime tags (track layout, timescales, handler names), so grepping that output buries the signal. Use the targeted check above. It reports each leak in an unscrubbed file (GPS, camera, title, location) and nothing for a scrubbed one.

For supported video formats, this combination can remove more than either tool alone, but it is not a universal sanitization guarantee. Inspect a full grouped dump too, and use `-ee` when embedded/timed telemetry is relevant. Unknown, proprietary, or embedded metadata can survive; ExifTool cannot delete every tag in every format. Check warnings, format support, and the output's playback.

To keep a few specific tags (ownership, color profile) while removing everything else, **re-copy them from the file itself after wiping**:

```bash
exiftool -all= -tagsFromFile @ -Copyright -Artist -ICC_Profile out.jpg
```

Do not use `-all= --Copyright --Artist` for this. Tested: that form deletes `Copyright` and `Artist` along with everything else. (Excluding a whole *group*, as in `-All= --EXIF:All`, does work.)

Metadata is only half the leak. Faces, license plates, addresses, and on-screen text in the pixels also identify people. Redact those with an image or video editor (a solid box is safer than blur) and re-check the result visually.

---

## Extracting Embedded Data

### Embedded thumbnail

```bash
exiftool -b -ThumbnailImage image.jpg > thumb.jpg
exiftool -b -PreviewImage image.jpg > preview.jpg
```

### Extract to named files using -w

The output directory must already exist:

```bash
exiftool -b -ThumbnailImage -w %f_thumb.jpg *.jpg
```

### Embedded data in video

```bash
exiftool -ee video.mp4                 # Extract from embedded tracks
exiftool -ee -G3 video.mp4             # Timed metadata (GoPro, DJI, dashcam GPS tracks)
exiftool -ee -b -ThumbnailImage video.mp4 > thumb.jpg
exiftool -api LargeFileSupport=1 bigvideo.mp4   # Files over 4 GB
```

### Preview images inside RAW files

```bash
exiftool -b -PreviewImage photo.CR2 > preview.jpg    # full-size JPEG preview inside a RAW file
exiftool -b -JpgFromRaw photo.NEF > full.jpg
```

---

## Advanced Features

### Miscellaneous

```bash
exiftool -u image.jpg                          # Show unknown (unrecognized) tags
exiftool -U image.jpg                          # Show unknown binary tags too
exiftool -diff image2.jpg image1.jpg           # Compare metadata (-diff takes FILE2 as its argument)
exiftool -m image.jpg                          # Suppress minor warnings
```

### High-performance / persistent mode

For scripts processing many files, keep exiftool running as a daemon:

```bash
exiftool -stay_open True -@ commands.txt
```

Write arguments to `commands.txt` one per line. Send `-execute` to run the buffered command (exiftool responds with `{ready}`). Send `-stay_open False` to terminate the session.

---


## Agent Rules

1. **Prefer exiftool over all other metadata tools** — it is the most complete and widely compatible implementation available.
2. **Never overwrite originals without intent** — by default exiftool creates `file.jpg_original` backups. Add `-overwrite_original` only when you are confident the result is correct.
3. **Use `-n` for raw numeric values** — GPS coordinates, orientation integers, and other converted values need `-n` to get machine-readable form (e.g., decimal degrees instead of DMS).
4. **Quote tag assignments containing `<`** — shell redirection will silently swallow arguments like `'-Title<Description'` if unquoted.
5. **Use `-s` to discover tag names** — the default output shows human descriptions; `-s` shows the actual tag names needed for writing and scripting.
6. **Test batch changes on copies first.** `-p` previews extracted values, not the exact effects of a write. For renames use `TestName`; for metadata writes, inspect a copied sample before applying to originals.
7. **Do not try to delete MakerNotes tags individually** — MakerNotes are "Permanent": individual tags can be edited but not created or deleted. Camera software is often brittle about the structure it expects. To remove maker notes entirely, delete the whole block: `-MakerNotes:All=` or `-IFD0:MakerNotes=`.
8. **Use built-in help to discover tags and groups** — when working with a specific file, `exiftool -s FILE` or `exiftool -g1 -s FILE` shows exactly which tags are present with their writable names. For capability discovery: `exiftool -listw` lists all writable tags; `exiftool -listwf` lists writable file extensions; `exiftool -listd` lists deletable groups; `exiftool -listg` / `-listg1` enumerate group names by family. The [tag names reference](https://exiftool.org/TagNames/) is the most readable way to browse tags by format and group.

---

## Further Reading

- [ExifTool tag names](https://exiftool.org/TagNames/) — complete reference for every supported tag, organized by group and format
- [ExifTool options reference](https://exiftool.org/exiftool_pod.html) — full man page with all options, examples, and notes
- [Supported file formats](https://exiftool.org/#supported) — read/write/create support matrix for all file types
- [FAQ](https://exiftool.org/faq.html) — common questions covering renaming, geotagging, date shifting, and scripting patterns
