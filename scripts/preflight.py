#!/usr/bin/env python3
"""Super Correction preflight — verifies the box is ready BEFORE any video runs.
Exit 0 = READY. Exit 1 = something missing (each line says exactly what to fix).
Run anytime:  python scripts/preflight.py
"""
from __future__ import annotations
import os, shutil, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Always run under the project venv so dep checks reflect what setup installed,
# even if the user invoked us with bare `python scripts/preflight.py`.
_VENV_PY = ROOT / ".venv" / "bin" / "python"
if _VENV_PY.exists() and Path(sys.executable).resolve() != _VENV_PY.resolve():
    os.execv(str(_VENV_PY), [str(_VENV_PY), __file__, *sys.argv[1:]])
OK, BAD = "\033[1;32mOK \033[0m", "\033[1;31mMISS\033[0m"
problems: list[str] = []

def check(label: str, ok: bool, fix: str = "") -> None:
    print(f"  [{OK if ok else BAD}] {label}")
    if not ok:
        problems.append(f"- {label}: {fix}")

# --- system ---
for tool in ("ffmpeg", "ffprobe", "git"):
    check(f"{tool} on PATH", shutil.which(tool) is not None,
          f"install {tool} (macOS: brew install ffmpeg / git)")
check("python >= 3.10", sys.version_info[:2] >= (3, 10),
      "use a newer Python interpreter")

# --- python deps ---
for mod in ("requests", "numpy", "librosa", "matplotlib", "PIL"):
    try:
        __import__(mod)
        check(f"python: {mod}", True)
    except Exception:
        check(f"python: {mod}", False, "run ./setup.sh (pip install -r requirements.txt)")

# --- vendored video-use (render + Scribe transcribe engine) ---
vu = ROOT / "vendor" / "video-use"
check("vendor/video-use cloned", (vu / "helpers" / "render.py").exists()
      and (vu / "helpers" / "transcribe.py").exists(),
      "run ./setup.sh (clones browser-use/video-use)")

# --- protocol skill + phase gate scripts ---
skill = ROOT / ".claude" / "skills" / "bad-take-edit-protocol"
need = ["SKILL.md", "phase1_source_audit.py", "phase2_tight_window.py",
        "phase4_edl_validator.py", "phase5_output_audit.py", "phase5_text_audit.py",
        "phase5_ffprobe_color.py", "phase5_rms_probe.py", "phase5_waveform_audit.py",
        "phase5_visual_audit.py", "phase5_independent_check.py"]
missing = [n for n in need if not (skill / n).exists()]
check(f"protocol skill + {len(need)} phase scripts", not missing,
      f"missing: {missing}")

# --- env / API key ---
env = ROOT / ".env"
key = ""
if env.exists():
    for line in env.read_text().splitlines():
        if line.strip().startswith("ELEVENLABS_API_KEY="):
            key = line.split("=", 1)[1].strip()
key = key or os.environ.get("ELEVENLABS_API_KEY", "")
check("ELEVENLABS_API_KEY set", bool(key),
      "add your key to .env (ELEVENLABS_API_KEY=...) — https://elevenlabs.io")

# --- io dirs ---
for d in ("input", "output", "work"):
    check(f"{d}/ exists", (ROOT / d).is_dir(), f"mkdir {d}")

raw = sorted(p for p in (ROOT / "input").glob("*")
             if p.suffix.lower() in {".mov", ".mp4", ".m4v"}) if (ROOT / "input").is_dir() else []
print(f"\n  input/ has {len(raw)} video(s): " +
      (", ".join(p.name for p in raw[:6]) + (" ..." if len(raw) > 6 else "") if raw
       else "(none yet — drop .MOV/.mp4 files in input/)"))

print()
KEY_ONLY = len(problems) == 1 and "ELEVENLABS_API_KEY" in problems[0]
if problems and not KEY_ONLY:
    print("\033[1;31mNOT READY:\033[0m")
    print("\n".join(problems))
    sys.exit(1)
if KEY_ONLY:
    # environment is fully built — only the user's own key is left to paste.
    print("\033[1;33mALMOST READY\033[0m — environment built. Last step:")
    print(problems[0])
    print("Then: open this folder in Claude Code and say: run super correction")
    sys.exit(2)
print("\033[1;32mREADY.\033[0m Open this folder in Claude Code and say: run super correction")
sys.exit(0)
