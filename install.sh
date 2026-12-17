#!/usr/bin/env bash
# Install the media skill by copying it into an agent's skills directory.
#
#   ./install.sh all | claude | pi
#
# claude: ${CLAUDE_CONFIG_DIR:-~/.claude}/skills/media
# pi:     ${PI_CODING_AGENT_DIR:-~/.pi/agent}/skills/media
#
# An existing media skill at the target is replaced. Re-run after pulling
# to update. The single-purpose skills this one replaces (ffmpeg, ffprobe,
# magick, exiftool, tesseract, editly) are reported, and removed if you agree.
set -eu

src="$(cd "$(dirname "$0")" && pwd)/skills/media"
old_skills="ffmpeg ffprobe magick exiftool tesseract editly"

usage() {
  echo "usage: install.sh all|claude|pi" >&2
  exit 2
}

install_to() { # name skills-dir
  name=$1
  dir=$2
  dest=$dir/media
  mkdir -p "$dir"
  rm -rf "$dest"
  cp -R "$src" "$dest"
  rm -rf "$dest"/scripts/__pycache__
  chmod +x "$dest"/scripts/*.py
  echo "$name: installed to $dest"

  found=""
  for s in $old_skills; do
    [ -f "$dir/$s/SKILL.md" ] && found="$found $s"
  done
  if [ -n "$found" ]; then
    echo "$name: these older skills overlap with media and would trigger on the same requests:$found"
    if [ -t 0 ]; then
      printf "Remove them from %s? [y/N] " "$dir"
      read -r answer
      case "$answer" in
        y|Y|yes)
          for s in $found; do rm -rf "${dir:?}/$s"; done
          echo "$name: removed$found"
          ;;
        *) echo "$name: kept them; remove them later with: rm -r$(for s in $found; do printf ' %s' "$dir/$s"; done)" ;;
      esac
    else
      echo "$name: remove them with: rm -r$(for s in $found; do printf ' %s' "$dir/$s"; done)"
    fi
  fi
}

[ $# -eq 1 ] || usage
case "$1" in
  claude) targets="claude" ;;
  pi) targets="pi" ;;
  all) targets="claude pi" ;;
  *) usage ;;
esac

for t in $targets; do
  case "$t" in
    claude) install_to claude "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/skills" ;;
    pi) install_to pi "${PI_CODING_AGENT_DIR:-$HOME/.pi/agent}/skills" ;;
  esac
done

py=""
for cand in python3 python; do
  if "$cand" -c 'import sys; sys.exit(sys.version_info < (3, 8))' >/dev/null 2>&1; then
    py=$cand
    break
  fi
done

echo
if [ -z "$py" ]; then
  echo "Python 3.8 or later is required to run the skill's scripts"
  exit 1
fi
"$py" "$src/scripts/check.py"
