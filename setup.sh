#!/usr/bin/env bash
# Super Correction — one-time setup. Idempotent; safe to re-run.
set -euo pipefail
cd "$(dirname "$0")"
ROOT="$(pwd)"
VIDEO_USE_REPO="https://github.com/browser-use/video-use"
VIDEO_USE_PIN="87f00c6"   # pinned for reproducible renders/transcribes

say(){ printf "\033[1;36m[setup]\033[0m %s\n" "$*"; }
die(){ printf "\033[1;31m[setup] FAIL:\033[0m %s\n" "$*" >&2; exit 1; }

# 1. system deps
command -v ffmpeg  >/dev/null || die "ffmpeg not found. macOS: brew install ffmpeg | Debian: sudo apt install ffmpeg"
command -v ffprobe >/dev/null || die "ffprobe not found (ships with ffmpeg)."
command -v git     >/dev/null || die "git not found."
PY="$(command -v python3 || true)"; [ -n "$PY" ] || die "python3 not found (need >=3.10)."
"$PY" - <<'P' || die "Python >=3.10 required."
import sys; raise SystemExit(0 if sys.version_info[:2]>=(3,10) else 1)
P
say "system deps OK (ffmpeg, ffprobe, git, python3)"

# 2. python venv + deps
[ -d .venv ] || { say "creating .venv"; "$PY" -m venv .venv; }
# shellcheck disable=SC1091
source .venv/bin/activate
say "installing python deps"
pip -q install --upgrade pip >/dev/null
pip -q install -r requirements.txt

# 3. vendor video-use (render + Scribe transcribe engine) at a pinned commit
if [ ! -d vendor/video-use/.git ]; then
  say "cloning video-use @ ${VIDEO_USE_PIN}"
  mkdir -p vendor
  git clone --quiet "$VIDEO_USE_REPO" vendor/video-use
fi
git -C vendor/video-use fetch --quiet --depth 50 origin || true
git -C vendor/video-use checkout --quiet "$VIDEO_USE_PIN" 2>/dev/null || \
  say "WARN: pin ${VIDEO_USE_PIN} not found; staying on default branch"
pip -q install -r requirements.txt   # video-use shares the same deps

# 4. .env
[ -f .env ] || { cp .env.example .env; say "created .env — add your ELEVENLABS_API_KEY"; }

# 5. preflight (run under the venv we just built; exit 2 = ready-but-needs-key)
say "running preflight..."
set +e
.venv/bin/python scripts/preflight.py
pf=$?
set -e
[ "$pf" -eq 1 ] && die "preflight failed — see messages above."

cat <<DONE

\033[1;32m[setup] DONE.\033[0m
  1. Put your ELEVENLABS_API_KEY in:  ${ROOT}/.env
  2. Drop raw videos (.MOV/.mp4) into: ${ROOT}/input/
  3. Open this folder in Claude Code and say:  run super correction
  4. Cleaned videos land in:           ${ROOT}/output/

  Re-check anytime:  .venv/bin/python scripts/preflight.py
DONE
