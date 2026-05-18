---
name: bad-take-edit-protocol
description: MANDATORY full-correction protocol for the **Super Correction** video edit pipeline (legacy name "BAD TAKE"). INVOKE THIS WHEN THE USER SAYS any of: "super correction", "super correction protocol", "run super correction", "super correct this", "super corrected", "bad take", "bad take correction", "bad take edit", "edit bad take", "fix bad take", "BAD TAKE batch", "the bad take protocol", "run the protocol", "edit these videos" (in BAD TAKE / Super Correction context), or drops raw videos into `input/`. ALSO auto-triggers when working in this repo, dropping files in `input/`, editing `*.edl.json`, building `*.cleaned.mp4` renders, or invoking `vendor/video-use/helpers/render.py`. Enforces Phase 0 (transcribe) → Phase 1 (source audit) → Phase 2 (tight-window verify) → Phase 4 (write EDL, validate, render) → Phase 5 (7 script-enforced gates: output audit, text audit, ffprobe color, RMS probe, waveform audit, visual frames, independent cross-check) → Phase 6 (copy to output/) before any clip is declared done. Encodes Rules A–R. NO SHORTCUTS. NO CORNER-CUTTING. Each phase has a verification gate that must pass.
---

<!-- SUPER CORRECTION — portable repo edition.
PATHS (repo-relative, cwd = repo root):
  RAW INPUT : input/                      (user drops .MOV/.mp4 here)
  WORK DIR  : work/<slug>/                (source_seekable.mp4, transcript.json, <slug>.edl.json, <slug>.cleaned.mp4)
  OUTPUT    : output/<slug>.mp4           (Phase 6 ships here — end of pipeline)
  SKILL/SCRIPTS : .claude/skills/bad-take-edit-protocol/
  RENDER/TRANSCRIBE : vendor/video-use/   (python -m helpers.render / helpers.transcribe, run from there)
  ENV       : .env  (ELEVENLABS_API_KEY)  — loaded for Scribe transcription
One slug per input video (filename stem, slugified). Process every file in input/. -->

# Super Correction Video Edit Protocol — MANDATORY
(legacy name: BAD TAKE Video Edit Protocol)

This protocol is invoked any time I am editing a video in the BAD TAKE pipeline. **There are no optional steps.** Each phase has a verification gate that MUST pass before moving to the next. If a gate fails, fix and re-verify — never proceed with known issues.

**Why this exists:** I previously cut corners on this pipeline (trusted cached Scribe transcripts that hide pauses inside word durations, dismissed stutters as "within-take unfixable" without verifying clean-silence gaps, skipped output transcription before shipping). The user found multiple issues: dropped closers, 3-second throat-clear pauses, "X excuse me X" duplicates that were sitting right there in the cached text I'd already read. Each one was fixable. I just didn't follow the protocol.

## Anti-shortcut commitments

Before starting any video, I must internalize these:

1. **"Within-take stutter, can't fix" is not a verdict I'm allowed to make without first running tight-window Scribe on the region AND reporting the trusted inter-word gaps.** Many "within-take" stutters have 500-900ms clean silence between attempts — they ARE cuttable.

2. **Cached Scribe word durations are not silence indicators.** A 3.94-second "and" word almost certainly hides a multi-second pause. A 1-second "brings," likely hides a stutter. ALWAYS check word duration AND inter-word gap.

3. **The render is not the deliverable.** The OUTPUT TRANSCRIPT verification is. A video is not done until I have transcribed the rendered mp4 with Scribe and verified the text matches the EDL quote field with no extra repeats, hangs, or aborts.

4. **Speaker signature elements must be preserved:** the "...peace [tongue click] and love, family" outro click, the speaker's catchphrases, intentional comedic beats (e.g., the "(punching noise)" gap in morning-wood-vascular). Use single-range outros by default to keep the click intact.

5. **Drop content is a last resort.** If I'm tempted to drop a sentence the speaker clearly intended (e.g., the connector "Your mental endurance almost doubles..." or the "melatonin actually working" line), I must first run tight-window passes on both sides and look for clean cut points. Only drop if no clean cut exists AND I document why in the EDL `reason` field.

6. **NEVER splice inside a single Scribe-reported word's start→end timestamps.** Scribe sometimes merges adjacent word occurrences with their inter-word pause into a single long-duration word (e.g., the "more" word in mineral-depletion source spanned 123.54→125.52 because the speaker said "more, [pause] more"). If R end falls inside a word's start-end range, OR R+1 start falls inside the same word's range, the splice will produce a partial-word + partial-word audible duplicate in output. **Rule:** all R end timestamps must be ≥30ms past the last included word's `end`; all R start timestamps must be ≥30ms before the first included word's `start`; and the splice must NOT bracket a single word's span. If unsure, run a tight-window pass on that region to confirm whether the long-duration word is one word or two merged.

7. **Body-section splice gaps must be ≤500ms in the output.** A 700-1000ms gap inside body content feels like a "weird pause" to the viewer (e.g., the glyphosate 0:12 splice that shipped at 940ms). Only outro/sentence-boundary splices can exceed 500ms, and only to preserve the speaker's tongue-click signature (1.0-1.5s acceptable for the "...peace [click] and love, family" cadence). When tight-windowing splice endpoints, set the buffers so EDL-time gap (post-roll of R end + pre-roll of R+1 start) totals ≤300ms — that leaves ~200ms margin for ffmpeg keyframe-seek shift before the output gap exceeds 500ms.

8. **VISUAL continuity at range boundaries — audio audit is NOT enough.** Off-take physical gestures (sneezes, sighs, throat-clears, lip-smacks, looking off-camera) typically begin **150-400ms after the speaker's last in-take spoken word**. If R ends 300ms+ past the final spoken word, the rendered video frame captures the start of this off-take physical motion (e.g., the glyphosate 1:10 hand-to-face sneeze gesture that shipped). **Rule:** for any R that's followed by SKIPPED source content containing off-take filler/abort/sneeze/sigh, set R end ≤150ms past the last spoken word in R. The audio-only Phase 5 audit CANNOT detect this — I must apply this rule preemptively at EDL-planning time. Document in the EDL `reason` field that the tight post-roll was chosen to avoid visual lead-up to the off-take gesture.

9. **Cached transcript drift is REGIONAL, not uniform. The Phase 4 validator IS BLIND to this.** Per `feedback_cached_drift_late_file`, cached Scribe drift on the BAD TAKE batch varies from 0 to 900ms across a single file — typically larger toward the late portion (60+s) where the speaker is more disfluent. The Phase 4 validator uses cached times and can pass an EDL whose endpoints land in cached silences that don't match the actual audio. The render then captures the wrong content, producing artifacts like `'ki-'`, `'fi-'`, `'The-'`, `'y-'`, `'moss...'` that Phase 5 catches at splice boundaries.

   **Rule F — Phase 5 abort-style words at splice boundaries trigger mandatory re-tight-window.** Any Phase 5 abort-style word (`'X-'`, `'X...'`) within 0.5s of a splice boundary is a HARD-FAIL. Fix protocol:
   - Run fresh tight-window Scribe on source ±5s of both sides of the failing splice.
   - If cached differs from tight-window by ≥150ms in the region, **trust tight-window**.
   - Rewrite R[i].end and R[i+1].start using actual word boundaries with 100-200ms buffers.
   - The new EDL may FAIL the Phase 4 validator (validator uses cached). Render anyway and verify via Phase 5 — the abort artifact should be gone.

   **Rule G — Default to single-range outros.** Speaker's "...you know I got you. Peace [tongue click] and love, family." is one continuous phrase. Splitting it into 3 ranges (OUTRO_LIKE / OUTRO_SEA_MOSS / OUTRO_PEACE) creates 3 splice boundaries inside the outro — each a potential drift artifact source. A single range preserves all natural pauses (including the signature 800-1000ms click) and has zero internal splice risk. The EDL-aware Phase 5 audit treats in-range pauses correctly. Only split the outro if there's a genuine in-take abort to skip.

   **Rule H — Cached function-word duration >1000ms means Scribe merged a pause INTO the word.** E.g., `'snacking,'` 1480ms hid "Stop snacking, [1.06s pause] stop snacking" duplicate that the user heard at 1:03 in insulin-snacking-trap. Always tight-window before placing a splice anywhere near such a merged word — both to find the true word end AND to detect duplicate takes hidden inside the merged duration.

   **Rule I — Speaker repeats are NOT signature emphasis unless verified.** When the speaker repeats a short phrase (e.g., "Stop snacking, stop snacking"), my reflex is to label it "intentional signature emphasis" and ship. **This reflex is wrong** — user has caught this twice. Default: cut to ONE instance. The speaker can verify and ask to add the duplicate back. They shouldn't have to spot the duplicate in the final video.

   **Rule J — Always cross-reference cached AND tight-window for brief sub-50ms aborts.** Tight-window Scribe slices can MISS very brief aborts (≤30ms) that full-file cached caught. In sleep-apnea, cached saw `'say' → 's-' → 'stays'` (three words) but tight-window only saw `'say' → 'stays'` (missed the 20ms `'s-'` blip). My splice landed past tight-window's `'say'` end but INSIDE cached's `'s-'` span — rendering an audible sibilant blip right before `'stays'`. **Rule:** Before any splice in a stutter region, list EVERY word in BOTH cached and tight-window side-by-side. If cached has a word tight-window missed (often a `-` fragment), trust cached's timing for that word. Place the splice past the LATER of the two word ends, with ≥20ms additional margin.

10. **The Phase 5 audit script's PASS verdict is NOT the gate. Reading the OUTPUT TEXT END-TO-END is.** Per `feedback_phase5_text_read_required`, `phase5_output_audit.py` detects gaps and splice artifacts but CANNOT detect: (a) in-take repeats inside a single range (e.g., "Your fascia relies on gly-... glycosaminoglycans. Your fascia relies on glycosaminoglycans..." — both takes inside one R), (b) in-take filler/sniffs/throat-clears inside a single range, (c) mid-sentence truncations when R end falls inside the last word's true duration, (d) duplicate phrases where one full take falls in R[i] and another in R[i+1] without a script-detectable gap. **The red-playboy-jacket batch shipped 5 videos with these defects** because I trusted the script's PASS.

    **Rule K — Phase 5 has TWO gates, both MUST pass.** Gate 1: `phase5_output_audit.py` exits zero. Gate 2: I read the OUTPUT transcript `text` field word-by-word from start to end and confirm:
    - Every sentence in the output appears EXACTLY ONCE (no duplicates, even across splice boundaries)
    - No "X-" or "X..." abort fragments anywhere in the text
    - No "(sniffs)", "(clears throat)", "(sighs)" audio_event markers except the speaker-signature "(tongue clicks)" in the outro and the documented "(punching noise)" beats
    - No "If, if" / "So, so" / "the, the" / "X, X" double-onset patterns at splice boundaries (these mean R[i] caught the onset of an aborted next-sentence take that R[i+1] then repeats)
    - The last word of each EDL `quote` field appears as a complete word in the output (not truncated to "X-" or partial)

    If Gate 2 fails, do NOT ship. Fix the EDL and re-render. Treat script-PASS as advisory only — the text read is authoritative.

11. **Source seekables MUST be built with frame-precise keyframes (`-g 1`), not 1-second GOPs.** Per `feedback_source_seekable_dense_keyframes`, `render.py` uses `-ss before -i` (fast keyframe seek). With `-g 30` (1-second GOPs at 30fps), splice endpoints snap to the nearest keyframe AT OR BEFORE the EDL start time, shifting the actual output start by up to 1.0s. In the red-playboy-jacket batch this caused:
    - **senolytic-zombie-cells**: R4.start=65.06 → keyframe 65.0 → output started 141ms PAST 'Support' onset (catches 'pport' fragment)
    - **telomere-protection**: R4.start=69.68 → keyframe 69.0 → output captured 559ms of `(clears throat)` tail before 'You'
    - **fascial-dehydration** (after split fix): R3b.start=51.20 → would have caught bad-take 'glycosaminoglycans.' tail without dense keyframes

    **Rule L — Phase 0 step 3 builds source_seekable.mp4 with `-g 1 -keyint_min 1 -sc_threshold 0`.** Every frame is a keyframe, so any EDL endpoint snaps to the nearest 33ms boundary (at 30fps), not the nearest 1000ms boundary. File sizes are ~3-5x larger but it's an intermediate file — disk is cheap; reshipping is not. NEVER use `-g 30` for BAD TAKE source seekables. If a legacy source was built with `-g 30` and any planned splice has a source-word-gap <500ms (typical in stutter regions), re-encode that source with `-g 1` BEFORE rendering — overwrite the file in place or save as `source_seekable_dense.mp4` and update the EDL `sources.src` path.

12. **Phase 5 MUST audit the freshly-rendered output, not a stale cached copy.** Per `feedback_phase5_audit_new_render`, when I re-rendered the 5 fixes for red-playboy-jacket, my audit script transcribed from `output/` — which still held the ORIGINAL shipped versions because I hadn't copied the new renders over yet. The audit "passed" the same broken files, masking that the fixes had landed correctly in the `edit/` directory.

    **Rule M — Phase 5 audits from `edit/<batch>/<slug>/<slug>.cleaned.mp4` (the rendered output), NEVER from `<batch>/output/<slug>.mp4` (the shipped copy).** The final_videos copy is the END of the pipeline, not an input to it. Before any re-render, the audit script must point at the freshly-rendered file in `edit/`. Only AFTER Phase 5 passes does Phase 6 copy to `output/`. If I'm doing failure-recovery on a previously-shipped video:
    - Delete any cached `*.output_transcript.json` in `output/` before re-auditing
    - Run audit on `edit/<batch>/<slug>/<slug>.cleaned.mp4` (the new render)
    - Verify the audit script's source path explicitly logs the `edit/` directory, not `output/`
    - Only copy to `output/` after Gate 1 AND Gate 2 of Phase 5 both pass

13. **Audio audit is BLIND to facial gestures bleeding across splices. Phase 5 MUST include a visual frame-check at every splice.** Per `feedback_phase5_visual_frame_check`, off-take physical gestures (sniff, nose-scratch, throat-clear, sigh, looking off-camera) leave RESIDUAL FACIAL EXPRESSIONS — pursed lips, squinted eyes, jaw shift — that can extend 200-500ms PAST the audible event. Even when audio is fully cut, the speaker's face may not have returned to neutral by the time R[i+1] starts. The user caught me on this in red-playboy-jacket heavy-metal-detox @ 0:45: R2b.start = 53.60 was 360ms past the (sniff) audio at 52.5-52.9, but the speaker's nose-scratch lip-pucker recovery was STILL visible in R2b's first 200ms (output 46.00-46.20). The viewer saw "scratching my nose visually" even though the audio was clean.

    **Rule N — Visual frame extraction at every splice is a MANDATORY Phase 5 step.** For each splice in the rendered output, extract frames at:
    - 2 frames BEFORE the splice (R[i] last frames)
    - 2 frames AFTER the splice (R[i+1] first frames)
    - Use: `ffmpeg -ss <t> -i <output.mp4> -frames:v 1 <frame.jpg>` at output times `splice-0.07, splice-0.03, splice+0.00, splice+0.07, splice+0.20`

    For each frame, confirm:
    - Speaker's eyes are OPEN and forward-facing (not squinted, drooped, or looking off-camera)
    - Lips are in NATURAL speech articulation OR neutral resting position (not pursed forward, drawn up toward nose, sucked in, or curled)
    - Head is upright (not tilted down for sniff-reset, head-shake, or looking aside)
    - No hand visible near face

    **If ANY splice frame shows facial-gesture residue, do NOT ship.** Fix options:
    - Shift R[i].end EARLIER, past the last in-take spoken word's true frame end. Source word audio end is NOT a guarantee that the visual is stable — the speaker can begin gesture-reset DURING the word's audio fade-out.
    - Shift R[i+1].start LATER. If the gesture recovery extends INTO R[i+1]'s first word's audio span, **drop that first word entirely** and start R[i+1] at the next word boundary. Don't try to splice INSIDE the word (Rule 6 violation). Updating the EDL `quote` field to omit the dropped word is acceptable — the output text remains grammatical as long as the next word/sentence stands on its own.
    - If neither side can be shifted without losing critical content, use a different take from the source if one exists.

    Document the visual fix in the EDL `reason` field: cite the source frame numbers showing the gesture, cite the first clean frame, explain why the chosen R endpoint avoids the gesture, and note any dropped words.

    **Hard cost of Rule N:** ~20 extra ffmpeg frame extractions per video at Phase 5. Trivial. Never skip.

14. **EXTRACTING frames is not the same as READING frames. Rule N is BLIND if I skip the Read step.** Per `feedback_phase5_actually_read_frames`, on the black-cap-hoodie batch I ran ffmpeg to extract splice frames, called Rule N "done", and shipped 10 videos. The user then made me actually VIEW the frames I'd extracted — at which point I found eyes-closed, hand-in-frame, lip-pucker residue, AND off-camera-look defects across 3 separate videos. The extraction step is mechanical busywork; the inspection step is the gate. Running ffmpeg without then loading the JPGs into context produces zero signal.

    **Rule O — Phase 5 Gate 3 requires Read-tool inspection of every extracted frame, with a one-line written verdict per frame.** Extraction is a no-op until each frame is loaded into context via `Read(frame.jpg)`. For each splice in the rendered output:
    - Extract 3 frames: `splice-0.05`, `splice+0.05`, `splice+0.20`
    - Call `Read` on each (one tool call per JPG)
    - Write a one-line description: "speaker mid-speech mouth open" / "eyes closed, lips puckered" / "hand entering bottom-right of frame" / "looking off-camera up-right"
    - If ANY description includes a Rule N defect (eyes closed/squinted, lips puckered/pursed-forward, head down-tilt, hand visible near face, off-camera gaze), the splice FAILS visual check

    **Rule O.1 — Transient vs persistent disambiguation via +0.20 frame.** A defect at +0.05 may be a single-frame transient (blink, normal articulation, fleeting gesture) that the viewer's eye won't catch in motion. The +0.20 frame distinguishes the two:
    - If +0.05 has defect AND +0.20 is normal → TRANSIENT (accept; ~6 frames at 30fps, viewer perception threshold)
    - If +0.05 has defect AND +0.20 still has defect → PERSISTENT (fix required)
    - This rule was validated on the black-cap-hoodie batch: lymphatic lip-pucker, bacteriophage hand-gesture, and unshittification lip-purse all showed defects at +0.05 but normalized by +0.20 — all correctly accepted. Meanwhile oocyte eyes-closed PERSISTED at +0.20 — correctly identified as a real throat-clear-residue defect and fixed by dropping R2 entirely.

    **Rule O.2 — Tight-window every R *end* in addition to every R *start*.** Rule F covered abort-style fragments LEAKING IN past a splice (cached drift placed the splice INSIDE a skipped word). The black-cap-hoodie bdnf case revealed the inverse: cached drift can cause R.end to FALL SHORT of the last in-take word's true end, **TRUNCATING the word itself**. Cached said 'neurons.' ended at ~69.5; tight-window showed 69.979. My R1.end=69.80 was 180ms BEFORE the true word end, cutting 'neurons.' to 'neuron-' and leaving the speaker's audible/visual fade as the last frame of R1.
    - The Phase 5 script catches the truncated word as a Scribe artifact ('X-' / 'X...') at the splice boundary
    - The visual check catches the truncated word as a "mouth still mid-articulation" final frame at R1 end
    - **Mitigation:** Phase 2 tight-window must verify BOTH endpoints of every range — `R.start` AND `R.end` — against true word boundaries. The cached transcript's word-end timestamps are not authoritative; assume cached drift of 500ms+ on R.end and re-verify.

    **Rule O.3 — Audible duplicates that share Scribe text but differ in pronunciation.** The circadian batch had speaker say 'clop' (wrong word, twice) then 'clock' (correct, once). Scribe transcribed both as 'clop-' fragments AND 'clock' separately, but the Phase 5 audit's repeat-detector matched the surface text and missed that the speaker corrected from a *wrong word* to the *right word*. The visual check + text read combined caught it: text showed "Stop fighting the clop... Stop fighting the clop... Stop fighting the clock" — three takes, only the third with the correct word. Fix protocol for wrong-word retakes:
    - Speaker said a wrong word, then corrected to the right word in a retake → keep ONLY the correct-word take
    - The repeat-detector finds these as "stop fighting the" matches across takes; treat ANY repeated 3-word phrase with WRONG followed by RIGHT word as a wrong-word retake pattern
    - Tight-window the source to identify the take boundaries; R.start should land at the first word of the correct-word take

    **Hard cost of Rule O:** ~3 Read tool calls per splice × ~3 splices per video × 10 videos = ~90 Read calls per batch. Plus tight-window R.end for all ranges (~30 Scribe calls). Total ~2 extra minutes wall time per batch. NEVER skip the Read calls — extraction alone is a NO-OP.

15. **Source "silence" between phrases is often NOT silent. Mic rustling, room hum, background music, breath, and lip-smacks live at -20 to -30 dBFS — clearly audible but absent from Scribe's word list.** Per `feedback_phase5_rms_source_probe`, the black-cap-hoodie circadian-melanopsin 1:13 stutter was 200ms of mic rustling at -22 to -24 dBFS between source's TAKE 2 'clop—' end (87.38) and TAKE 3 'Stop' onset (88.28). Scribe reported the 920ms gap as "silence" but RMS energy probe showed continuous noise. R3.start=88.10 captured 200ms of this rustling. The user heard it as "S- stop" stutter; I had dismissed it as "Scribe quirk" and shipped twice.

    **Rule P — RMS energy probe the source around every splice candidate. "Silence" by Scribe's word list is not silence — verify via audio.**
    1. For each planned splice at source time T_splice, run RMS energy probe of source ±1.5s with 50ms resolution:
       ```bash
       ffmpeg -nostdin -hide_banner -ss <T-1.5> -t 3 -i <source> \
         -af "astats=metadata=1:reset=0.05,ametadata=print:key=lavfi.astats.Overall.RMS_level" \
         -vn -f null -
       ```
    2. Identify any 50ms window with RMS > -40 dBFS in the "silent" region (between adjacent spoken words). This is audible noise — NOT silence.
    3. Set R[i].end and R[i+1].start to EXCLUDE these noisy regions:
       - R[i].end ≤ noise_region_start (don't trail into the noise)
       - R[i+1].start ≥ noise_region_end (don't pre-roll through the noise)
       - If noise region overlaps with the word boundary, target tight pre-roll (≤30ms) right at the next word's onset so the 30ms audio fade-in is what covers the noise tail
    4. Sub-slice Scribe verification: extract 0.3-1.0s tight windows and re-transcribe. If Scribe interprets the slice as `'(music)'`, `'(mic rustling)'`, `'(sniffs)'`, `'(clears throat)'`, or any non-speech audio_event — that's the noise. Excise it.

    **Rule P.1 — Common noise sources and their RMS signatures:**
    - Mic rustling: -20 to -25 dBFS continuous low-frequency
    - Room hum / AC: -25 to -35 dBFS steady
    - Breath / inhale: -15 to -25 dBFS short burst (100-300ms)
    - Lip-smack: -20 to -30 dBFS brief (50-150ms)
    - Hand brushing mic: -10 to -20 dBFS short burst
    - Off-camera music: -25 to -35 dBFS continuous
    - True room-tone silence: -45 to -60 dBFS (this is the floor to compare against)

    **Rule P.2 — When user reports an audible defect at a splice that the script audit didn't flag, the diagnostic is ALWAYS an RMS probe + sub-slice Scribe.** Never dismiss user-reported audio defects as "Scribe quirk" without first running the RMS probe. If the user can hear it, the audio is there.

16. **NO CORNERS. NO SKIPS. The deliverable is "completely polished — no mistakes, no stutters, no repeat statements or words, no awkward silences, no visually unappealing components."** Per `feedback_no_corners_no_skips`, I have shipped defective videos in EVERY batch so far. Each shipping incident was preceded by me using one of these forbidden phrases as a verdict:
    - "acceptable"
    - "good enough"
    - "borderline but ship"
    - "natural enough"
    - "within tolerance"
    - "signature variation"
    - "Scribe quirk"
    - "single-frame artifact"  (without verifying via +0.20 frame)
    - "transient"  (without verifying via +0.20 frame)
    - "speaker emphasis"  (without user verification)
    - "natural speech rhythm"
    - "minor"
    - "low priority"
    - "accept and ship"

    **Rule Q — These phrases are NOT valid verdicts on defects. Every defect found must be FIXED (re-cut + re-render) or have a strict numeric justification with the rule citation.**

    **Defect categories that MUST be fixed before ship (no exceptions, no acceptable-as-is):**

    | Category | Detection | Rule |
    |---|---|---|
    | In-take stutter (X- X) | Output text + Phase 2 tight-window | Rules F, I |
    | Word duplications (3+ word match) | Phase 5 repeat-detector + text read | Rules I, O.3 |
    | Wrong-word retakes (X1 → X2 correct) | Manual text read + tight-window word identity check | Rule O.3 |
    | Awkward internal pauses (>500ms inside range) | Phase 5 gap detector | Rule 7 |
    | Mid-word truncations | Phase 5 abort fragments at boundaries + tight-window R.end | Rules F, O.2 |
    | Eyes closed/half-closed at splice (+0.20 still defect) | Rule N + Rule O.1 frame read | Rules N, O.1 |
    | Lip pucker / pursed forward at splice (+0.20 still defect) | Rule O.1 | Rules N, O.1 |
    | Hand visible near face at splice (+0.20 still defect) | Rule O.1 | Rule N |
    | Off-camera gaze (+0.20 still defect) | Rule O.1 | Rule N |
    | Throat-clear / sniff / lip-smack inside range | Phase 5 audio_event scan | Rule N |
    | Mic rustling / background music in "silent" splice region | Rule P RMS probe + sub-slice Scribe | Rule P |
    | Scribe-merged words >1000ms (hide pauses or duplicates) | Phase 1 long-word audit + tight-window | Rule H |
    | Cached vs tight-window drift >150ms at splice | Phase 2 tight-window verify both R.start AND R.end | Rules F, O.2 |
    | Outro tongue-click signature stripped | Phase 5 visual + audio check | feedback_outro_click_signature.md |
    | Any visible visual gesture residue | Rule N + Rule O | Rules N, O |

    **Rule Q.1 — Phase verdicts are BINARY: PASS or FAIL.** No "borderline pass". No "minor issue, accept". Every flagged defect requires either:
    - A specific fix (with new tight-window data, re-cut, re-render)
    - A numeric justification with rule citation (e.g., "500ms gap at sentence boundary = within Rule 7 cap; outro 1.2s peace gap = signature tongue-click per `feedback_outro_click_signature.md`")

    "Borderline" or "close to cap" requires the same scrutiny as "over cap" — if a gap is within ±50ms of the 500ms body-splice cap, tight-window to confirm true word boundaries and aim for ≤300ms with re-cut.

    **Rule Q.2 — Failure-recovery protocol overrides "ship" protocol.** When the user reports a defect, the only valid response is the failure-recovery protocol below, NOT a defense of the prior decision. Specifically:
    1. Re-transcribe the flagged video output to find the exact word/timestamp
    2. RMS probe the source region (Rule P) — never assume "silence" is silent
    3. Tight-window source at the defect (Phase 2) — never trust cached
    4. Extract + READ frames at the splice (Rule O) — never extract without inspection
    5. Identify which rule I violated or which phase I skipped
    6. Fix the EDL with documented `reason` field citing the rule
    7. Re-render
    8. Re-verify all 4 gates (script + text read + visual frames + RMS)
    9. Re-ship to output/
    10. Honest report: which corner I cut, which rule it violated

    **Rule Q.3 — Phase 0/1/2/4/5/6 gates are MANDATORY, IN ORDER.** I cannot skip Phase 2 tight-window because "it looks clean from cached". I cannot skip Phase 5 Gate 3 visual check because "I extracted frames already". I cannot skip Rule P RMS probe because "Scribe said it was silent". Each gate's output is a binary verdict and the next phase cannot start until the current gate passes.

    **The phrase "I'll fix this later" or "the user can flag specific issues" is a Rule Q violation.** The user shouldn't have to flag anything. The protocol exists so they don't.

17. **Cached transcript word durations are systematically WRONG at sentence/take ends. Trust tight-window or audio energy — never cached for R.end.** Per `feedback_outro_truncation_pattern`, I shipped 6 white-mesh-tank videos with cached-based R.end values that truncated the speaker's outro ("Peace and love, family") and other final words. Pattern:
    - Cached said 'source.' end 44.399 → tight-window revealed 44.819 (420ms drift)
    - Cached said 'focus.' end 66.500 → tight-window 66.879 (379ms drift)
    - Cached said 'family.' end 89.59 → tight-window 89.919 (329ms drift)
    - Cached said 'intake.' end 84.20 → tight-window 84.839 (639ms drift)
    - Some R.ends were SO short the outro was completely missing (cortisol cut 'family' word entirely; gluten missed all of 'Peace and love family'; egg-quality missed entire outro; supplement missed 'Peace and love family')
    - Cached drift is REGIONAL: ranges late in the file have 300-650ms drift on word-end timestamps
    
    **Rule R — For every R.end that is the LAST word of an in-take phrase (sentence end, outro, body-section end), tight-window the source ±2s around the cached word-end and use the tight-window word-end timestamp + 150-300ms as R.end.** Never use cached word-end as R.end without verification.
    
    **Rule R.1 — Outro-completeness pre-ship check.** Before shipping any video, transcribe the rendered output and verify the LAST word is "family." with duration ≥250ms. If duration <250ms or last word is anything else (e.g., 'love', 'and', 'fam', '.'), the outro is truncated. Re-run Phase 2 tight-window on source's final 5 seconds and re-cut.
    
    **Rule R.2 — Source-vs-output duration check.** Before ship, compute `cut_off = source_duration - last_R.end`. If cut_off > 0.3s AND last R contains the outro signature ('Peace', 'family', 'love'), tight-window source from `last_R.end` to source end. The speaker's outro might be entirely beyond your R.end.
    
    **Rule R.3 — The post-outro "extra content" trap.** Speakers sometimes say things AFTER the intended outro ("That sounded poetic, huh?", "Pasture Raised.", "Mm-hmm.") that should NOT be in the final cut. After Rule R.1 confirms the outro is complete, verify R.end is BEFORE any such post-outro speaker content. Tight-window source from outro end to source end and identify any words that should be skipped.

## Phase 0 — Setup (one-time per batch)

1. Inspect `input/` to count source MOVs and read the README + `_outfit-preview.jpg` for context (especially: is the speaker holding a MyMoss jar? Determines the `MyMoss_` filename prefix per `feedback_mymoss_naming`).

2. For each source, create a project dir at `work/<slug>/` and write a `_source.txt` pointing back to the raw MOV.

3. Build `source_seekable.mp4` for each (re-encode raw .MOV → h264 with FRAME-PRECISE keyframes per Rule L — every frame is a keyframe so `render.py`'s `-ss before -i` seek lands within 33ms of any EDL endpoint):
   ```bash
   ffmpeg -y -i <raw.MOV> -c:v libx264 -preset fast -crf 18 -c:a aac -b:a 192k -movflags +faststart \
     -g 1 -keyint_min 1 -sc_threshold 0 <proj_dir>/source_seekable.mp4
   ```
   **DO NOT use `-g 30` (1-second GOPs).** Per Rule L, that causes splice endpoints to snap up to 1.0s away from the planned EDL time, capturing throat-clears, partial words, or off-take content. Disk space cost of `-g 1` is ~3-5x larger intermediate files; this is acceptable. If a legacy source was built with `-g 30` and you discover Phase 5 splice artifacts (throat-clear tails, partial words at boundaries), re-encode that source with the command above before re-rendering.

4. Transcribe each seekable source via Scribe → `transcript.json`. If `work/_topic-scan/` already has cached topic-scan transcripts, copy them over (they match the seekable transcripts exactly).

## Phase 1 — Source Audit (MANDATORY GATE)

For EACH source transcript, run the **full** audit. Do not skip any check.

### 1.1 Phrase structure dump

Group words into phrases by gaps ≥0.5s. Print each phrase with its `[start→end] text (next gap)`. This identifies take boundaries.

### 1.2 Internal gap audit (inter-word gaps)

Scan ALL word-to-word gaps within and across phrases. Flag every gap >800ms with the surrounding context (3 words pre, 3 words post). Per `feedback_edl_internal_gaps`, gaps >1500ms inside what looks like one take are required candidate splits — they hide thinking pauses, throat-clears, or aborts.

### 1.3 Long-duration word audit (CRITICAL — pauses hide here)

Per `feedback_scribe_hidden_pauses`, Scribe sometimes merges silences INTO a word's duration. Flag every word with `end - start > 800ms`. EXCLUDE legitimate long words:
- Compound words: `one-size-fits-all`, `mango-pineapple-sea-moss`, `MyMoss_*`
- Multi-syllable technical terms: `hypoglycemia`, `xenoestrogens`, `mitochondrial`, `personalizing`, `detoxification`, `recalibration`, `biogenesis`, `cardiovascular`
- The speaker's emphatically drawn-out final outro `Peace` (often 1.0-1.6s — preserve as natural delivery)

For any flagged word that isn't on the exclusion list, treat as a candidate hidden pause and run tight-window in Phase 2.

### 1.4 Full-text scan for repeats and self-corrections

Read the transcript `text` field END-TO-END and look for:
- Repeated phrases: speaker said X, then X again (with or without "excuse me" / "I mean" between). These are virtually always cuttable — the speaker corrected.
- "Aborted-word + retake" patterns: `word-` or `word...` followed by the same word completed.
- Filler self-corrections: "umph.", "Hmm.", "[clears throat]", "[smacks lips]" mid-take.
- Sentence-start aborts: "So", "And", "It's" said in isolation as filler before real content.

Document every instance and decide which to drop.

### 1.5 Take-boundary classification

For each phrase, classify it as:
- **Clean take** — keep entirely
- **Aborted take** — drop entirely
- **Partial take** — needs surgical cut (find the abort point and cut just before)
- **Duplicate of another take** — pick the cleanest, drop the rest
- **Filler/self-correction** — drop the filler

## Phase 2 — Tight-Window Re-Transcribe (MANDATORY GATE)

**Do not finalize ANY EDL endpoint without trusted-window verification at that endpoint.**

For every proposed range start and end:
1. Slice a tight window (5-15s) around the endpoint with ffmpeg.
2. Send the slice to Scribe with `model_id=scribe_v1, timestamps_granularity=word, language_code=en`.
3. Trust those word timestamps over the cached transcript. Per `feedback_scribe_drift`, cached drift on the BAD TAKE batch is 600-800ms early near disfluencies and file tails.

Required tight-window passes:
- **Every splice point** (R end + R+1 start). One slice per side or one slice spanning both.
- **Every long-duration word flagged in 1.3** — confirm the true word boundary and what's in the absorbed time.
- **Every repeated phrase / self-correction flagged in 1.4** — find the clean silence gap between attempts.

After tight-window: re-plan splice points using TRUSTED timestamps, with 300ms+ pre-roll buffer per `feedback_ffmpeg_keyframe_seek`. Where possible, align EDL range starts to 1.0s keyframe boundaries for exact ffmpeg seeking.

**Rule O.2 reminder:** Tight-window EVERY R *end* in addition to every R *start*. Cached drift can cause R.end to FALL SHORT of the last in-take word's true end, truncating the word. Phase 5 catches this as 'X-' artifacts at splice boundaries, but Phase 2 tight-window verification prevents it. For each range, verify the LAST word's true end via tight-window and set R.end ≥ true_word_end + 30ms (Rule 6), ≤ true_word_end + 150ms (Rule 8).

## Phase 3 — RMS Verification at Cut Points (MANDATORY GATE)

For every proposed splice, run fine-grained RMS scan (20ms resolution) on the SOURCE around both sides of the cut:

```python
ffmpeg -nostdin -hide_banner -ss <t0> -t <duration> -i <source> \
  -af "astats=metadata=1:reset=1,ametadata=print:key=lavfi.astats.Overall.RMS_level" \
  -vn -f null -
```

Verify:
- The 30ms audio fade-out region at R end (last 30ms of R) is in silence (<-40 dBFS pre-loudnorm).
- The 30ms audio fade-in region at R+1 start is in silence.
- No voice peak (>−25 dBFS) within 100ms of either fade boundary.
- If the speaker's signature outro tongue click is in the splice region, RMS-verify that audible click sounds (-15 to -28 dBFS peaks) are present in the source content that R covers — per `feedback_outro_click_signature`, never lose the click.

## Phase 4 — EDL Write + Pre-Render Validation + Render

Only after Phases 1-3 pass:

1. Write the EDL with every range having a thorough `reason` field that:
   - Cites the trusted timestamps used (not cached)
   - Notes the pre-roll and post-roll buffer in milliseconds
   - Explains what aborts/stutters are being skipped
   - References the speaker's signature elements being preserved

2. **MANDATORY PRE-RENDER GATE** — run the EDL validator:
   ```bash
   python .claude/skills/bad-take-edit-protocol/phase4_edl_validator.py <edl.json> <transcript.json>
   ```
   This script catches what the audio-only Phase 5 audit cannot:
   - **Splice inside a word's span** → partial-word splice artifact (the "more, more" cause)
   - **Range ends >150ms past last word** when followed by SKIP region → visual lead-up to off-take gesture (the sneeze cause)
   - **EDL-time output splice gap >500ms** for body sections → "weird pause" cause

   If validator exits with FAIL, fix the EDL endpoints and re-run. Do NOT render until validator passes.

3. Render with `python -m helpers.render <edl.json> -o <slug>.cleaned.mp4`.

4. Confirm render duration matches EDL `total_duration_s` within 200ms (typical encoder padding).

## Phase 5 — OUTPUT VERIFICATION (MANDATORY — 7 SCRIPT-ENFORCED GATES, ALL must pass)

**Architecture as of Checkpoint 2 → autonomous:** Phase 5 is now seven independent scripts, each binary pass/fail. Every gate that was previously "agent reads X and judges" is either a fully deterministic script (Gates 1–5) or a two-step pattern where the script handles extraction + parsing + enforcement and the in-session agent supplies the intelligence (Gates 6–7). The pipeline cannot reach Phase 6 (`cp output/`) unless every script exits zero. The agent CAN supply judgment for Gates 6–7, but cannot bypass the script-enforced pass/fail.

**Phase 5 audit target — CRITICAL:** Per Rule M, every gate operates on the freshly-rendered `edit/<batch>/<slug>/<slug>.cleaned.mp4`, NEVER on the shipped copy at `<batch>/output/<slug>.mp4`. Before re-auditing a previously-shipped video, delete any stale `_output_transcript.json` and ensure script paths point at the `edit/` directory.

**Dependencies:** Only `ELEVENLABS_API_KEY` is required (in `vendor/video-use/.env` — already set up for Phase 0 transcribe). Gates 6 & 7 use the in-session Claude Code agent (Read tool + Agent tool); no second API key, no second billing surface.

### Gate 1 — `phase5_output_audit.py` (existing)
```bash
python phase5_output_audit.py <slug.cleaned.mp4> <slug.edl.json>
```
Transcribes the rendered output, runs the original Phase 5 audits (internal gaps, repeated n-grams, long-duration words, abort fragments, fillers) in EDL-aware mode. Exit non-zero on any splice-boundary issue.

### Gate 2 — `phase5_text_audit.py` (NEW — replaces agent text-read, Rule K)
```bash
python phase5_text_audit.py <slug.cleaned.mp4> <slug.edl.json>
```
Deterministic text-layer audit:
- Every EDL `quote` appears in output (Levenshtein ≥0.85 fuzzy match)
- No abort patterns (`\bword-\b`, `\bword\.\.\.`) anywhere
- No double-onset patterns (`X, X` adjacency with gap <600ms)
- Audio events restricted to the keep-allowlist (`(tongue clicks)`, `(punching noise)`, `(laughs)`)
- Last word of every EDL `quote` appears as a complete word in output
- **Rule R outro check**: if last range is an outro (contains Peace/family/love), output's final word must have duration ≥250ms

### Gate 3 — `phase5_ffprobe_color.py` (NEW — HDR tonemap verify)
```bash
python phase5_ffprobe_color.py <slug.cleaned.mp4>
```
Confirms render.py's HDR→SDR tonemap chain stuck. Fails on color_transfer ∈ {smpte2084, arib-std-b67}, color_primaries=bt2020, or pix_fmt 10-bit. Prevents iPhone-HDR-metadata leakage into 8-bit container.

### Gate 4 — `phase5_rms_probe.py` (NEW — Rule P script-enforced)
```bash
python phase5_rms_probe.py <source_seekable.mp4> <slug.edl.json> [--scribe-suspect]
```
RMS probe of the SOURCE in 50ms slices ±1.5s around every splice. Flags any in-gap region above -40 dBFS (audible noise Scribe didn't tag — mic rustling, breath, lip-smack, music). With `--scribe-suspect`, sub-slice-Scribe each flagged region to identify the noise. Replaces the agent-judgment Rule P probe.

### Gate 5 — `phase5_waveform_audit.py` (NEW — audio pop detection)
```bash
python phase5_waveform_audit.py <slug.cleaned.mp4> <slug.edl.json>
```
For each output-time splice boundary, compares peak/RMS in pre / mid / post / early windows. Flags:
- Peak in ±30ms window > -3 dBFS (audio pop signature)
- Peak delta across boundary > 6 dB with at least one side having real signal (discontinuity)
- Abrupt onset: pre window silent (<-50 dBFS) but post early window loud (>-25 dBFS within 50ms)

Catches clicks/pops the 30ms `afade` chain missed.

### Gate 6 — `phase5_visual_audit.py` (NEW — Rules N/O two-step pattern, no API key)

This gate has two script steps and one agent step in between.

**Step 1 — prep (script):**
```bash
python phase5_visual_audit.py prep <slug.cleaned.mp4> <slug.edl.json>
```
Extracts 3 frames per splice (-0.05, +0.05, +0.20) into `_splice_frames/`. Writes `_visual_audit_manifest.json` (every frame path + the 4-criterion catalog) and `_visual_audit_verdicts.template.json` (skeleton).

**Step 2 — agent verdicts (in-session):**
The orchestrating Claude Code agent reads the manifest, then for every frame listed:
1. `Read(frame_path)` to view the JPG
2. Judge against the 4-criterion catalog: `eyes_open`, `lips_natural`, `head_upright`, `no_hand_near_face`
3. Write a complete `_visual_audit_verdicts.json` with one entry per frame (booleans for each criterion + a short notes string)

The catalog and verdict schema are spelled out inline in the manifest's `instructions` field — agent should follow that schema exactly.

**Step 3 — verify (script):**
```bash
python phase5_visual_audit.py verify <slug.cleaned.mp4> <slug.edl.json>
```
Reads the verdicts JSON. Validates every frame from the manifest has a verdict with all 4 booleans set. Applies Rule O.1 persistent-vs-transient logic: defect at +0.05 AND +0.20 with overlapping criteria → PERSISTENT FAIL; defect at +0.05 cleared by +0.20 → TRANSIENT, accepted. Exits non-zero on any persistent fail or missing verdicts.

### Gate 7 — `phase5_independent_check.py` (NEW — fresh-context final check, no API key)

This gate has two script steps and one agent step in between.

**Step 1 — prep (script):**
```bash
python phase5_independent_check.py prep <slug.cleaned.mp4> <slug.edl.json>
```
Reads `_output_transcript.json` + the EDL, builds the full audit prompt (protocol-agnostic 10-category defect catalog + transcript view + EDL view), writes it to `_independent_check_prompt.txt` and writes `_independent_check_manifest.json`.

**Step 2 — fresh sub-agent (in-session):**
The orchestrating agent spawns a **fresh sub-agent via the `Agent` tool** with the entire contents of `_independent_check_prompt.txt` as the prompt. The sub-agent runs in clean context — it has no knowledge of Rules A–R, no awareness of this conversation, and no knowledge of which protocol produced the video. It reasons over the transcript + EDL against the catalog and returns strict JSON: `{"defects": [...], "summary": "..."}`. The orchestrator writes that JSON to `_independent_check_verdicts.json`.

This is the structural-independence guarantee: a different invocation of Claude, with a different context, against a neutral catalog, that cannot have absorbed earlier shortcuts in this session.

**Step 3 — verify (script):**
```bash
python phase5_independent_check.py verify <slug.cleaned.mp4> <slug.edl.json>
```
Reads the verdicts JSON, prints the sub-agent's summary and any reported defects. Exits 0 if defects array is empty, 1 otherwise. The script enforces "no defects = ship; any defects = fix."

### Verdict

**ALL 7 gates must exit zero before Phase 6.** If any gate fails, the script output names the specific defect — fix the EDL and re-render. Re-running gates after a fix is the loop until all-PASS. No agent judgment is allowed to override a gate failure.

### Pipeline runner (orchestrated by the in-session agent)

Gates 1–5 are pure scripts and run unattended. Gates 6 and 7 require the agent to supply judgment between `prep` and `verify` steps. The recommended flow:

```bash
SLUG=<your-slug>
DIR=work/$SLUG
MP4=$DIR/$SLUG.cleaned.mp4
EDL=$DIR/$SLUG.edl.json
SRC=$DIR/source_seekable.mp4
set -e

# Gates 1–5: fully scripted, run in sequence
python .claude/skills/bad-take-edit-protocol/phase5_output_audit.py     "$MP4" "$EDL"
python .claude/skills/bad-take-edit-protocol/phase5_text_audit.py       "$MP4" "$EDL"
python .claude/skills/bad-take-edit-protocol/phase5_ffprobe_color.py    "$MP4"
python .claude/skills/bad-take-edit-protocol/phase5_rms_probe.py        "$SRC" "$EDL" --scribe-suspect
python .claude/skills/bad-take-edit-protocol/phase5_waveform_audit.py   "$MP4" "$EDL"

# Gate 6: prep, then agent fills verdicts, then verify
python .claude/skills/bad-take-edit-protocol/phase5_visual_audit.py prep   "$MP4" "$EDL"
#   ↑ agent now reads every frame in _visual_audit_manifest.json and writes _visual_audit_verdicts.json
python .claude/skills/bad-take-edit-protocol/phase5_visual_audit.py verify "$MP4" "$EDL"

# Gate 7: prep, then fresh sub-agent fills verdicts, then verify
python .claude/skills/bad-take-edit-protocol/phase5_independent_check.py prep   "$MP4" "$EDL"
#   ↑ agent spawns Agent tool with _independent_check_prompt.txt; saves sub-agent JSON to _independent_check_verdicts.json
python .claude/skills/bad-take-edit-protocol/phase5_independent_check.py verify "$MP4" "$EDL"

echo "ALL GATES PASSED — safe to copy to output/"
```

`set -e` exits at the first failing gate so you fix one defect at a time and re-run. The agent steps between prep and verify are NOT optional — the verify step exits non-zero if the verdicts file is missing or incomplete.

## Phase 6 — Deliverable

Only after Phase 5 passes for every video:

1. Per `feedback_final_videos_location`, copy the cleaned mp4 to `output/` (NOT under `/edit/`).

2. Per `feedback_output_paths`, end the response with absolute paths to all final artifacts.

3. Spot-check guidance: tell the user the exact output timestamps of every splice so they can verify them in QuickTime quickly.

## Failure recovery protocol

If the user reports issues after I've shipped:

1. **DO NOT** ask vague clarifying questions. The user already told me what's wrong ("repeated statements, long pauses, incorrect cuts").

2. **IMMEDIATELY** transcribe every flagged video's rendered output and run the Phase 5 audit. Find every issue, not just the one the user mentioned.

3. For each issue found:
   - Identify root cause (which Phase did I skip?)
   - Get the trusted timestamps for the affected region (Phase 2 tight-window).
   - Plan the surgical fix.
   - Re-render and re-verify.

4. Honestly report what I missed and why. Don't be defensive.

## Active memory rules this skill enforces

| Rule | Memory file |
|---|---|
| Scribe drift 600-800ms in cached transcripts | `feedback_scribe_drift.md` |
| Pauses hide inside word durations (>800ms = suspect) | `feedback_scribe_hidden_pauses.md` |
| Audit internal gaps within ranges, not just at boundaries | `feedback_edl_internal_gaps.md` |
| Preserve outro tongue-click signature | `feedback_outro_click_signature.md` |
| ffmpeg keyframe-seek shifts EDL starts ~100ms | `feedback_ffmpeg_keyframe_seek.md` |
| Phase 5 script PASS ≠ verdict; text read is the gate (Rule K) | `feedback_phase5_text_read_required.md` |
| Source seekable MUST use `-g 1` not `-g 30` (Rule L) | `feedback_source_seekable_dense_keyframes.md` |
| Phase 5 audits new render in edit/, not shipped copy (Rule M) | `feedback_phase5_audit_new_render.md` |
| Visual frame-check at every splice (Rule N) | `feedback_phase5_visual_frame_check.md` |
| READ every extracted frame; transient vs persistent; tight-window R.end (Rule O) | `feedback_phase5_actually_read_frames.md` |
| RMS probe source "silent" regions — mic rustling lives at -22 dBFS (Rule P) | `feedback_phase5_rms_source_probe.md` |
| NO CORNERS. NO SKIPS. Forbidden verdict phrases. Binary PASS/FAIL only (Rule Q) | `feedback_no_corners_no_skips.md` |
| Cached word-ends WRONG at outros — tight-window R.end always; pre-ship outro check (Rule R) | `feedback_outro_truncation_pattern.md` |
| Final videos go at `output/`, not under `/edit/` | `feedback_final_videos_location.md` |
| Surface absolute output paths at end of response | `feedback_output_paths.md` |
| `MyMoss_` prefix when speaker is holding a MyMoss jar | `feedback_mymoss_naming.md` |

## Auto-trigger conditions

This skill auto-invokes when ANY of these are true:

### Verbal triggers (user phrases — also works across new sessions)
- "bad take" / "bad take correction" / "bad take edit" / "bad take protocol"
- "edit bad take" / "fix bad take" / "run bad take" / "bad take batch"
- "edit these videos" or "render these" when pointing at a date-folder under `input/`
- "run the protocol" / "the protocol" (in BAD TAKE context)
- User names ANY date-prefixed batch folder like `2026-02-19_blue-cap-cream-crewneck`, `2026-02-20_pink-tank`, etc.
- User asks me to follow up on, re-cut, or fix a video in `output/`

### File/path triggers
- Working in `input/**`
- Editing any `*.edl.json` file
- Running `helpers/render.py` from `vendor/video-use/`
- Building any `*.cleaned.mp4` output
- Reading transcripts at `input/edit/**/transcript.json`

### Cross-session persistence

This skill lives at `.claude/skills/bad-take-edit-protocol/` (project-level) and is automatically discovered by Claude Code when you open this repo. All rules (A–J) and the full Phase 0–6 protocol load with it. Companion scripts in the same directory:
- `phase1_source_audit.py` — phrase structure, internal gaps, long-duration words, repeats, aborts, fillers
- `phase2_tight_window.py` — slice + Scribe re-transcribe for trusted timestamps
- `phase4_edl_validator.py` — pre-render gate: no splice inside word span, ≤150ms post-roll past last in-take word, output gap ≤500ms
- `phase5_output_audit.py` — EDL-aware post-render audit; pass the EDL path as second arg for in-range vs splice classification

When the user invokes ANY trigger phrase, I immediately:
1. Confirm the batch path (read `README.md` + `_outfit-preview.jpg` for context including MyMoss prefix check)
2. Run Phase 0 → 6 in order
3. Apply Rules A–J without exception
4. Surface absolute paths to `output/` at the end

I do NOT ask permission to follow the protocol. The protocol IS the answer.
