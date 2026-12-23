"""voice_sample.py — make one listenable sample per Persian voice.

Persian text does not survive being embedded in a PowerShell script on a machine
whose console codepage is not UTF-8 (it arrives as mojibake and edge-tts fails),
so every sample sentence lives here, in a UTF-8 Python file, instead.

  python scripts/voice_sample.py --engine edge
  python scripts/voice_sample.py --engine piper
  python scripts/voice_sample.py --engine edge --voice dilara --text "جمله دلخواه"
  python scripts/voice_sample.py --list
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ffmpeg, run  # noqa: E402
from tts import EDGE_VOICES, PERSIAN_PIPER_VOICES, synth, venv_python  # noqa: E402

DEFAULT_TEXT = "سلام. این یک نمونه از صدای دوبله است. اگر طبیعی به گوش می‌رسد، همین را انتخاب کن."

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "work" / "voice-samples"
MODELS = ROOT / "models"


def to_mp3(wav: Path) -> Path:
    mp3 = wav.with_suffix(".mp3")
    ffmpeg("-i", str(wav), "-c:a", "libmp3lame", "-q:a", "4", str(mp3))
    return mp3


def main() -> int:
    ap = argparse.ArgumentParser(description="Render one sample per Persian voice.")
    ap.add_argument("--engine", choices=["edge", "piper", "both"], default="both")
    ap.add_argument("--voice", default=None, help="only this voice")
    ap.add_argument("--text", default=DEFAULT_TEXT)
    ap.add_argument("--speed", type=float, default=1.0)
    ap.add_argument("--list", action="store_true", help="show the available voices and exit")
    args = ap.parse_args()

    if args.list:
        print("edge :", ", ".join(f"{k} ({v})" for k, v in EDGE_VOICES.items()))
        print("piper:", ", ".join(PERSIAN_PIPER_VOICES))
        return 0

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    print(f"interpreter: {venv_python()}")
    print(f"text       : {args.text}\n")

    made: list[Path] = []
    failures: list[str] = []

    if args.engine in ("edge", "both"):
        print("== edge (Microsoft neural) ==")
        for name in EDGE_VOICES:
            if args.voice and args.voice.lower() != name:
                continue
            dst = OUT_DIR / f"edge-{name}.wav"
            try:
                synth(args.text, dst, engine="edge", voice=name, speed=args.speed)
                made.append(to_mp3(dst))
                print(f"  ok   edge-{name}.mp3")
            except SystemExit as exc:
                failures.append(f"edge-{name}: {exc}")
                print(f"  skip edge-{name} — {exc}")

    if args.engine in ("piper", "both"):
        print("== piper (local ONNX) ==")
        available = sorted(MODELS.glob("fa_IR-*-medium.onnx"))
        if not available:
            print("  none downloaded yet — run scripts\\setup.ps1 -AllVoices")
        for model in available:
            name = model.stem.replace("fa_IR-", "").replace("-medium", "")
            if args.voice and args.voice.lower() != name:
                continue
            dst = OUT_DIR / f"piper-{name}.wav"
            try:
                synth(args.text, dst, engine="piper", voice_model=model, speed=args.speed)
                made.append(to_mp3(dst))
                print(f"  ok   piper-{name}.mp3")
            except SystemExit as exc:
                failures.append(f"piper-{name}: {exc}")
                print(f"  FAIL piper-{name} — {exc}")

    print(f"\n{len(made)} sample(s) in {OUT_DIR}")
    for f in made:
        print(f"  {f.name}")
    if failures:
        print(f"\n{len(failures)} voice(s) could not be rendered:")
        for f in failures:
            print(f"  - {f}")
    if not made:
        print("\nnothing was rendered. If edge failed, check the internet connection;")
        print("if piper failed, check that pip install finished (scripts\\setup.ps1).")
        return 1
    print("\nListen, then pick:  --engine edge --voice <name>   or   --engine piper --voice <name>")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())