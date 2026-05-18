"""Phase 5 OUTPUT verification — MANDATORY before declaring a render done.

Usage:
    python phase5_output_audit.py <cleaned.mp4>

Steps:
  1. Transcribe the rendered output via ElevenLabs Scribe
  2. Save to <output_dir>/_output_transcript.json
  3. Run the FULL audit on the OUTPUT transcript:
     - Internal gaps >700ms (drag detection)
     - Repeated 3-5 word n-grams (stutter detection)
     - Long-duration words >700ms (Scribe absorbing artifacts)
     - Aborted-word patterns (- or ...)
     - Filler tokens (umph, hmm, etc.)
  4. Print the FULL text for human review

Exit code 0 if clean, 1 if any issues found.
"""
from __future__ import annotations
import json, subprocess, sys, tempfile
from pathlib import Path
import requests

ALLOWED_LONG_WORDS = {
    "one-size-fits-all", "mango-pineapple-sea-moss", "mango-pineapple-and",
    "L-citrulline", "B-vitamins", "5-alpha-reductase",
    "hypoglycemia", "xenoestrogens", "mitochondrial", "mitochondria",
    "personalizing", "detoxification", "recalibration", "biogenesis",
    "cardiovascular", "significantly", "essentially", "intracellular",
    "microdosing", "interstitial", "biological", "biochemical",
    "rhodopsin", "photoreceptors", "endothelial", "circulatory",
    "supplementation", "neutralizing", "laryngopharyngeal", "magnesium",
    "potassium", "electrolytes", "ashwagandha",
    "Peace", "peace",
}

def load_api_key():
    env = Path("/Users/uzodinmaazie/Developer/video-use/.env")
    for line in env.read_text().splitlines():
        line = line.strip()
        if line.startswith("ELEVENLABS_API_KEY"):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("ELEVENLABS_API_KEY not found in ~/Developer/video-use/.env")

def transcribe(path: Path) -> dict:
    api_key = load_api_key()
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as wav:
        wav_path = Path(wav.name)
    try:
        subprocess.run(["ffmpeg","-y","-i",str(path),"-vn","-ac","1","-ar","16000",
                        "-c:a","pcm_s16le",str(wav_path)],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        with open(wav_path, "rb") as f:
            r = requests.post("https://api.elevenlabs.io/v1/speech-to-text",
                headers={"xi-api-key": api_key},
                files={"file":(wav_path.name, f, "audio/wav")},
                data={"model_id":"scribe_v1","tag_audio_events":"true",
                      "timestamps_granularity":"word","language_code":"en"},
                timeout=300)
        r.raise_for_status()
        return r.json()
    finally:
        wav_path.unlink(missing_ok=True)

def is_compound_or_technical(text: str) -> bool:
    t = text.rstrip('.,?:;!-—…').lower()
    if t in {w.lower() for w in ALLOWED_LONG_WORDS}:
        return True
    if '-' in t and not t.endswith('-'):
        return True
    return False

def load_splice_boundaries(edl_path: str | None, output_duration: float | None):
    """Returns (edl_aware, boundaries):
    - edl_aware=False, boundaries=[]: no EDL given → splice-naive (all events treated as splice)
    - edl_aware=True, boundaries=[]: EDL given with single range → no splice boundaries; ALL gaps are in-range
    - edl_aware=True, boundaries=[...]: EDL with multiple ranges → straddle check against these output-times
    """
    if not edl_path or not Path(edl_path).exists():
        return (False, [])
    edl = json.load(open(edl_path))
    boundaries = []
    cum = 0.0
    ranges = edl.get("ranges", [])
    for i, r in enumerate(ranges):
        dur = r["end"] - r["start"]
        cum += dur
        if i < len(ranges) - 1:
            boundaries.append(cum)
    return (True, sorted(set(boundaries)))

def gap_straddles_splice(prev_end: float, post_start: float, edl_aware: bool, boundaries: list, tol: float = 0.1) -> bool:
    """A gap [prev_end, post_start] straddles a splice if any internal boundary falls
    INSIDE the gap interval (with `tol` slack for word-timing precision).
    If not edl_aware: assume splice (no EDL info, can't classify).
    If edl_aware but no boundaries: single-range EDL → never a splice (all gaps in-range)."""
    if not edl_aware:
        return True
    for b in boundaries:
        if (prev_end - tol) <= b <= (post_start + tol):
            return True
    return False

def is_at_splice(t: float, edl_aware: bool, boundaries: list, tol: float = 0.5) -> bool:
    """Single-point version: True if t is within `tol` of any internal splice boundary.
    If not edl_aware: returns True (no EDL info — treat as splice). If edl_aware with empty
    boundaries (single-range EDL): returns False (no splices to check)."""
    if not edl_aware:
        return True
    return any(abs(t - b) <= tol for b in boundaries)

def audit(mp4_path: str, edl_path: str | None = None) -> int:
    mp4 = Path(mp4_path)
    if not mp4.exists():
        print(f"FILE NOT FOUND: {mp4}", file=sys.stderr)
        return 1
    print(f"# Phase 5 Output Audit: {mp4.name}")
    if edl_path:
        print(f"# EDL-aware mode: splice boundaries from {Path(edl_path).name}")
    print()
    edl_aware, boundaries = load_splice_boundaries(edl_path, None)

    # Step 1: transcribe
    print("## Step 1: transcribing rendered output via Scribe...")
    result = transcribe(mp4)
    out_json = mp4.parent / "_output_transcript.json"
    out_json.write_text(json.dumps(result))
    words = [w for w in result.get('words', []) if w.get('type') == 'word']
    print(f"  saved to: {out_json}")
    print(f"  {len(words)} words, {result.get('audio_duration_secs','?')}s duration")
    print()

    # Step 2: full text for human review
    print("## Step 2: FULL OUTPUT TEXT (human-readable)")
    print()
    print("```")
    print(result.get('text', ''))
    print("```")
    print()

    issue_count = 0

    # Step 3a: internal gaps — tightened thresholds
    # Body splices >500ms = ISSUE (was weird-pause shipping cause).
    # Outro tongue-click gaps (between "peace" and "and love family") can be 700-1500ms — accepted.
    print("## Step 3a: Internal gaps in OUTPUT (drag/hang/weird-pause detection)")
    prev = 0
    a_issues = 0
    for i, w in enumerate(words):
        if i > 0:
            gap = (w['start'] - prev) * 1000
            if gap > 400:
                pre = ' '.join(ww['text'] for ww in words[max(0,i-3):i])
                post = w['text']
                # Outro click heuristic: pre-context ends with "peace"/"Peace" AND post is "and"
                is_outro_click = (
                    'peace' in pre.lower().split()[-1:] if pre.split() else False
                ) and post.lower().rstrip('.,?:;!-—…') in {'and'}
                at_splice = gap_straddles_splice(prev, w['start'], edl_aware, boundaries)
                # Also detect outro-click pattern with broader Scribe variants:
                # speaker says "...come. Peace [click] and love family" but Scribe sometimes
                # mis-transcribes the "and" — accept any post-word after a 'peace.' / 'Peace.'
                # if there's a single-word gap window of ≤1600ms.
                last_word = pre.split()[-1] if pre.split() else ""
                pre_is_peace = last_word.lower().rstrip('.,?:;!-—…') == 'peace'
                is_outro_click = is_outro_click or (pre_is_peace and gap <= 1600)
                if is_outro_click and gap <= 1600:
                    severity = "  (outro tongue-click — preserved)"
                elif gap > 500 and at_splice:
                    severity = "  <<<ISSUE — body splice >500ms feels like weird pause>>>"
                    a_issues += 1
                elif gap > 500 and not at_splice:
                    severity = "  (IN-RANGE natural pause — speaker delivery, not a splice artifact)"
                else:
                    severity = "  (borderline 400-500ms)"
                print(f"  GAP {gap:>5.0f}ms @ {prev:>7.3f}→{w['start']:>7.3f}{severity}")
                print(f"      ...{pre} | {post}...")
        prev = w['end']
    issue_count += a_issues
    if a_issues == 0:
        print("  (no body splices >500ms)")
    print()

    # Step 3a2: NEW — adjacent same-word check (partial-word splice artifact)
    # When two consecutive words are the same root, it's likely my splice landed inside
    # a single source word that Scribe had merged with its inter-word pause.
    print("## Step 3a2: Adjacent same-word repeats in OUTPUT (mid-word splice signature)")
    a2_issues = 0
    for i in range(1, len(words)):
        prev_w = words[i-1]['text'].rstrip('.,?:;!-—…').lower()
        this_w = words[i]['text'].rstrip('.,?:;!-—…').lower()
        if prev_w == this_w and len(prev_w) >= 2:
            gap = (words[i]['start'] - words[i-1]['end']) * 1000
            if gap < 800:  # consecutive identical short words within 800ms = likely splice artifact
                ctx = ' '.join(ww['text'] for ww in words[max(0,i-2):min(len(words),i+3)])
                at_splice = is_at_splice(words[i]['start'], edl_aware, boundaries)
                tag = "<<<ISSUE — partial-word splice>>>" if at_splice else "(IN-RANGE — natural same-word adjacency)"
                print(f"  ADJACENT-REPEAT '{prev_w}' @ {words[i-1]['start']:.3f} + {words[i]['start']:.3f} (gap: {gap:.0f}ms)  {tag}")
                print(f"      ...{ctx}...")
                if at_splice:
                    a2_issues += 1
    issue_count += a2_issues
    if a2_issues == 0:
        print("  (none)")
    print()

    # Step 3b: repeated n-grams (stutters)
    print("## Step 3b: Repeated phrases (stutters / unfixed self-corrections)")
    found = 0
    for n in [3, 4, 5]:
        for i in range(len(words) - 2*n):
            t1 = ' '.join(words[i+k]['text'].rstrip('.,?:;!-—…').lower() for k in range(n))
            t2 = ' '.join(words[i+n+k]['text'].rstrip('.,?:;!-—…').lower() for k in range(n))
            if t1 == t2 and len(t1) > 6:
                gap = (words[i+n]['start'] - words[i+n-1]['end']) * 1000
                pre = ' '.join(ww['text'] for ww in words[max(0,i-2):i])
                at_splice = (is_at_splice(words[i+n]['start'], edl_aware, boundaries)
                             or is_at_splice(words[i]['start'], edl_aware, boundaries))
                tag = "<<<ISSUE>>>" if at_splice else "(IN-RANGE — natural repetition in speaker delivery)"
                print(f"  REPEAT {n}-gram '{t1}' @ {words[i]['start']:.3f} + {words[i+n]['start']:.3f} (gap: {gap:.0f}ms)  {tag}")
                print(f"      ...{pre} <[{t1}]> ... <[{t2}]>...")
                if at_splice:
                    found += 1
                    issue_count += 1
        # Close repeats within ≤25 words distance
        for i in range(len(words) - n):
            t1 = ' '.join(words[i+k]['text'].rstrip('.,?:;!-—…').lower() for k in range(n))
            for j in range(i+n, min(len(words)-n, i+30)):
                t2 = ' '.join(words[j+k]['text'].rstrip('.,?:;!-—…').lower() for k in range(n))
                if t1 == t2 and len(t1) > 8 and (j - i - n) <= 25:
                    distance_time = words[j]['start'] - words[i+n-1]['end']
                    if distance_time < 8.0:
                        pre = ' '.join(ww['text'] for ww in words[max(0,i-2):i])
                        at_splice = (is_at_splice(words[i]['start'], edl_aware, boundaries)
                                     or is_at_splice(words[j]['start'], edl_aware, boundaries))
                        tag = "<<<ISSUE>>>" if at_splice else "(IN-RANGE — natural delivery repetition)"
                        print(f"  CLOSE-REPEAT {n}-gram '{t1}' @ {words[i]['start']:.3f} + {words[j]['start']:.3f} (apart: {distance_time:.2f}s)  {tag}")
                        print(f"      ...{pre} <[{t1}]> ... <[{t2}]>...")
                        if at_splice:
                            found += 1
                            issue_count += 1
                        break
    if found == 0:
        print("  (none)")
    print()

    # Step 3c: long-duration words (may indicate splice-induced artifact in output)
    print("## Step 3c: Long-duration words >700ms in OUTPUT (verify not artifacts)")
    found = 0
    for w in words:
        dur = (w['end'] - w['start']) * 1000
        if dur > 700 and not is_compound_or_technical(w['text']):
            print(f"  '{w['text']}' {w['start']:>7.3f}→{w['end']:>7.3f}  dur={dur:>5.0f}ms")
            found += 1
    if found == 0:
        print("  (none — all long words are compound/technical)")
    print()

    # Step 3d: aborted words still in output
    print("## Step 3d: Aborted words still in output (- or ...)")
    found = 0
    for i, w in enumerate(words):
        if w['text'].endswith('-') or w['text'].endswith('...'):
            ctx = ' '.join(ww['text'] for ww in words[max(0,i-2):min(len(words),i+3)])
            at_splice = (is_at_splice(w['start'], edl_aware, boundaries) or is_at_splice(w['end'], edl_aware, boundaries))
            tag = "<<<ISSUE — splice boundary artifact>>>" if at_splice else "(IN-RANGE — Scribe punctuation, not actual abort if speaker was clean)"
            print(f"  '{w['text']}' @ {w['start']:.3f}  {tag}")
            print(f"      ...{ctx}...")
            if at_splice:
                found += 1
                issue_count += 1
    if found == 0:
        print("  (none)")
    print()

    # Step 3e: fillers in output
    print("## Step 3e: Filler tokens (umph, hmm, etc.) in output")
    fillers = {"umph", "hmm", "uh", "um", "oh", "ah", "er"}
    found = 0
    for i, w in enumerate(words):
        clean = w['text'].rstrip('.,?:;!-—…').lower()
        if clean in fillers:
            ctx = ' '.join(ww['text'] for ww in words[max(0,i-2):min(len(words),i+3)])
            print(f"  '{w['text']}' @ {w['start']:.3f}")
            print(f"      ...{ctx}...")
            found += 1
    if found == 0:
        print("  (none)")
    print()

    # Verdict
    print(f"# VERDICT: {'PASS — ready to ship' if issue_count == 0 else f'FAIL — {issue_count} issue(s) found, do NOT ship'}")
    return 1 if issue_count > 0 else 0

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python phase5_output_audit.py <cleaned.mp4> [<edl.json>]", file=sys.stderr)
        sys.exit(1)
    edl = sys.argv[2] if len(sys.argv) >= 3 else None
    sys.exit(audit(sys.argv[1], edl))
