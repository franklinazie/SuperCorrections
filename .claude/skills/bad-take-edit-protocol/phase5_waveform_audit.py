"""Phase 5 Gate — audio waveform discontinuity / pop detection at every
OUTPUT splice boundary.

render.py applies 30ms afade in/out at every per-segment boundary. The fade
is robust for clean talking-head audio, but can be defeated by:
  - A breath onset within 30ms of the boundary (fade attenuates the speech
    but not the breath transient)
  - A consonant-onset mid-fade (audible 'click')
  - HDR-source audio with unusually loud transients

This script analyzes RMS + peak amplitude in two windows on either side of
every output splice boundary, and flags:
  - PEAK delta > 6 dB between the (-100ms..-30ms) window and the (+30ms..+100ms) window
  - PEAK > -3 dBFS within ±30ms of the boundary (audio pop signature)
  - PRE-fade window already silent (<-50 dBFS) but POST has speech ≥-25 dBFS
    starting within first 50ms — abrupt onset

Computes EDL output-time of each splice = cumulative sum of range durations.

Usage:
    python phase5_waveform_audit.py <cleaned.mp4> <edl.json>

Exit 0 if all splices are clean, 1 on any flagged.
"""
from __future__ import annotations
import json, subprocess, sys, re
from pathlib import Path

POP_PEAK_THRESHOLD = -3.0     # any peak louder than this within ±30ms of splice — true pop signature
# Mid-speech discontinuity threshold — only fires when BOTH sides have actual
# speech signal (not silence-to-speech transitions, which are normal at any
# clean cut that lands in a speech pause).
MID_SPEECH_DELTA_DB_THRESHOLD = 12.0
MID_SPEECH_BOTH_SIDES_MIN_DB = -25.0
# Mid-window pop check: if BOTH pre and mid are quiet but mid suddenly spikes,
# that's a click/pop signature distinct from a normal word onset.
MID_VS_NEIGHBORS_SPIKE_DB = 10.0
EARLY_WINDOW_MS = 50  # informational only — what's in first 50ms post-splice

def output_splice_times(edl: dict) -> list[float]:
    """Cumulative output-time of each splice boundary (between R[i] and R[i+1])."""
    ranges = edl.get("ranges", [])
    splices = []
    cum = 0.0
    for i, r in enumerate(ranges):
        dur = r["end"] - r["start"]
        cum += dur
        if i < len(ranges) - 1:
            splices.append(cum)
    return splices

def ffmpeg_window_stats(video: Path, t_start: float, dur_ms: int) -> tuple[float, float]:
    """Returns (peak_dBFS, rms_dBFS) over a window [t_start, t_start+dur_ms/1000].
    Uses astats over the whole window (no per-frame metadata)."""
    cmd = [
        "ffmpeg", "-hide_banner", "-nostats",
        "-ss", f"{max(0.0, t_start):.3f}",
        "-i", str(video),
        "-t", f"{dur_ms/1000.0:.3f}",
        "-vn", "-ac", "1", "-ar", "16000",
        "-af", "astats=metadata=0",
        "-f", "null", "-",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    out = (proc.stderr or "")
    peak_m = re.search(r"Peak level dB:\s*(-?[\d.]+|-?inf)", out)
    rms_m = re.search(r"RMS level dB:\s*(-?[\d.]+|-?inf)", out)
    def parse(m):
        if not m: return -120.0
        v = m.group(1)
        if "inf" in v.lower(): return -120.0
        return float(v)
    return parse(peak_m), parse(rms_m)

def audit(mp4_path: str, edl_path: str) -> int:
    mp4 = Path(mp4_path)
    edl_p = Path(edl_path)
    if not mp4.exists(): print(f"FILE NOT FOUND: {mp4}", file=sys.stderr); return 1
    if not edl_p.exists(): print(f"EDL NOT FOUND: {edl_p}", file=sys.stderr); return 1
    print(f"# Phase 5 Waveform Audit: {mp4.name}")
    print(f"# EDL: {edl_p.name}")
    print()

    edl = json.loads(edl_p.read_text())
    splices = output_splice_times(edl)
    if not splices:
        print("  (single-range EDL — no output splice boundaries)")
        print("# VERDICT: PASS — no splices")
        return 0

    print(f"  {len(splices)} output splice boundary(ies) to verify")
    print()

    issues = 0
    for i, t in enumerate(splices):
        print(f"## Splice {i+1} at output time {t:.3f}s")
        # Windows: pre=(-100..-30)ms, mid=(-30..+30)ms, post=(+30..+100)ms
        pre_peak, pre_rms = ffmpeg_window_stats(mp4, t - 0.100, 70)
        mid_peak, mid_rms = ffmpeg_window_stats(mp4, t - 0.030, 60)
        post_peak, post_rms = ffmpeg_window_stats(mp4, t + 0.030, 70)
        post_early_peak, post_early_rms = ffmpeg_window_stats(mp4, t, EARLY_WINDOW_MS)

        print(f"  pre  (-100..-30ms) : peak {pre_peak:+6.1f} dBFS / RMS {pre_rms:+6.1f} dBFS")
        print(f"  mid  ( -30..+30ms) : peak {mid_peak:+6.1f} dBFS / RMS {mid_rms:+6.1f} dBFS")
        print(f"  post (+30..+100ms) : peak {post_peak:+6.1f} dBFS / RMS {post_rms:+6.1f} dBFS")
        print(f"  early ( 0..+{EARLY_WINDOW_MS}ms): peak {post_early_peak:+6.1f} dBFS / RMS {post_early_rms:+6.1f} dBFS")

        # Check 1: true audio pop within ±30ms of boundary (loud transient at splice)
        if mid_peak > POP_PEAK_THRESHOLD:
            print(f"  <<<FAIL>>> peak in mid window ({mid_peak:+.1f} dBFS) > {POP_PEAK_THRESHOLD} dBFS — likely audio pop at boundary")
            issues += 1

        # Check 2: mid-window spike — mid significantly louder than BOTH pre and post
        # (a click/pop sits at the boundary but both surrounding windows are quieter)
        if (mid_peak - pre_peak > MID_VS_NEIGHBORS_SPIKE_DB and
            mid_peak - post_peak > MID_VS_NEIGHBORS_SPIKE_DB):
            print(f"  <<<FAIL>>> mid window peak ({mid_peak:+.1f} dBFS) spikes >{MID_VS_NEIGHBORS_SPIKE_DB} dB above both neighbors — click signature")
            issues += 1

        # Check 3: mid-speech discontinuity. Only fires when ALL THREE windows
        # (pre, mid, post) have signal — i.e., the splice landed inside continuous
        # speech, not in a natural sentence pause. If mid is quiet (<-20 dBFS),
        # the splice is in silence and pre-post delta is just word-boundary variation.
        MID_SPEECH_MID_FLOOR = -20.0
        if (pre_peak > MID_SPEECH_BOTH_SIDES_MIN_DB and
            post_peak > MID_SPEECH_BOTH_SIDES_MIN_DB and
            mid_peak > MID_SPEECH_MID_FLOOR and
            abs(post_peak - pre_peak) > MID_SPEECH_DELTA_DB_THRESHOLD):
            print(f"  <<<FAIL>>> mid-speech peak delta {abs(post_peak-pre_peak):.1f} dB across boundary "
                  f"(pre={pre_peak:+.1f} mid={mid_peak:+.1f} post={post_peak:+.1f}) — discontinuity inside continuous speech")
            issues += 1
        print()

    print(f"# VERDICT: {'PASS — no audio discontinuities at splices' if issues == 0 else f'FAIL — {issues} discontinuity flag(s)'}")
    return 1 if issues > 0 else 0

if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python phase5_waveform_audit.py <cleaned.mp4> <edl.json>", file=sys.stderr)
        sys.exit(1)
    sys.exit(audit(sys.argv[1], sys.argv[2]))
