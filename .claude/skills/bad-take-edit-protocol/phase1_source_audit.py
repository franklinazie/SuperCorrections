"""Phase 1 source-transcript audit — MANDATORY before EDL planning.

Usage:
    python phase1_source_audit.py <transcript.json>

Runs the FULL audit:
  1.1 Phrase structure (gaps >=0.5s)
  1.2 Internal gap audit (>800ms, with context)
  1.3 Long-duration word audit (>800ms, excluding compound/technical words)
  1.4 Repeated phrase / self-correction detection
  1.5 Aborted word detection (ends with - or ...)

Reports findings; does NOT modify anything. Plan EDL based on findings.
"""
from __future__ import annotations
import json, sys, re
from pathlib import Path

# Words that legitimately can have long durations (>800ms)
ALLOWED_LONG_WORDS = {
    # Compound / multi-syllable
    "one-size-fits-all", "mango-pineapple-sea-moss", "mango-pineapple-and",
    "L-citrulline", "B-vitamins", "5-alpha-reductase",
    # Multi-syllable technical
    "hypoglycemia", "xenoestrogens", "mitochondrial", "mitochondria",
    "personalizing", "detoxification", "recalibration", "biogenesis",
    "cardiovascular", "significantly", "essentially", "intracellular",
    "microdosing", "interstitial", "biological", "biochemical",
    "rhodopsin", "photoreceptors", "endothelial", "circulatory",
    "supplementation", "neutralizing", "laryngopharyngeal", "magnesium",
    "potassium", "electrolytes", "ashwagandha",
    # Speaker outro emphasis (typically 1.0-1.6s)
    "Peace", "peace",
}

def is_compound_or_technical(text: str) -> bool:
    """Permissive check — hyphenated words, words on the allowed list."""
    t = text.rstrip('.,?:;!-—…').lower()
    if t in {w.lower() for w in ALLOWED_LONG_WORDS}:
        return True
    if '-' in t and not t.endswith('-'):
        return True
    return False

def audit(transcript_path: str):
    t = json.load(open(transcript_path))
    words = [w for w in t.get('words', []) if w.get('type') == 'word']
    print(f"# Source audit: {transcript_path}")
    print(f"# Audio duration: {t.get('audio_duration_secs','?')}s | Word count: {len(words)}")
    print()

    # === 1.1 Phrase structure ===
    print("## 1.1 Phrase structure (gaps >=0.5s break)")
    phrase = []
    phrase_start = words[0]['start'] if words else 0
    prev = 0
    for w in words:
        if w['start'] - prev >= 0.5 and phrase:
            gap_ms = (w['start'] - prev) * 1000
            txt = ' '.join(ww['text'] for ww in phrase)
            print(f"  [{phrase_start:>7.3f}→{prev:>7.3f}] {txt}  (next gap: {gap_ms:.0f}ms)")
            phrase = []
            phrase_start = w['start']
        phrase.append(w)
        prev = w['end']
    if phrase:
        print(f"  [{phrase_start:>7.3f}→{prev:>7.3f}] {' '.join(ww['text'] for ww in phrase)}")
    print()

    # === 1.2 Internal gaps >800ms ===
    print("## 1.2 Internal gaps >800ms (candidate split points)")
    found = False
    prev = 0
    for i, w in enumerate(words):
        if i > 0:
            gap = (w['start'] - prev) * 1000
            if gap > 800:
                pre = ' '.join(ww['text'] for ww in words[max(0,i-4):i])
                post = ' '.join(ww['text'] for ww in words[i:min(len(words),i+4)])
                severity = "<<<SPLIT REQUIRED>>>" if gap > 1500 else "(candidate split)"
                print(f"  GAP {gap:>5.0f}ms @ {prev:>7.3f}→{w['start']:>7.3f} {severity}")
                print(f"      ...{pre} | {post}...")
                found = True
        prev = w['end']
    if not found:
        print("  (none)")
    print()

    # === 1.3 Long-duration words (hidden pauses) ===
    print("## 1.3 Long-duration words >800ms (CHECK for hidden pauses)")
    found = False
    for i, w in enumerate(words):
        dur = (w['end'] - w['start']) * 1000
        if dur > 800 and not is_compound_or_technical(w['text']):
            ctx_pre = ' '.join(ww['text'] for ww in words[max(0,i-2):i])
            ctx_post = ' '.join(ww['text'] for ww in words[i+1:min(len(words),i+3)])
            severity = "<<<HIGH RISK>>>" if dur > 1500 else "(verify with tight-window)"
            print(f"  '{w['text']}' {w['start']:>7.3f}→{w['end']:>7.3f}  dur={dur:>5.0f}ms  {severity}")
            print(f"      ...{ctx_pre} <[{w['text']}]> {ctx_post}...")
            found = True
    if not found:
        print("  (none — all long words are compound/technical)")
    print()

    # === 1.4 Repeated phrases (3+ word n-grams appearing twice within 10s) ===
    print("## 1.4 Repeated phrases (likely self-corrections — CHECK if cuttable)")
    found = False
    for n in [3, 4, 5]:
        seen_count = 0
        for i in range(len(words) - 2*n):
            t1 = ' '.join(words[i+k]['text'].rstrip('.,?:;!-—…').lower() for k in range(n))
            t2 = ' '.join(words[i+n+k]['text'].rstrip('.,?:;!-—…').lower() for k in range(n))
            if t1 == t2 and len(t1) > 6:
                gap = words[i+n]['start'] - words[i+n-1]['end']
                pre = ' '.join(ww['text'] for ww in words[max(0,i-2):i])
                print(f"  REPEAT {n}-gram '{t1}' @ {words[i]['start']:.3f} + {words[i+n]['start']:.3f} (gap between: {gap*1000:.0f}ms)")
                print(f"      ...{pre} <[{t1}]> ... <[{t2}]>...")
                found = True
                seen_count += 1
                if seen_count > 5:
                    print(f"  ... (more repeats at this n-gram size, output truncated)")
                    break
        # Also scan for repeats within 20 words distance (not just consecutive)
        for i in range(len(words) - n):
            t1 = ' '.join(words[i+k]['text'].rstrip('.,?:;!-—…').lower() for k in range(n))
            for j in range(i+n, min(len(words)-n, i+30)):
                t2 = ' '.join(words[j+k]['text'].rstrip('.,?:;!-—…').lower() for k in range(n))
                if t1 == t2 and len(t1) > 8 and (j - i - n) <= 25:
                    distance_words = j - i - n
                    distance_time = words[j]['start'] - words[i+n-1]['end']
                    if distance_time < 8.0:  # only flag close repeats
                        print(f"  CLOSE-REPEAT {n}-gram '{t1}' @ {words[i]['start']:.3f} + {words[j]['start']:.3f} ({distance_words} words / {distance_time:.2f}s apart)")
                        found = True
                        break
    if not found:
        print("  (none)")
    print()

    # === 1.5 Aborted words (ends with - or ...) ===
    print("## 1.5 Aborted/incomplete words (- or ... endings)")
    found = False
    for i, w in enumerate(words):
        if w['text'].endswith('-') or w['text'].endswith('...'):
            ctx_pre = ' '.join(ww['text'] for ww in words[max(0,i-3):i])
            ctx_post = ' '.join(ww['text'] for ww in words[i+1:min(len(words),i+4)])
            print(f"  '{w['text']}' @ {w['start']:.3f}→{w['end']:.3f}")
            print(f"      ...{ctx_pre} <[{w['text']}]> {ctx_post}...")
            found = True
    if not found:
        print("  (none)")
    print()

    # === 1.6 Filler tokens ===
    print("## 1.6 Filler / self-correction tokens (umph, hmm, oh, etc.)")
    fillers = {"umph", "hmm", "uh", "um", "oh", "ah", "er"}
    found = False
    for i, w in enumerate(words):
        clean = w['text'].rstrip('.,?:;!-—…').lower()
        if clean in fillers:
            ctx_pre = ' '.join(ww['text'] for ww in words[max(0,i-3):i])
            ctx_post = ' '.join(ww['text'] for ww in words[i+1:min(len(words),i+4)])
            print(f"  '{w['text']}' @ {w['start']:.3f}→{w['end']:.3f}")
            print(f"      ...{ctx_pre} <[{w['text']}]> {ctx_post}...")
            found = True
    if not found:
        print("  (none)")
    print()

    print("# AUDIT COMPLETE — review every flagged item before writing EDL.")
    print("# For each flagged item, run Phase 2 tight-window re-transcribe to get trusted timestamps.")

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python phase1_source_audit.py <transcript.json>", file=sys.stderr)
        sys.exit(1)
    audit(sys.argv[1])
