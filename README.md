# Super Correction

**Drop raw talking-head videos in. Get back clean cuts — every bad take, stutter, restart, dead-air pause, and off-camera gesture removed — with no manual review.**

Super Correction is an autonomous "bad take" editor. It transcribes your footage, finds every fluffed line / restart / hidden pause, plans surgical cuts, renders the clean version, then runs **7 script-enforced verification gates** before it will hand you the file. The gates exist because naive "just cut the silences" automation reliably ships defects (truncated words, repeated sentences, throat-clears bleeding across cuts). This pipeline was built by finding those defects the hard way and encoding a rule against each one.

> **This is a Claude Code project, not a standalone CLI.** The cut decisions and the final human-equivalent checks are made by an agent (Claude Code) operating under script-enforced gates — that combination is *why* the output is clean. A pure `python clean.py` would be faster to pitch and would ship broken videos. This is honest about what it is.

---

## What you need

- **[Claude Code](https://claude.com/claude-code)** — the orchestration runs here.
- **ffmpeg** (+ ffprobe) on PATH — `brew install ffmpeg` / `apt install ffmpeg`.
- **Python ≥ 3.10**.
- **An ElevenLabs API key** — Scribe is the only external API used (speech-to-text). Metered per audio-minute. <https://elevenlabs.io>

## Quickstart

```bash
git clone <your-fork-url> super-correction
cd super-correction
./setup.sh                       # checks deps, makes .venv, vendors the render engine
#  → put your key in .env:  ELEVENLABS_API_KEY=sk_...
```

Then:

1. Drop raw videos into **`input/`** (`.MOV`, `.mp4`, `.m4v`).
2. Open the folder in **Claude Code**.
3. Say: **`run super correction`**
4. Cleaned videos appear in **`output/`**. Each run ends with the exact output timestamps of every cut so you can spot-check in seconds.

Re-run readiness check anytime: `.venv/bin/python scripts/preflight.py`.

## What it does (Phases 0 → 6)

| Phase | What happens | Gate |
|---|---|---|
| 0 | Re-encode each raw clip to a frame-precise seekable; transcribe with Scribe | — |
| 1 | Source audit: phrase structure, internal gaps, hidden long-duration words, repeats | must pass |
| 2 | Tight-window re-transcribe every cut endpoint (cached transcripts drift; never trusted) | must pass |
| 3 | RMS check at every cut point (Scribe "silence" ≠ actual silence) | must pass |
| 4 | Write the edit decision list, run the pre-render validator, render | validator must pass |
| 5 | **7 gates**: output audit · text audit · color · RMS probe · waveform · visual frames · independent cross-check | all 7 must pass |
| 6 | Ship to `output/` | only after every gate green |

Full mechanics, the rule set (A–R), and honest limitations: **[docs/HOW-IT-WORKS.md](docs/HOW-IT-WORKS.md)**.

## Honest scope

- **Built for single-speaker talking-head footage** (the "creator records takes, fluffs lines, restarts" case). It is not a multicam / B-roll / music-video editor.
- **It removes bad takes; it does not rewrite content.** It will not paraphrase, reorder ideas, or add graphics. (Graphics are a separate pipeline.)
- **Speaker signatures are preserved on purpose** — catchphrases, intentional comedic beats, the sign-off cadence. It cuts mistakes, not personality.
- **Quality comes from the gates, not speed.** A clip can take several transcription passes. That's the point — it ships clean without you watching it.
- **Cost:** ElevenLabs Scribe is metered. Expect multiple short re-transcribes per clip (tight-window verification) on top of the full-file pass.

## Layout

```
input/      ← drop raw videos here          (gitignored)
output/     ← clean videos land here         (gitignored)
work/       ← per-video intermediates        (gitignored)
.claude/skills/bad-take-edit-protocol/       ← the protocol + phase gate scripts
vendor/video-use/                            ← render + Scribe engine (setup.sh clones, pinned)
scripts/preflight.py                         ← readiness check
setup.sh                                     ← one-time install
```

MIT licensed. Uses [browser-use/video-use](https://github.com/browser-use/video-use) (MIT) for render + transcribe.
