"""speed_samples.py — render the same sentence at several speeds, one file per speed.

Slow, clear narration can still be the right voice: Piper's --length_scale is a pure
tempo control, so the same speaker at 1.15-1.35x often becomes the best compromise
between "understands every word" and "does not drag".

  python scripts/speed_samples.py --voice ganji_adabi --speeds 1.0,1.15,1.3,1.45
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
except Exception:  # noqa: BLE001
    pass

from common import ffmpeg  # noqa: E402
from tts import PERSIAN_PIPER_VOICES, synth  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "work" / "speed-samples"
TEXT = "سلام دوستان. امروز میخواهیم یک موضوع ساده ولی مهم را با هم بررسی کنیم. تا آخر همراه باشید."


def main() -> int:
    ap = argparse.ArgumentParser(description="Compare a voice at several speaking speeds.")
    ap.add_argument("--voice", default="ganji_adabi")
    ap.add_argument("--speeds", default="1.0,1.15,1.3,1.45")
    ap.add_argument("--text", default=TEXT)
    args = ap.parse_args()

    if args.voice not in PERSIAN_PIPER_VOICES:
        print(f"unknown piper voice {args.voice}. Known: {', '.join(PERSIAN_PIPER_VOICES)}")
        return 1
    model = ROOT / "models" / f"fa_IR-{args.voice}-medium.onnx"
    if not model.is_file():
        print(f"missing voice model: {model}")
        print("  python scripts\\setup.ps1 -AllVoices")
        return 1

    OUT.mkdir(parents=True, exist_ok=True)
    speeds = [s.strip() for s in args.speeds.split(",") if s.strip()]
    print(f"voice: {args.voice}")
    print(f"text : {args.text}\n")
    for s in speeds:
        speed = float(s)
        wav = OUT / f"{args.voice}-speed-{speed:.2f}.wav"
        try:
            synth(args.text, wav, engine="piper", voice_model=model, speed=speed,
                  sentence_pause=0.2, expressiveness=0.35)
            mp3 = wav.with_suffix(".mp3")
            ffmpeg("-i", str(wav), "-c:a", "libmp3lame", "-q:a", "4", str(mp3))
            from common import duration_seconds

            print(f"  ok   speed {speed:.2f}  ->  {duration_seconds(wav):.1f}s  ({mp3.name})")
        except SystemExit as exc:
            print(f"  FAIL speed {speed:.2f}: {exc}")
    print(f"\nlisten in: {OUT}")
    print("pick the speed, then pass it as --speed with the same value")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())