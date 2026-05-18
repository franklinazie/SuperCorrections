"""Phase 4 PRE-RENDER EDL validator — MANDATORY before render.

Catches the failures the audio-only Phase 5 audit cannot see:
  - Splice endpoints landing INSIDE a Scribe-reported word's start→end span
    (the partial-word splice signature, e.g. mineral-depletion "more, more")
  - Range ends >150ms past the last in-take spoken word AND followed by SKIP
    region (visible off-take gesture lead-up risk, e.g. glyphosate sneeze)
  - Total EDL output splice gap >500ms in body sections (weird-pause risk)

Usage:
    python phase4_edl_validator.py <edl.json> <source_transcript.json>

Exit code 0 if all splice points pass, 1 if any issue.
"""
from __future__ import annotations
import json, sys
from pathlib import Path

def find_word_at(words, t):
    """Return the word whose start <= t <= end, or None."""
    for w in words:
        if w.get('type') != 'word':
            continue
        if w['start'] <= t <= w['end']:
            return w
    return None

def find_last_word_before(words, t):
    """Return the last word whose end <= t."""
    best = None
    for w in words:
        if w.get('type') != 'word':
            continue
        if w['end'] <= t:
            if best is None or w['end'] > best['end']:
                best = w
    return best

def find_first_word_after(words, t):
    """Return the first word whose start >= t."""
    for w in sorted(words, key=lambda x: x['start']):
        if w.get('type') != 'word':
            continue
        if w['start'] >= t:
            return w
    return None

def validate(edl_path: str, transcript_path: str) -> int:
    edl = json.load(open(edl_path))
    transcript = json.load(open(transcript_path))
    words = [w for w in transcript.get('words', []) if w.get('type') == 'word']
    ranges = edl.get('ranges', [])
    print(f"# Phase 4 EDL validation: {Path(edl_path).name}")
    print(f"# {len(ranges)} ranges, source duration {transcript.get('audio_duration_secs','?')}s")
    print()

    issues = 0

    # Check 1: every range start and end must NOT land inside a real word's span
    # Distinguish: hard-fail if word duration <500ms (real word, splice will clip it),
    # warn-only if word duration ≥500ms (likely Scribe-merged — needs tight-window verification)
    print("## Check 1: Splice endpoints vs word spans (hard-fail for real words <500ms)")
    c1_issues = 0
    c1_warnings = 0
    for i, r in enumerate(ranges):
        for label, t in [(f"R{i+1} START", r['start']), (f"R{i+1} END", r['end'])]:
            inside = find_word_at(words, t)
            if inside:
                w_dur = (inside['end'] - inside['start']) * 1000
                if w_dur < 500:
                    print(f"  <<<HARD-FAIL>>> {label} at {t:.3f}s INSIDE real word '{inside['text']}' (span {inside['start']:.3f}→{inside['end']:.3f}, dur {w_dur:.0f}ms)")
                    print(f"      This WILL clip the word audibly. Move {label} either before {inside['start']:.3f} or after {inside['end']:.3f}.")
                    c1_issues += 1
                else:
                    print(f"  <<<VERIFY>>> {label} at {t:.3f}s inside long word '{inside['text']}' (span {inside['start']:.3f}→{inside['end']:.3f}, dur {w_dur:.0f}ms — likely Scribe-merged)")
                    print(f"      Run phase2 tight-window on this region to confirm the splice lands in actual silence, not partial audio.")
                    c1_warnings += 1
    issues += c1_issues
    if c1_issues == 0 and c1_warnings == 0:
        print("  (all endpoints land between words — clean)")
    elif c1_issues == 0:
        print(f"  ({c1_warnings} warnings — verify with tight-window but not hard-fail)")
    print()

    # Check 2: visual lead-up to off-take — range ends >150ms past last in-take word
    # when followed by a SKIP region (next range starts well later)
    print("## Check 2: Range ends should be ≤150ms past last spoken word when SKIPPED region follows")
    c2_issues = 0
    for i, r in enumerate(ranges[:-1]):  # only check non-last ranges
        next_r = ranges[i+1]
        skip_dur = next_r['start'] - r['end']
        if skip_dur < 1.0:
            continue  # only flag big skips (>1s) — small skips are routine sentence boundaries
        last_word = find_last_word_before(words, r['end'])
        if last_word is None:
            continue
        post_word_ms = (r['end'] - last_word['end']) * 1000
        if post_word_ms > 150:
            print(f"  <<<VISUAL-RISK>>> R{i+1} ends at {r['end']:.3f}s = {post_word_ms:.0f}ms past last word '{last_word['text']}' end ({last_word['end']:.3f}s)")
            print(f"      Skip to R{i+2} start ({next_r['start']:.3f}s) is {skip_dur:.2f}s — this region likely contains off-take filler/sneeze/sigh.")
            print(f"      Recommend: end R{i+1} at ≤{last_word['end']+0.15:.3f}s to avoid catching visual lead-up to off-take gesture.")
            c2_issues += 1
    issues += c2_issues
    if c2_issues == 0:
        print("  (all range ends within 150ms of last spoken word, or skip <1s)")
    print()

    # Check 3: EDL-time output splice gap ≤300ms target (≤500ms hard cap for body)
    # Calculated as: (R end - last word end of R) + (first word start of R+1 - R+1 start)
    print("## Check 3: EDL-time output splice gaps (target ≤300ms, hard cap 500ms for body splices)")
    c3_issues = 0
    for i in range(len(ranges) - 1):
        r1, r2 = ranges[i], ranges[i+1]
        last_w = find_last_word_before(words, r1['end'])
        next_w = find_first_word_after(words, r2['start'])
        if last_w is None or next_w is None:
            continue
        post_roll = (r1['end'] - last_w['end']) * 1000
        pre_roll = (next_w['start'] - r2['start']) * 1000
        output_gap = post_roll + pre_roll
        is_outro_click = (last_w['text'].rstrip('.,?:;!-—…').lower() == 'peace') and (next_w['text'].rstrip('.,?:;!-—…').lower() == 'and')
        if is_outro_click and output_gap <= 1600:
            label = "(outro tongue-click — preserved)"
        elif output_gap > 500:
            label = "  <<<ISSUE — exceeds 500ms hard cap>>>"
            c3_issues += 1
        elif output_gap > 300:
            label = "  (300-500ms borderline — tighter is better)"
        else:
            label = ""
        print(f"  R{i+1}→R{i+2}: post-roll {post_roll:.0f}ms + pre-roll {pre_roll:.0f}ms = {output_gap:.0f}ms {label}")
    issues += c3_issues
    print()

    print(f"# VERDICT: {'PASS — ready to render' if issues == 0 else f'FAIL — {issues} issue(s) found, fix EDL before rendering'}")
    return 1 if issues > 0 else 0

if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python phase4_edl_validator.py <edl.json> <transcript.json>", file=sys.stderr)
        sys.exit(1)
    sys.exit(validate(sys.argv[1], sys.argv[2]))
