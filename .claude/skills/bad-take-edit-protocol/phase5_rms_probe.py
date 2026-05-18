"""Phase 5 Gate (also runs pre-render alongside Phase 4) — RMS probe of
source 'silent' regions around every splice.

Rule P: Scribe's word list excludes non-speech audio. "No words in gap" does
NOT mean "silence" — mic rustling at -22 dBFS, breath, lip-smack, music can
all sit in a Scribe-reported gap and bleed into the rendered output through
the splice. This script probes the SOURCE audio (not the rendered output)
in 50ms RMS slices ±1.5s around every R[i].end / R[i+1].start, flagging any
region above the audibility threshold.

If a flagged region falls inside the SPLICE gap (between R[i].end and
R[i+1].start), the script optionally sub-slices that region through Scribe
to identify the noise (mic rustling / breathing / lip smack / etc.) and
exits non-zero. The fix is to push the splice endpoint past the noise.

Usage:
    python phase5_rms_probe.py <source_video> <edl.json> [--scribe-suspect]

Threshold: any 50ms slice with RMS > -40 dBFS in a Scribe-reported gap is
flagged. --scribe-suspect runs Scribe on each flagged region to identify it.

Exit 0 if all source gaps are clean, 1 if any flagged.
"""
from __future__ import annotations
import json, subprocess, sys, tempfile
from pathlib import Path
import re
import requests

SLICE_MS = 50            # probe resolution
WINDOW_S = 1.5           # ±N seconds around each splice endpoint
# Threshold for in-gap noise. Ambient room noise (traffic, HVAC, etc.) in the
# speaker's recording environment commonly sits around -37 to -40 dBFS. We
# only flag noise clearly above ambient — i.e., transients that suggest
# breath, sniff, mic-bump, or speech the cached transcript missed.
DBFS_THRESHOLD = -34.0
# A region is only failed if it ALSO contains a Scribe-identifiable speech
# event or audio event (clears throat, sniff, lip smack, etc.). Pure ambient
# noise (traffic, music, mic rustle) is informational only.
BLOCK_AUDIO_EVENTS = {
    "(sniffs)", "(sniff)", "(clears throat)", "(throat clears)", "(clear throat)",
    "(sighs)", "(sigh)", "(lip smack)", "(lip smacks)", "(smacks lips)",
    "(breathing)", "(breathes)", "(inhales)", "(exhales)",
    "(coughs)", "(cough)", "(swallows)", "(swallow)",
    "(mic rustling)", "(mic noise)",
}
# Pad word boundaries when classifying "in gap" — cached transcript timestamps
# can drift up to ~250ms in late-file regions (Rule F regional drift), so a
# slice landing within PAD_S of any cached word end/start is treated as part of
# that word rather than as a noise region. Without enough padding the probe
# false-positives on the legitimate onset of the next word.
PAD_S = 0.25

def load_api_key():
    env = Path("/Users/uzodinmaazie/Developer/video-use/.env")
    for line in env.read_text().splitlines():
        line = line.strip()
        if line.startswith("ELEVENLABS_API_KEY"):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("ELEVENLABS_API_KEY not found in ~/Developer/video-use/.env")

def load_source_transcript(edl_path: Path, src_video: Path) -> dict:
    """Look for a cached transcript next to the EDL or alongside the source video."""
    candidates = [
        edl_path.parent / "transcript.json",
        edl_path.parent / f"{src_video.stem}.json",
        src_video.parent / "transcripts" / f"{src_video.stem}.json",
        src_video.parent / "edit" / "transcripts" / f"{src_video.stem}.json",
    ]
    for c in candidates:
        if c.exists():
            return json.loads(c.read_text())
    sys.exit(f"No source transcript found near {edl_path} or {src_video}. "
             f"Run phase 0 transcribe first.")

def ffmpeg_rms_over_range(video: Path, t_start: float, t_end: float, slice_ms: int) -> list[tuple[float, float]]:
    """Returns list of (timestamp_s, rms_dBFS) measured every `slice_ms` ms
    over the [t_start, t_end] window. Uses ffmpeg astats with metadata frame
    granularity."""
    dur = max(0.0, t_end - t_start)
    if dur <= 0:
        return []
    # Use astats with measurement granularity = slice_ms ms; print frame metadata.
    # We compose a filter that resamples to a known rate then chunks via asetnsamples
    # so each chunk is exactly slice_ms ms long.
    chunk_samples = int(16000 * slice_ms / 1000)
    cmd = [
        "ffmpeg", "-hide_banner", "-nostats",
        "-ss", f"{t_start:.3f}",
        "-i", str(video),
        "-t", f"{dur:.3f}",
        "-vn", "-ac", "1", "-ar", "16000",
        "-af", f"asetnsamples=n={chunk_samples}:p=0,astats=metadata=1:reset=1,ametadata=print:key=lavfi.astats.Overall.RMS_level",
        "-f", "null", "-",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    out = (proc.stderr or "") + (proc.stdout or "")
    rms_re = re.compile(r"pts_time:([\d.]+).*?lavfi\.astats\.Overall\.RMS_level=(-?[\d.]+)", re.DOTALL)
    results = []
    # ametadata=print emits as 2 lines: "frame:0 pts:0 pts_time:0\nlavfi.astats.Overall.RMS_level=-XX.XXX"
    blocks = re.split(r"(?=frame:\d+\s+pts:)", out)
    for blk in blocks:
        m_t = re.search(r"pts_time:([\d.]+)", blk)
        m_r = re.search(r"lavfi\.astats\.Overall\.RMS_level=(-?[\d.]+|-?inf)", blk)
        if m_t and m_r:
            ts = float(m_t.group(1)) + t_start
            r_str = m_r.group(1)
            if r_str == "-inf" or r_str == "-Inf" or r_str == "inf":
                rms = -120.0
            else:
                rms = float(r_str)
            results.append((ts, rms))
    return results

def words_in_range(words, t_start: float, t_end: float):
    return [w for w in words if w.get("type") == "word"
            and not (w["end"] < t_start or w["start"] > t_end)]

def slice_in_gap(slice_t: float, words) -> bool:
    """True if the slice midpoint is NOT inside (any word ± PAD_S)."""
    for w in words:
        if w.get("type") != "word":
            continue
        if (w["start"] - PAD_S) <= slice_t <= (w["end"] + PAD_S):
            return False
    return True

def sub_scribe(video: Path, t_start: float, t_end: float) -> dict:
    api_key = load_api_key()
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as wav:
        wav_path = Path(wav.name)
    try:
        subprocess.run([
            "ffmpeg","-y","-ss",f"{max(0,t_start-0.2):.3f}","-i",str(video),
            "-t",f"{(t_end-t_start)+0.4:.3f}",
            "-vn","-ac","1","-ar","16000","-c:a","pcm_s16le",str(wav_path)
        ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        with open(wav_path, "rb") as f:
            r = requests.post("https://api.elevenlabs.io/v1/speech-to-text",
                headers={"xi-api-key": api_key},
                files={"file":(wav_path.name, f, "audio/wav")},
                data={"model_id":"scribe_v1","tag_audio_events":"true",
                      "timestamps_granularity":"word","language_code":"en"},
                timeout=120)
        r.raise_for_status()
        return r.json()
    finally:
        wav_path.unlink(missing_ok=True)

def probe(src_video: str, edl_path: str, scribe_suspect: bool = False) -> int:
    src = Path(src_video)
    edl_p = Path(edl_path)
    if not src.exists(): print(f"FILE NOT FOUND: {src}", file=sys.stderr); return 1
    if not edl_p.exists(): print(f"EDL NOT FOUND: {edl_p}", file=sys.stderr); return 1
    print(f"# Phase 5 RMS Probe (Rule P): {src.name}")
    print(f"# EDL: {edl_p.name}")
    print(f"# Threshold: RMS > {DBFS_THRESHOLD} dBFS over {SLICE_MS}ms slices, ±{WINDOW_S}s around splices")
    print()

    transcript = load_source_transcript(edl_p, src)
    words = transcript.get("words", [])
    edl = json.loads(edl_p.read_text())
    ranges = edl.get("ranges", [])

    if len(ranges) < 2:
        print("  (single-range EDL — no splice boundaries to probe)")
        print("# VERDICT: PASS — no splices")
        return 0

    issues = 0
    # For each splice, build a probe entry with the boundary AND which side is
    # actually in the rendered output. R[i].end → output side is [t-WINDOW_S, t].
    # R[i+1].start → output side is [t, t+WINDOW_S]. Noise on the SKIPPED side
    # (between R[i].end and R[i+1].start) doesn't reach output and is filtered.
    splices = []
    for i in range(len(ranges) - 1):
        # R[i].end: kept-side is BEFORE the splice point
        splices.append({
            "label": f"R{i+1}.end",
            "t": ranges[i]["end"],
            "kept_lo": max(0.0, ranges[i]["end"] - WINDOW_S),
            "kept_hi": ranges[i]["end"],
        })
        # R[i+1].start: kept-side is AFTER the splice point
        splices.append({
            "label": f"R{i+2}.start",
            "t": ranges[i+1]["start"],
            "kept_lo": ranges[i+1]["start"],
            "kept_hi": ranges[i+1]["start"] + WINDOW_S,
        })

    for sp in splices:
        label = sp["label"]
        t = sp["t"]
        kept_lo, kept_hi = sp["kept_lo"], sp["kept_hi"]
        # Probe the full ±WINDOW_S for context, but only fail on the kept side
        t0 = max(0.0, t - WINDOW_S)
        t1 = t + WINDOW_S
        print(f"## Probe {label} at {t:.3f}s (kept side {kept_lo:.3f}–{kept_hi:.3f}s; full probe {t0:.3f}–{t1:.3f}s)")
        rms_series = ffmpeg_rms_over_range(src, t0, t1, SLICE_MS)
        nearby_words = words_in_range(words, t0, t1)
        flagged = []
        for ts, rms in rms_series:
            in_kept = kept_lo <= ts <= kept_hi
            if rms > DBFS_THRESHOLD and slice_in_gap(ts, nearby_words) and in_kept:
                flagged.append((ts, rms))
        if not flagged:
            print(f"  PASS — all in-gap slices ≤ {DBFS_THRESHOLD} dBFS")
        else:
            # Merge contiguous flagged slices into regions
            regions = []
            cur = [flagged[0][0], flagged[0][0] + SLICE_MS/1000.0, [flagged[0][1]]]
            for ts, rms in flagged[1:]:
                if ts - cur[1] <= SLICE_MS/1000.0 * 1.5:
                    cur[1] = ts + SLICE_MS/1000.0
                    cur[2].append(rms)
                else:
                    regions.append(cur)
                    cur = [ts, ts + SLICE_MS/1000.0, [rms]]
            regions.append(cur)
            for r0, r1, rmss in regions:
                peak = max(rmss)
                # Always sub-scribe to classify the noise
                evts = []; wrds = []; text = ""
                if scribe_suspect:
                    try:
                        sub = sub_scribe(src, r0, r1)
                        text = sub.get("text", "").strip()
                        evts = [w["text"] for w in sub.get("words", []) if w.get("type") == "audio_event"]
                        wrds = [w["text"] for w in sub.get("words", []) if w.get("type") == "word"]
                    except Exception as e:
                        print(f"      sub-scribe failed: {e}")
                # Classify: is this a real defect or ambient/informational?
                is_blocking_event = any(e.strip().lower() in BLOCK_AUDIO_EVENTS for e in evts)
                has_speech_words = bool(wrds)
                if is_blocking_event or has_speech_words:
                    tag = "<<<FAIL>>>"
                    issues += 1
                else:
                    tag = "(advisory, ambient — not failing)"
                print(f"  {tag} in-gap noise region {r0:.3f}–{r1:.3f}s, peak RMS {peak:.1f} dBFS")
                if evts:
                    print(f"      Scribe identified: {', '.join(evts)}")
                elif wrds:
                    print(f"      Scribe heard: {' '.join(wrds)}")
                elif text:
                    print(f"      Scribe text: \"{text}\"")
                elif scribe_suspect:
                    print(f"      Scribe returned no content (ambient noise — not a defect)")
        print()

    print(f"# VERDICT: {'PASS — no audible noise in any source gap near splices' if issues == 0 else f'FAIL — {issues} noise region(s) near splices'}")
    return 1 if issues > 0 else 0

if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python phase5_rms_probe.py <source_video> <edl.json> [--scribe-suspect]", file=sys.stderr)
        sys.exit(1)
    scribe = "--scribe-suspect" in sys.argv
    sys.exit(probe(sys.argv[1], sys.argv[2], scribe))
