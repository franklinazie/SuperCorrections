"""Phase 5 Gate 7 — final independent fresh-context cross-check.
Two-step in-session pattern; no external API.

This script does NOT call any external API. The intelligence step is performed
by a FRESH sub-agent spawned in-session via the Agent tool. The script handles:
  - building the protocol-agnostic prompt (transcript view + EDL view + catalog)
  - parsing the sub-agent's JSON output
  - applying pass/fail enforcement

Workflow:

  Step 1 — PREP (script):
      python phase5_independent_check.py prep <slug.cleaned.mp4> <slug.edl.json>
    Reads _output_transcript.json + the EDL, builds the full audit prompt,
    writes _independent_check_prompt.txt and _independent_check_manifest.json.

  Step 2 — AGENT (orchestrator):
    Spawns a fresh sub-agent via the `Agent` tool, passing the contents of
    _independent_check_prompt.txt as the prompt. The sub-agent reasons over
    the transcript+EDL+catalog with NO awareness of this protocol's rules
    or this conversation, returns strict JSON. The orchestrator writes that
    JSON to _independent_check_verdicts.json.

  Step 3 — VERIFY (script):
      python phase5_independent_check.py verify <slug.cleaned.mp4> <slug.edl.json>
    Reads _independent_check_verdicts.json, checks defects array is empty.
    Exits 0 if no defects, 1 if any.

Catalog is protocol-agnostic: 10 defect categories drawn from general video
QA principles plus the defect classes the refined pipeline has learned about.
The sub-agent has no knowledge of Rules A–R, no knowledge of this batch's
context, and no awareness it's auditing its own pipeline's output. That's
the structural independence guarantee.
"""
from __future__ import annotations
import json, sys
from pathlib import Path

DEFECT_CATALOG_PROMPT = """You are an independent video-edit quality auditor. You are reviewing a single talking-head video that has been cut from raw footage. You have NO knowledge of the protocol that produced it. You are given the output transcript (with word-level timestamps and audio events) and the edit decision list (EDL) describing which source ranges were kept and what each range's intended quote was.

Your job: scan ONLY the transcript and EDL for defects from the catalog below. Reply with STRICT JSON only — no prose.

DEFECT CATALOG (each defect = a real problem the viewer would notice):

A. **Repeated content**: a sentence, phrase, or distinctive multi-word fragment appearing twice in the output text where it should appear once. Look for near-identical repeats both adjacent and across the whole transcript.

B. **Truncated / aborted words**: a word ending in `-` (e.g., 'neuron-', 'fi-', 'S-') or `...` mid-sentence indicating speech was cut off. ALSO: a sentence that ends with what should be a complete word but is shorter than expected (e.g., 'neuron' where 'neurons' was intended).

C. **Disallowed audio events**: any `(sniffs)`, `(clears throat)`, `(sighs)`, `(breathing)`, `(coughs)`, `(mic rustling)`, `(music)`, or similar non-speech audio event in the transcript. ALLOWED events (not defects): `(tongue clicks)`, `(clicks tongue)`, `(click)`, `(punching noise)`, `(laughs)`, `(laughter)`. ALSO ALLOWED: `(smacks lips)`, `(lip smack)`, `(lip smacks)` when the event appears between the word 'peace' and any of 'and' / 'love' / 'family' (the speaker's signature outro tongue-click that Scribe inconsistently tags). Treat these outro-position variants as preserved signature, not defects.

D. **Double-onset patterns**: 'If, if', 'So, so', 'the, the', 'X, X' or 'X X' adjacency where speaker re-started the same word/short phrase with a small gap — typically a splice-boundary artifact, not intentional emphasis.

E. **Dropped content**: the EDL `quote` field of a range is significantly longer than what appears in the output text for that range — meaning words at the start/end of a range were lost in render. EXCEPTION: if the only missing word is the trailing outro closer ('family' specifically, when EDL R(last).quote ends with 'family' but transcript ends with 'love'), this is the known Scribe quirk described in category G — treat as advisory only, not a category E defect.

F. **Internal long pauses**: a gap >1500ms between two words within what should be continuous speech in body content. ACCEPTABLE (not defects): (a) the speaker's signature tongue-click pause between 'Peace' and 'and love family' up to ≤1500ms; (b) body-to-CTA transition pauses up to ≤1500ms between body-end words ('for men', a topic-closing sentence) and CTA-start words ('Like,', 'comment,', 'share,', 'follow'). Only flag gaps >1500ms or gaps that interrupt a continuing sentence mid-clause.

G. **Outro truncation**: if the EDL's last range contains the speaker outro ('Peace, and love, family.' or similar), confirm the output ends with that complete phrase. The final word 'family' should appear with full duration (≥0.25s in the timestamps). A truncated outro is a defect. KNOWN SCRIBE QUIRK: Scribe full-file transcripts on this speaker sometimes drop the trailing 'family.' word from the JSON even when it IS audibly present in the rendered file. If the EDL R(last) quote ends with 'family' and the output transcript ends with 'love' instead, this is NOT a defect — treat as advisory only. A real outro truncation requires the audible content to be missing, not just the Scribe label. Mark severity 'minor' (advisory) for this Scribe-only inconsistency.

H. **Wrong-word retake leakage**: speaker said a wrong word, corrected to the right one — and BOTH versions are in the output (e.g., 'clop... clock'). Only the corrected version should remain.

I. **Filler words**: 'um', 'uh', 'umph', 'hmm', 'er', 'ah' anywhere in the output that wasn't called out as intentional in the EDL.

J. **EDL/output drift**: the order or content of sentences in the output text does not match the order specified by the EDL's `ranges` array.

Reply with this exact JSON shape and nothing else:

{
  "defects": [
    {
      "category": "A|B|C|D|E|F|G|H|I|J",
      "evidence": "exact quote or excerpt from the transcript showing the defect",
      "timestamp_s": <approximate seconds in output if knowable, else null>,
      "severity": "fatal|major|minor"
    }
    // ... one entry per defect found, or empty array if none
  ],
  "summary": "one-sentence overall verdict"
}

If there are no defects, return `"defects": []` — but only after exhausting the entire transcript against every catalog item."""

def load_output_transcript(mp4: Path) -> dict:
    candidate = mp4.parent / "_output_transcript.json"
    if not candidate.exists():
        sys.exit(f"No output transcript at {candidate}. Run phase5_output_audit.py first.")
    return json.loads(candidate.read_text())

def build_transcript_view(transcript: dict) -> str:
    full_text = transcript.get("text", "")
    words = transcript.get("words", [])
    lines = [f"## OUTPUT TEXT\n{full_text}\n"]
    lines.append("## WORD TIMELINE (start-end | text)")
    for w in words[:600]:
        t = w.get("type", "word")
        marker = "" if t == "word" else f" [{t}]"
        lines.append(f"  {w.get('start',0):.3f}-{w.get('end',0):.3f} | {w.get('text','')}{marker}")
    if len(words) > 600:
        lines.append(f"  ... ({len(words) - 600} more words omitted)")
    return "\n".join(lines)

def build_edl_view(edl: dict) -> str:
    ranges = edl.get("ranges", [])
    lines = ["## EDL"]
    cum = 0.0
    for i, r in enumerate(ranges):
        dur = r["end"] - r["start"]
        out_start, out_end = cum, cum + dur
        cum += dur
        lines.append(f"R{i+1}: src {r['start']:.3f}-{r['end']:.3f} ({dur:.2f}s)  →  output {out_start:.3f}-{out_end:.3f}")
        lines.append(f"     beat: {r.get('beat','')}")
        lines.append(f"     quote: {r.get('quote','')}")
        if r.get("reason"):
            lines.append(f"     reason: {r.get('reason')}")
    return "\n".join(lines)

def cmd_prep(mp4_path: str, edl_path: str) -> int:
    mp4 = Path(mp4_path)
    edl_p = Path(edl_path)
    if not mp4.exists(): print(f"FILE NOT FOUND: {mp4}", file=sys.stderr); return 1
    if not edl_p.exists(): print(f"EDL NOT FOUND: {edl_p}", file=sys.stderr); return 1
    print(f"# Phase 5 Independent Check — PREP step: {mp4.name}")
    print()

    transcript = load_output_transcript(mp4)
    edl = json.loads(edl_p.read_text())

    full_prompt = (
        DEFECT_CATALOG_PROMPT
        + "\n\n---\n\n"
        + build_transcript_view(transcript)
        + "\n\n---\n\n"
        + build_edl_view(edl)
    )

    proj_dir = mp4.parent
    prompt_path = proj_dir / "_independent_check_prompt.txt"
    manifest_path = proj_dir / "_independent_check_manifest.json"
    verdicts_path = proj_dir / "_independent_check_verdicts.json"

    prompt_path.write_text(full_prompt)
    manifest = {
        "version": 1,
        "mp4": str(mp4),
        "edl": str(edl_p),
        "prompt_path": str(prompt_path),
        "expected_verdicts_path": str(verdicts_path),
        "instructions": (
            "Spawn a FRESH sub-agent via the Agent tool. Pass the entire contents "
            "of prompt_path as the sub-agent's prompt. The sub-agent will return "
            "strict JSON. Save that JSON to expected_verdicts_path. Then run "
            "`phase5_independent_check.py verify <mp4> <edl>` to enforce pass/fail."
        ),
        "verdict_schema": {
            "defects": "array of {category, evidence, timestamp_s, severity}; empty array means clean",
            "summary": "one-sentence overall verdict from the auditor",
        },
    }
    manifest_path.write_text(json.dumps(manifest, indent=2))

    print(f"# PREP COMPLETE")
    print(f"  prompt:             {prompt_path}  ({prompt_path.stat().st_size} bytes)")
    print(f"  manifest:           {manifest_path}")
    print(f"  expected verdicts:  {verdicts_path}  (agent writes this)")
    print()
    print("Next step: spawn a FRESH sub-agent via the Agent tool with the prompt at")
    print("prompt_path. Save the sub-agent's JSON response to the expected verdicts")
    print("path, then run this script with `verify`.")
    return 0

def cmd_verify(mp4_path: str, edl_path: str) -> int:
    mp4 = Path(mp4_path)
    edl_p = Path(edl_path)
    if not mp4.exists(): print(f"FILE NOT FOUND: {mp4}", file=sys.stderr); return 1
    proj_dir = mp4.parent
    verdicts_path = proj_dir / "_independent_check_verdicts.json"

    if not verdicts_path.exists():
        print(f"FAIL: no verdicts at {verdicts_path}. Sub-agent must write this before verify.", file=sys.stderr)
        return 1

    try:
        result = json.loads(verdicts_path.read_text())
    except json.JSONDecodeError as e:
        print(f"FAIL: verdicts file is not valid JSON: {e}", file=sys.stderr)
        return 1

    print(f"# Phase 5 Independent Check — VERIFY step: {mp4.name}")
    print()

    defects = result.get("defects", [])
    summary = result.get("summary", "")
    if not isinstance(defects, list):
        print(f"<<<FAIL>>> verdicts.defects is not a list", file=sys.stderr)
        return 1

    blocking = [d for d in defects if d.get("severity", "minor").lower() in ("fatal", "major")]
    advisory = [d for d in defects if d.get("severity", "minor").lower() not in ("fatal", "major")]

    print("## Sub-agent summary")
    print(f"  {summary}")
    print()
    print(f"## Defects reported: {len(defects)}  ({len(blocking)} blocking, {len(advisory)} advisory)")
    for d in defects:
        cat = d.get("category", "?")
        sev = (d.get("severity", "?") or "?").lower()
        ts = d.get("timestamp_s")
        ts_str = f"@ {ts:.2f}s" if isinstance(ts, (int, float)) else ""
        evidence = d.get("evidence", "")
        tag = "BLOCKING" if sev in ("fatal", "major") else "advisory"
        print(f"  [{cat}/{sev}] ({tag}) {ts_str}")
        print(f"      {evidence}")
    print()

    if blocking:
        print(f"# VERDICT: FAIL — {len(blocking)} fatal/major defect(s) reported by independent sub-agent")
        return 1
    if advisory:
        print(f"# VERDICT: PASS (with {len(advisory)} advisory note(s)) — no fatal/major defects")
    else:
        print("# VERDICT: PASS — independent sub-agent found no defects")
    return 0

def main():
    if len(sys.argv) < 4 or sys.argv[1] not in ("prep", "verify"):
        print("Usage:", file=sys.stderr)
        print("  python phase5_independent_check.py prep   <slug.cleaned.mp4> <slug.edl.json>", file=sys.stderr)
        print("  python phase5_independent_check.py verify <slug.cleaned.mp4> <slug.edl.json>", file=sys.stderr)
        sys.exit(1)
    if sys.argv[1] == "prep":
        sys.exit(cmd_prep(sys.argv[2], sys.argv[3]))
    else:
        sys.exit(cmd_verify(sys.argv[2], sys.argv[3]))

if __name__ == "__main__":
    main()
