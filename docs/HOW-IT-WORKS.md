# How Super Correction works

## The core problem

Speech-to-text timestamps **drift**, and they **lie about silence**. A cached
transcript will say a word ends at 12.30s when it really ends at 12.78s. It
will report a 3.9-second "and" with no hint that 3 of those seconds are a
throat-clear. Cut on those numbers and you ship truncated words, repeated
sentences, and dead air. Every rule below exists because a specific defect
shipped once and got traced to its root cause.

## Pipeline

**Phase 0 — Setup.** Each raw clip is re-encoded to `source_seekable.mp4` with
*every frame a keyframe* (`-g 1 -keyint_min 1 -sc_threshold 0`). The renderer
seeks `-ss before -i` (fast, keyframe-aligned); with 1-second GOPs a cut can
land up to 1.0s from where you asked. Frame-precise keyframes make any cut
land within ~33ms. Then the seekable is transcribed with ElevenLabs Scribe
(verbatim + word timestamps + audio events).

**Phase 1 — Source audit (gate).** Dump phrase structure; scan inter-word
gaps; flag every long-duration word (pauses hide *inside* word spans); scan
for repeats / self-corrections; classify take boundaries.

**Phase 2 — Tight-window re-transcribe (gate).** Every cut endpoint — both
`R.start` and `R.end` — is re-transcribed on a short window of the *actual
audio*. Cached timing is never trusted for a cut. Drift is regional (0–900ms,
worse late in a file when the speaker is more disfluent).

**Phase 3 — RMS at cut points (gate).** Scribe omits non-speech audio. "No
words here" ≠ silence. An RMS probe at 50ms resolution catches mic rustle,
breaths, and clipped consonants that sit in the "gap".

**Phase 4 — EDL + validate + render.** The edit decision list is written with
a rationale per range. A pre-render validator (`phase4_edl_validator.py`)
hard-fails: a splice inside a word's span; a range ending too far past its
last word when an off-take gesture follows; a body-section output gap > 500ms.
Only then does it render via the vendored `video-use` engine.

**Phase 5 — Output verification (7 gates, all must pass).** Operates on the
freshly rendered file, never a shipped copy.

1. `phase5_output_audit.py` — re-transcribe output; EDL-aware gap / repeated
   n-gram / abort-fragment / filler detection.
2. `phase5_text_audit.py` — end-to-end text read enforced in script (catches
   in-take duplicates, mid-sentence truncations, double-onset splices).
3. `phase5_ffprobe_color.py` — HDR→SDR tonemap / color sanity.
4. `phase5_rms_probe.py` — Rule-P RMS probe around every splice.
5. `phase5_waveform_audit.py` — audio pop / click detection at cuts.
6. `phase5_visual_audit.py` — extracts frames at every splice; the agent must
   read each and verify no off-take facial-gesture residue (sniff/sigh/
   look-away) bleeding across the cut. Audio-clean ≠ visually clean.
7. `phase5_independent_check.py` — fresh-context final cross-check.

**Phase 6 — Ship.** Only after all 7 gates are green does the clean file copy
to `output/`. The run reports every cut's output timestamp for spot-checking.

## The rule set (A–R), in one breath

Never trust cached timing for a cut (drift is regional). • Long-duration
function words hide pauses/duplicates — tight-window them. • Never splice
inside a Scribe word span (partial-word artifact). • Body-section output gaps
≤ 500ms; outro pauses may run longer only to preserve the sign-off cadence. •
Range end ≤ 150ms past last word when an off-take gesture follows (visual
lead-up). • Abort-style fragments (`X-`, `X...`) within 0.5s of a cut =
hard-fail, re-tight-window and trust the fresh pass. • Default to single-range
outros (every internal splice is a drift risk). • Speaker repeats are *not*
"signature emphasis" unless verified — default to one instance. • Phase-5
script PASS is advisory; the end-to-end text read is authoritative. •
Frame-precise seekables only. • Audit the new render, not the shipped copy. •
Visual frame-check every splice; read every extracted frame. • RMS-probe
"silent" regions. • No corner-cutting: binary pass/fail, phases in order. •
Outro completeness: last word intact, full duration, nothing truncated.

(The exhaustive, example-annotated version is in
`.claude/skills/bad-take-edit-protocol/SKILL.md` — that file is the source of
truth the agent loads.)

## Why it needs an agent (and why that's the honest design)

Gates 1–5 are pure deterministic Python. But three things require judgment:
choosing *where* the clean cut points are (Phase 2/4), reading the output text
end-to-end (Gate 2 backstop), and the visual frame inspection (Gate 6). Those
are done by Claude Code **under** the script gates — the scripts decide
pass/fail and the agent cannot override a failure. Removing the agent would
mean removing those checks, which is exactly the corner that ships defects.
So: turnkey, but agent-orchestrated, on purpose.

## Limitations

- Single-speaker talking-head only.
- Removes bad takes; does not rewrite, reorder, or add graphics.
- Needs an ElevenLabs key; transcription is metered (several short
  re-transcribes per clip on top of the full pass).
- Output is 9:16 / source aspect as recorded — it does not reframe.
