"""Phase 2 tight-window re-transcribe — MANDATORY before trusting any splice endpoint.

Usage:
    python phase2_tight_window.py <source_seekable.mp4> <start_seconds> <end_seconds>

  or for multiple windows (one per line: start,end):
    python phase2_tight_window.py <source_seekable.mp4> --batch <windows.txt>

Outputs trusted word-level timestamps for the requested window. Prints:
  - Word start→end with duration
  - Inter-word gaps
  - <<<GAP>>> flag if gap >200ms (potential cut point)
  - <<<LONG>>> flag if word duration >500ms (potential hidden pause)

Use these timestamps in the EDL `reason` field. Never finalize a splice
endpoint without running this on both sides of the splice.
"""
from __future__ import annotations
import json, subprocess, sys, tempfile
from pathlib import Path
import requests

def load_api_key():
    env = Path("/Users/uzodinmaazie/Developer/video-use/.env")
    for line in env.read_text().splitlines():
        line = line.strip()
        if line.startswith("ELEVENLABS_API_KEY"):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("ELEVENLABS_API_KEY not found")

def tight_window(src: str, t0: float, t1: float):
    api_key = load_api_key()
    dur = t1 - t0
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as wav:
        wav_path = Path(wav.name)
    try:
        subprocess.run(["ffmpeg","-y","-ss",str(t0),"-t",str(dur),"-i",str(src),
                        "-vn","-ac","1","-ar","16000","-c:a","pcm_s16le",str(wav_path)],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        with open(wav_path, "rb") as f:
            r = requests.post("https://api.elevenlabs.io/v1/speech-to-text",
                headers={"xi-api-key": api_key},
                files={"file":(wav_path.name, f, "audio/wav")},
                data={"model_id":"scribe_v1","tag_audio_events":"true",
                      "timestamps_granularity":"word","language_code":"en"},
                timeout=180)
        r.raise_for_status()
        return r.json()
    finally:
        wav_path.unlink(missing_ok=True)

def report(src: str, t0: float, t1: float):
    result = tight_window(src, t0, t1)
    words = [w for w in result.get("words", []) if w.get("type") == "word"]
    print(f"\n# Tight-window: {Path(src).name} [{t0:.3f}→{t1:.3f}]  ({len(words)} words)")
    prev = 0
    for w in words:
        abs_s = w["start"] + t0
        abs_e = w["end"] + t0
        gap = (w["start"] - prev) * 1000 if prev else 0
        wdur = (w["end"] - w["start"]) * 1000
        mark_gap = " <<<GAP" if gap > 200 else ""
        mark_long = " <<<LONG" if wdur > 500 else ""
        print(f"  {abs_s:>7.3f}→{abs_e:>7.3f}  dur={wdur:>4.0f}ms  gap={gap:>5.0f}ms  {w['text']!r}{mark_gap}{mark_long}")
        prev = w["end"]

if __name__ == "__main__":
    if len(sys.argv) == 4:
        src, t0, t1 = sys.argv[1], float(sys.argv[2]), float(sys.argv[3])
        report(src, t0, t1)
    elif len(sys.argv) == 4 and sys.argv[2] == "--batch":
        src = sys.argv[1]
        windows_file = sys.argv[3]
        for line in open(windows_file):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            t0, t1 = [float(x) for x in line.split(",")]
            report(src, t0, t1)
    else:
        print("Usage: python phase2_tight_window.py <source.mp4> <start_sec> <end_sec>", file=sys.stderr)
        print("  or:  python phase2_tight_window.py <source.mp4> --batch <windows.txt>", file=sys.stderr)
        sys.exit(1)
