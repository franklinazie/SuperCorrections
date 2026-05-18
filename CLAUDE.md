# Super Correction — project guide for Claude Code

This repo IS the Super Correction pipeline. When the user opens it and says
anything like **"run super correction"**, **"clean these"**, **"edit the
videos"**, or just drops files in `input/`:

1. **Invoke the `bad-take-edit-protocol` skill** (project-level, at
   `.claude/skills/bad-take-edit-protocol/SKILL.md`). It is MANDATORY and
   self-contained — every rule (A–R) and Phase 0–6 gate is in it.
2. **Process every video in `input/`** (`.MOV`, `.mp4`, `.m4v`). One slug per
   file = slugified filename stem.
3. **Paths are repo-relative** (cwd = repo root):
   - raw input → `input/`
   - per-video work (seekable, transcript, EDL, render) → `work/<slug>/`
   - shipped clean video → `output/<slug>.mp4` (Phase 6, end of pipeline)
   - render + Scribe transcribe engine → `vendor/video-use/`
     (`python -m helpers.render ...` / `helpers/transcribe.py`, run from there)
   - `ELEVENLABS_API_KEY` → loaded from `.env`
4. **No shortcuts.** Every phase gate must pass in order. Gates 1–5 are
   deterministic scripts; Gates 6–7 are the two-step pattern where you (the
   in-session agent) supply judgment but cannot bypass the script verdict.
   The pipeline cannot reach `output/` unless every gate exits zero AND the
   Phase 5 Gate-2 text read passes.
5. **Always use the project venv interpreter** for every script: run
   `.venv/bin/python ...` (never bare `python`) — for `scripts/preflight.py`,
   the phase gate scripts, and `vendor/video-use` (`cd vendor/video-use &&
   ../../.venv/bin/python -m helpers.render ...` and `helpers/transcribe.py`).
   The deps live in `.venv`, not system Python.
6. Before starting, run `.venv/bin/python scripts/preflight.py`. Exit 0/2 =
   proceed (2 just means the user still needs to paste their key — tell them).
   Exit 1 = abort and show the printed fix list.
6. End every run with the absolute `output/` paths and the per-splice output
   timestamps so the user can spot-check quickly.

Do not modify the phase scripts or SKILL.md to make a video "pass" — fix the
EDL and re-render. The gates exist because naive automation ships defects.
