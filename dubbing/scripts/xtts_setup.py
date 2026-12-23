"""xtts_setup.py — install the Persian voice-cloning engine (run once, needs internet).

Why this exists: Piper and edge-tts are intelligible but they are not *narrators*.
Neither imitates the rhythm and intonation a real Persian speaker uses. XTTS-v2 is a
voice-cloning model, and there is a Persian fine-tune trained on 2,200 hours of Persian
audiobook speech (ParsVoice, EMNLP 2026). Given 6-15 seconds of clean Persian audio it
speaks the new text in that speaker's voice and cadence.

  python scripts\\xtts_setup.py                    # install + download (~4-5 GB, once)
  python scripts\\xtts_setup.py --check            # report what is installed
  python scripts\\xtts_setup.py --reference clip.wav   # set the reference voice

LICENCE NOTE — read before using this for a monetised channel:
ParsVoice-XTTS is released under the Coqui Public Model License (CPML), inherited from
XTTS-v2. CPML *restricts commercial use*. Check https://coqui.ai/cpml before publishing
paid content. tiny-ava (see docs\\voice-options-fa.md) is CC BY 4.0 and allows commercial
use, but is a smaller model.
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import run  # noqa: E402
from tts import venv_python  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
MODEL_DIR = ROOT / "models" / "parsvoice-xtts"
REF_DIR = ROOT / "work" / "reference-voice"


def check() -> int:
    py = venv_python()
    print(f"interpreter: {py}")
    r = subprocess.run([py, "-c", "import TTS, torch; print(TTS.__version__, torch.__version__)"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode == 0:
        print(f"coqui-tts + torch: {r.stdout.strip()}")
    else:
        print("coqui-tts: NOT installed")
    clips = list(REF_DIR.glob("*.wav")) if REF_DIR.is_dir() else []
    print(f"reference clips: {[c.name for c in clips] or 'none — record 6-15 s of clean Persian speech'}")
    return 0


def install() -> int:
    py = venv_python()
    if py == sys.executable and "dsh-media" not in py:
        print("creating a dedicated venv is recommended; using the current interpreter instead")

    # torch first: the CPU wheel is small enough to be practical on this machine. The
    # GPU (GeForce 930MX, 2 GB) is too small for XTTS anyway, so CPU is the honest choice.
    steps = [
        ("torch (CPU build)", [py, "-m", "pip", "install", "--upgrade",
                               "torch", "torchaudio", "--index-url",
                               "https://download.pytorch.org/whl/cpu"]),
        ("coqui-tts", [py, "-m", "pip", "install", "coqui-tts"]),
    ]
    for label, cmd in steps:
        print(f"\n== {label} ==")
        print("  " + " ".join(cmd))
        proc = subprocess.run(cmd, text=True, encoding="utf-8", errors="replace")
        if proc.returncode != 0:
            print(f"\nFAILED: {label}. Fix the error above and re-run.")
            return proc.returncode

    print("\n== downloading the Persian model (~2 GB, first run only) ==")
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    script = (
        "from TTS.api import TTS\n"
        f"tts = TTS('MohammadJRanjbar/ParsVoice-XTTS', progress_bar=True)\n"
        "print('model ready')\n"
    )
    r = subprocess.run([py, "-c", script], cwd=str(MODEL_DIR), text=True,
                       encoding="utf-8", errors="replace")
    if r.returncode != 0:
        print("\nModel download failed.")
        print("This model is GATED on Hugging Face: open")
        print("  https://huggingface.co/MohammadJRanjbar/ParsVoice-XTTS")
        print("accept the conditions, then run:  huggingface-cli login")
        return r.returncode

    print("\nDone. Now record 6-15 seconds of clean Persian speech and run:")
    print(f"  python scripts\\xtts_setup.py --reference C:\\path\\to\\clip.wav")
    return 0


def set_reference(clip: Path) -> int:
    if not clip.is_file():
        print(f"no such file: {clip}")
        return 1
    REF_DIR.mkdir(parents=True, exist_ok=True)
    dst = REF_DIR / "reference.wav"
    # XTTS wants clean mono 24 kHz; trim silence so it does not clone the room tone
    run(["ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "error", "-y", "-i", str(clip),
         "-af", "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.05,"
                "areverse,silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.1,areverse",
         "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le", str(dst)])
    seconds = float(run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                         "-of", "csv=p=0", str(dst)]).stdout.strip() or 0)
    print(f"reference voice set: {dst}  ({seconds:.1f}s)")
    if seconds < 4:
        print("  warning: shorter than 4 s — cloning quality will suffer")
    if seconds > 20:
        print("  note: longer than 20 s — XTTS only uses a short window")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Install and configure the Persian XTTS voice engine.")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--reference", default=None, help="path to a clean 6-15 s Persian clip")
    args = ap.parse_args()
    if args.check:
        return check()
    if args.reference:
        return set_reference(Path(args.reference).resolve())
    return install()


if __name__ == "__main__":
    raise SystemExit(main())