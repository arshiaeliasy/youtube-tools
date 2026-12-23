"""make_test_clip.py — build a synthetic long video so the pipeline can be smoked
without any download. Output: a 30 s 16:9 clip with a burned-in countdown and a
440 Hz tone, plus a whisper-ready 16 kHz mono WAV.

  python make_test_clip.py --out ../tests/media
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ffmpeg  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="tests/media")
    ap.add_argument("--seconds", type=int, default=30)
    args = ap.parse_args()

    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    mp4 = out / "test-long.mp4"
    wav = out / "test-long-16k.wav"

    if not mp4.exists():
        ffmpeg(
            "-f", "lavfi", "-i", f"testsrc=size=1280x720:rate=30:duration={args.seconds}",
            "-f", "lavfi", "-i", f"sine=frequency=440:duration={args.seconds}",
            # no drawtext here: this ffmpeg build has no usable fontconfig config on
            # Windows, and text rendering is not what this test is proving.
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "28", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "128k", "-shortest", str(mp4.as_posix()),
        )
        print(f"wrote {mp4}")
    else:
        print(f"exists {mp4}")

    if not wav.exists():
        ffmpeg("-i", str(mp4.as_posix()), "-vn", "-ac", "1", "-ar", "16000",
               "-c:a", "pcm_s16le", str(wav.as_posix()))
        print(f"wrote {wav}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())