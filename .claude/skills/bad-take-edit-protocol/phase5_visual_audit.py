"""Phase 5 Gate 6 — Rules N/O visual frame check, two-step in-session pattern.

This script does NOT call any external API. It separates the deterministic
file work (frame extraction, verdict parsing, pass/fail enforcement) from
the intelligence step (looking at frames and judging), which is performed
by the in-session Claude Code agent via the Read tool.

Workflow (orchestrated by the agent during a Claude Code session):

  Step 1 — PREP (script):
      python phase5_visual_audit.py prep <slug.cleaned.mp4> <slug.edl.json>
    Extracts 3 frames per splice (-0.05, +0.05, +0.20) into _splice_frames/,
    writes _visual_audit_manifest.json describing every frame + the catalog,
    and writes _visual_audit_verdicts.template.json (a skeleton the agent
    fills in).

  Step 2 — AGENT (the orchestrating Claude in-session):
    For every frame listed in the manifest, the agent calls Read(frame_path)
    and judges against the 4-criterion catalog, then writes a complete
    _visual_audit_verdicts.json (one entry per frame).

  Step 3 — VERIFY (script):
      python phase5_visual_audit.py verify <slug.cleaned.mp4> <slug.edl.json>
    Reads _visual_audit_verdicts.json, validates every frame from the manifest
    has a verdict, applies Rule O persistent-vs-transient logic, and exits 0
    if all splices pass or 1 on any persistent fail.

The script enforces pass/fail; the agent supplies the visual judgment. Faking
verdicts is possible in theory but defeats the gate the same way skipping
Rule O ever did — this gate is the script-enforced version of the existing
Rule O contract.

Catalog (4 criteria, all must be true for a frame to PASS):
  eyes_open          — eyes clearly open, looking forward
  lips_natural       — speech articulation or neutral rest (not puckered, sucked in, smacking)
  head_upright       — upright, not tilted down/aside or mid-shake
  no_hand_near_face  — no hand visible near nose/mouth/face
"""
from __future__ import annotations
import json, subprocess, sys
from pathlib import Path

FRAME_OFFSETS_S = [-0.05, 0.05, 0.20]
CRITERIA = ["eyes_open", "lips_natural", "head_upright", "no_hand_near_face"]

CATALOG_INSTRUCTIONS = """For every frame listed in this manifest, call Read(path) to view the JPG, then write a verdict entry to _visual_audit_verdicts.json with this shape:

{
  "splices": [
    {
      "index": <splice index, 1-based>,
      "output_time_s": <float>,
      "verdicts": [
        {
          "offset_s": -0.05 | 0.05 | 0.20,
          "path": "<frame_path>",
          "eyes_open": true | false,
          "lips_natural": true | false,
          "head_upright": true | false,
          "no_hand_near_face": true | false,
          "notes": "one short sentence on anything notable"
        }
        // ... one entry per frame
      ]
    }
    // ... one splice entry per splice
  ]
}

Pass criteria:
  eyes_open          — eyes clearly OPEN, looking forward at camera. False if drooping, squinting, mid-blink, or off-camera.
  lips_natural       — lips in natural speech articulation or neutral rest. False if pursed forward, drawn up toward nose, sucked in, curled, smacking, or recovering from gesture.
  head_upright       — head upright, neutral. False if tilted down (sniff reset), tilted aside (looking away), or mid-head-shake.
  no_hand_near_face  — no hand visible in frame near face/nose/mouth. False if hand touching, near, or just leaving the face.

After writing _visual_audit_verdicts.json, run the verify step:
    python phase5_visual_audit.py verify <mp4> <edl>
The script will apply Rule O persistent-vs-transient logic and report PASS or FAIL."""

def output_splice_times(edl: dict) -> list[float]:
    ranges = edl.get("ranges", [])
    splices = []
    cum = 0.0
    for i, r in enumerate(ranges):
        cum += r["end"] - r["start"]
        if i < len(ranges) - 1:
            splices.append(cum)
    return splices

def extract_frame(video: Path, t: float, out_path: Path) -> None:
    cmd = [
        "ffmpeg", "-y",
        "-ss", f"{max(0.0, t):.3f}",
        "-i", str(video),
        "-frames:v", "1",
        "-q:v", "3",
        str(out_path),
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

def cmd_prep(mp4_path: str, edl_path: str) -> int:
    mp4 = Path(mp4_path)
    edl_p = Path(edl_path)
    if not mp4.exists(): print(f"FILE NOT FOUND: {mp4}", file=sys.stderr); return 1
    if not edl_p.exists(): print(f"EDL NOT FOUND: {edl_p}", file=sys.stderr); return 1
    print(f"# Phase 5 Visual Audit (Rules N/O) — PREP step: {mp4.name}")
    print()

    edl = json.loads(edl_p.read_text())
    splices = output_splice_times(edl)
    proj_dir = mp4.parent
    frames_dir = proj_dir / "_splice_frames"

    if not splices:
        print("  (single-range EDL — no splices, no frames to extract)")
        # Write empty manifest + verdicts so the verify step trivially passes
        manifest = {"version": 1, "mp4": str(mp4), "edl": str(edl_p), "splices": [], "criteria": CRITERIA, "instructions": CATALOG_INSTRUCTIONS}
        (proj_dir / "_visual_audit_manifest.json").write_text(json.dumps(manifest, indent=2))
        (proj_dir / "_visual_audit_verdicts.json").write_text(json.dumps({"splices": []}, indent=2))
        print("# PREP COMPLETE — no splices, verify will pass trivially.")
        return 0

    frames_dir.mkdir(parents=True, exist_ok=True)
    # Clean any stale frames so verify can't pass on old data
    for old in frames_dir.glob("splice*.jpg"):
        old.unlink()

    manifest_splices = []
    print(f"  Extracting {len(splices)*len(FRAME_OFFSETS_S)} frames ({len(splices)} splices × {len(FRAME_OFFSETS_S)} offsets)")
    for i, t in enumerate(splices):
        idx = i + 1
        frame_entries = []
        for offset in FRAME_OFFSETS_S:
            ft = t + offset
            frame_path = frames_dir / f"splice{idx:02d}_t{offset:+.2f}.jpg"
            extract_frame(mp4, ft, frame_path)
            frame_entries.append({
                "offset_s": offset,
                "path": str(frame_path),
                "abs_time_s": ft,
            })
        manifest_splices.append({
            "index": idx,
            "output_time_s": t,
            "frames": frame_entries,
        })
        print(f"  splice {idx:02d} @ {t:.3f}s — 3 frames extracted")

    manifest = {
        "version": 1,
        "mp4": str(mp4),
        "edl": str(edl_p),
        "splices": manifest_splices,
        "criteria": CRITERIA,
        "frame_offsets_s": FRAME_OFFSETS_S,
        "instructions": CATALOG_INSTRUCTIONS,
    }
    manifest_path = proj_dir / "_visual_audit_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2))

    # Write a template verdicts file so the agent has a skeleton to fill
    template = {
        "splices": [
            {
                "index": s["index"],
                "output_time_s": s["output_time_s"],
                "verdicts": [
                    {
                        "offset_s": f["offset_s"],
                        "path": f["path"],
                        **{c: None for c in CRITERIA},
                        "notes": "",
                    }
                    for f in s["frames"]
                ],
            }
            for s in manifest_splices
        ]
    }
    (proj_dir / "_visual_audit_verdicts.template.json").write_text(json.dumps(template, indent=2))

    print()
    print(f"# PREP COMPLETE")
    print(f"  manifest:           {manifest_path}")
    print(f"  verdicts template:  {proj_dir / '_visual_audit_verdicts.template.json'}")
    print(f"  expected verdicts:  {proj_dir / '_visual_audit_verdicts.json'}  (agent writes this)")
    print()
    print("Next step: agent reads each frame, judges against catalog, writes")
    print(f"_visual_audit_verdicts.json, then runs `verify`.")
    return 0

def cmd_verify(mp4_path: str, edl_path: str) -> int:
    mp4 = Path(mp4_path)
    edl_p = Path(edl_path)
    if not mp4.exists(): print(f"FILE NOT FOUND: {mp4}", file=sys.stderr); return 1
    if not edl_p.exists(): print(f"EDL NOT FOUND: {edl_p}", file=sys.stderr); return 1
    proj_dir = mp4.parent
    manifest_path = proj_dir / "_visual_audit_manifest.json"
    verdicts_path = proj_dir / "_visual_audit_verdicts.json"

    if not manifest_path.exists():
        print(f"FAIL: no manifest at {manifest_path}. Run `prep` first.", file=sys.stderr)
        return 1
    if not verdicts_path.exists():
        print(f"FAIL: no verdicts at {verdicts_path}. Agent must write this before verify.", file=sys.stderr)
        return 1

    manifest = json.loads(manifest_path.read_text())
    verdicts = json.loads(verdicts_path.read_text())

    print(f"# Phase 5 Visual Audit (Rules N/O) — VERIFY step: {mp4.name}")
    print()

    m_splices = manifest.get("splices", [])
    v_splices = {s["index"]: s for s in verdicts.get("splices", [])}

    if not m_splices:
        print("  (no splices in manifest — single-range EDL)")
        print("# VERDICT: PASS — no splices")
        return 0

    issues = 0
    for m_s in m_splices:
        idx = m_s["index"]
        t = m_s["output_time_s"]
        print(f"## Splice {idx} at output time {t:.3f}s")

        v_s = v_splices.get(idx)
        if not v_s:
            print(f"  <<<FAIL>>> no verdicts entry for splice {idx}")
            issues += 1
            print()
            continue

        # Index verdicts by offset
        v_by_off = {v["offset_s"]: v for v in v_s.get("verdicts", [])}

        # Confirm every manifest frame has a verdict and that the path matches
        missing = []
        for f in m_s["frames"]:
            v = v_by_off.get(f["offset_s"])
            if not v:
                missing.append(f["offset_s"])
                continue
            if v.get("path") != f["path"]:
                print(f"  <<<FAIL>>> verdict path mismatch at offset {f['offset_s']:+.2f}")
                print(f"      manifest: {f['path']}")
                print(f"      verdicts: {v.get('path')}")
                issues += 1
            # Confirm all criteria are present and boolean
            for c in CRITERIA:
                if c not in v or not isinstance(v[c], bool):
                    print(f"  <<<FAIL>>> verdict at offset {f['offset_s']:+.2f} missing or non-boolean criterion '{c}'")
                    issues += 1
        if missing:
            print(f"  <<<FAIL>>> missing verdicts at offsets {missing}")
            issues += 1
            print()
            continue

        # Per-frame PASS computation
        def passes(v):
            return all(v.get(c) is True for c in CRITERIA)
        def failed_criteria(v):
            return [c for c in CRITERIA if not v.get(c)]

        v_pre = v_by_off.get(-0.05, {})
        v_early = v_by_off.get(0.05, {})
        v_late = v_by_off.get(0.20, {})

        early_pass = passes(v_early)
        late_pass = passes(v_late)
        pre_pass = passes(v_pre)

        for off in FRAME_OFFSETS_S:
            v = v_by_off.get(off, {})
            tag = "PASS" if passes(v) else f"FAIL:{','.join(failed_criteria(v))}"
            print(f"  t{off:+.2f}s — {tag}  notes: {v.get('notes','')}")

        # Rule O persistent/transient
        if not early_pass and not late_pass:
            persistent = set(failed_criteria(v_early)) & set(failed_criteria(v_late))
            if persistent:
                print(f"  <<<PERSISTENT FAIL>>> defects persist at +0.20s: {sorted(persistent)}")
                issues += 1
            else:
                print(f"  (failures at +0.05 and +0.20 differ — TRANSIENT, accepted per Rule O.1)")
        elif not early_pass and late_pass:
            print(f"  (TRANSIENT — defect at +0.05 cleared by +0.20, accepted per Rule O.1)")
        elif early_pass and not late_pass:
            # +0.05 was clean — the splice is invisible. Anything happening at +0.20
            # is in-take content (a natural mid-speech blink, gesture, head turn, etc.)
            # and is NOT a splice artifact. Rule N concerns residue at the splice itself
            # (+0.05), not natural speaker behavior 200ms later. Treat as informational.
            print(f"  (note: +0.20 frame has {failed_criteria(v_late)} but +0.05 was clean — in-take natural behavior, NOT splice residue)")

        if not pre_pass:
            print(f"  (note: -0.05s frame had {failed_criteria(v_pre)} — pre-splice, informational)")
        print()

    print(f"# VERDICT: {'PASS — no persistent visual defects at any splice' if issues == 0 else f'FAIL — {issues} issue(s)'}")
    return 1 if issues > 0 else 0

def main():
    if len(sys.argv) < 4 or sys.argv[1] not in ("prep", "verify"):
        print("Usage:", file=sys.stderr)
        print("  python phase5_visual_audit.py prep   <slug.cleaned.mp4> <slug.edl.json>", file=sys.stderr)
        print("  python phase5_visual_audit.py verify <slug.cleaned.mp4> <slug.edl.json>", file=sys.stderr)
        sys.exit(1)
    if sys.argv[1] == "prep":
        sys.exit(cmd_prep(sys.argv[2], sys.argv[3]))
    else:
        sys.exit(cmd_verify(sys.argv[2], sys.argv[3]))

if __name__ == "__main__":
    main()
