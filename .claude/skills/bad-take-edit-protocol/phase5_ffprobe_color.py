"""Phase 5 Gate — HDR→SDR tonemap verification.

render.py applies a zscale+tonemap chain when the source is HLG (arib-std-b67)
or PQ (smpte2084). If the chain breaks (ffmpeg version drift, filter ordering
change, etc.), the output silently carries HDR transfer metadata in an 8-bit
container — players that honor the metadata render it oversaturated/blown.

This gate runs ffprobe on the rendered output and FAILS if:
  - color_transfer is anything other than bt709 / bt470bg / smpte170m / unknown
    (i.e., the output still claims HDR transfer when it should be SDR Rec.709)
  - color_primaries is bt2020 (HDR primaries leaked through)
  - pix_fmt is yuv420p10le or similar 10-bit (output should be 8-bit yuv420p)

Usage:
    python phase5_ffprobe_color.py <cleaned.mp4>

Exit 0 if SDR-clean, 1 if any HDR metadata leak.
"""
from __future__ import annotations
import json, subprocess, sys
from pathlib import Path

SDR_TRANSFERS_OK = {"bt709", "bt470bg", "smpte170m", "unknown", ""}
SDR_PRIMARIES_OK = {"bt709", "bt470bg", "smpte170m", "smpte240m", "unknown", ""}
SDR_PIXFMTS_OK = {"yuv420p", "yuvj420p", "yuv422p", "yuv444p"}

def ffprobe_stream(mp4_path: Path) -> dict:
    cmd = [
        "ffprobe", "-v", "error",
        "-select_streams", "v:0",
        "-show_entries", "stream=color_transfer,color_primaries,color_space,pix_fmt,codec_name,width,height",
        "-of", "json",
        str(mp4_path),
    ]
    r = subprocess.run(cmd, capture_output=True, text=True, check=True)
    data = json.loads(r.stdout)
    streams = data.get("streams", [])
    if not streams:
        raise RuntimeError("no video stream found in output")
    return streams[0]

def verify(mp4_path: str) -> int:
    mp4 = Path(mp4_path)
    if not mp4.exists():
        print(f"FILE NOT FOUND: {mp4}", file=sys.stderr)
        return 1
    print(f"# Phase 5 Color/Tonemap Gate: {mp4.name}")
    print()

    s = ffprobe_stream(mp4)
    transfer = (s.get("color_transfer") or "").lower()
    primaries = (s.get("color_primaries") or "").lower()
    space = (s.get("color_space") or "").lower()
    pixfmt = (s.get("pix_fmt") or "").lower()
    codec = s.get("codec_name") or ""
    w, h = s.get("width", "?"), s.get("height", "?")

    print(f"  codec        : {codec}")
    print(f"  resolution   : {w}x{h}")
    print(f"  pix_fmt      : {pixfmt}")
    print(f"  color_space  : {space}")
    print(f"  primaries    : {primaries}")
    print(f"  transfer     : {transfer}")
    print()

    issues = 0

    print("## Check 1: color_transfer is SDR")
    if transfer in SDR_TRANSFERS_OK:
        print(f"  PASS — '{transfer}' is SDR-safe")
    else:
        print(f"  <<<FAIL>>> color_transfer='{transfer}' — HDR transfer leaked into 8-bit output.")
        print(f"      Likely render.py tonemap chain did not apply. Players honoring this metadata")
        print(f"      will render oversaturated/blown. Re-render with tonemap chain verified.")
        issues += 1
    print()

    print("## Check 2: color_primaries is SDR")
    if primaries in SDR_PRIMARIES_OK:
        print(f"  PASS — '{primaries}' is SDR-safe")
    else:
        print(f"  <<<FAIL>>> color_primaries='{primaries}' — HDR primaries leaked.")
        issues += 1
    print()

    print("## Check 3: pix_fmt is 8-bit")
    if pixfmt in SDR_PIXFMTS_OK:
        print(f"  PASS — '{pixfmt}' is 8-bit")
    else:
        print(f"  <<<FAIL>>> pix_fmt='{pixfmt}' — output is not 8-bit. Re-render with -pix_fmt yuv420p.")
        issues += 1
    print()

    print(f"# VERDICT: {'PASS — output is SDR Rec.709' if issues == 0 else f'FAIL — {issues} issue(s), do NOT ship'}")
    return 1 if issues > 0 else 0

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python phase5_ffprobe_color.py <cleaned.mp4>", file=sys.stderr)
        sys.exit(1)
    sys.exit(verify(sys.argv[1]))
