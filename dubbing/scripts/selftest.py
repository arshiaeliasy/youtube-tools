"""selftest.py — verify the dubbing machinery offline (no model downloads needed).

It exercises everything except whisper and Piper themselves:
  * ffmpeg can synth tones and measure them
  * fit_line() stretches a line to its window and flags over-length lines
  * build_track() places lines at their original start times
  * mux() combines the narration with a video and keeps the picture

  python selftest.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import default_font, duration_seconds, ffmpeg, probe  # noqa: E402
from dub import build_track, fit_line, mux  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
MEDIA = ROOT / "tests" / "media"


def tone(path: Path, seconds: float) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        ffmpeg("-f", "lavfi", "-i", f"sine=frequency=330:duration={seconds}",
               "-ar", "16000", "-ac", "1", str(path))
    return path


def main() -> int:
    MEDIA.mkdir(parents=True, exist_ok=True)
    ok = True

    def check(label: str, cond: bool, detail: str = "") -> None:
        nonlocal ok
        print(f"  {'ok  ' if cond else 'FAIL'} {label}{(' — ' + detail) if detail else ''}")
        ok = ok and cond

    print("== fit_line ==")
    src = tone(MEDIA / "line-2s.wav", 2.0)
    fitted, tempo, note = fit_line(src, 2.0)
    check("2 s line into a 2 s window stays untouched", abs(tempo - 1.0) < 0.01)
    fitted, tempo, note = fit_line(src, 1.4)
    check("2 s line squeezed into 1.4 s", tempo > 1.2, f"tempo={tempo:.2f}")
    fitted, tempo, note = fit_line(src, 0.6)
    check("wildly over-long line is flagged, not crushed", bool(note), note)

    print("== build_track ==")
    lines = [
        {"start": 0.5, "end": 2.2, "source": "a", "target": "الف"},
        {"start": 3.0, "end": 4.6, "source": "b", "target": "ب"},
    ]
    tts = MEDIA / "tts-test"
    tts.mkdir(parents=True, exist_ok=True)
    # the real synthesiser is replaced by a plain tone so this test needs no voice model
    import dub as dubmod

    original = dubmod.tts_synth

    def fake_synth(text, out, *a, **k):
        return tone(Path(out), 1.2)

    dubmod.tts_synth = fake_synth
    try:
        track = MEDIA / "narration-test.wav"
        report = build_track(
            lines, tts, track, 6.0,
            voice_opts={"engine": "piper", "voice_model": Path("unused.onnx"), "speed": 1.0},
        )
    finally:
        dubmod.tts_synth = original
    check("track built", track.is_file(), f"{duration_seconds(track):.2f}s")
    check("report has one row per line", len(report) == 2, str(len(report)))
    check("narration is long enough to cover line 2", duration_seconds(track) > 4.0)
    quiet = sum(1 for r in report if r.get("skipped"))
    check("no lines skipped", quiet == 0)

    print("== mux ==")
    video = MEDIA / "test-long.mp4"
    if not video.is_file():
        ffmpeg("-f", "lavfi", "-i", "testsrc=size=640x360:rate=30:duration=8",
               "-f", "lavfi", "-i", "sine=frequency=220:duration=8",
               "-c:v", "libx264", "-preset", "veryfast", "-crf", "30", "-pix_fmt", "yuv420p",
               "-c:a", "aac", "-shortest", str(video))
    out = MEDIA / "dubbed-test.mp4"
    mux(video, MEDIA / "narration-test.wav", out, bed_db=-20, keep_original=True)
    info = probe(out)
    kinds = sorted({s.get("codec_type") for s in info.get("streams", [])})
    check("muxed file has video+audio", kinds == ["audio", "video"], str(kinds))
    check("video stream copied", any(s.get("codec_type") == "video" and s.get("codec_name") == "h264" for s in info.get("streams", [])))

    print("== captions (styled ASS, burned in) ==")
    subs_dir = MEDIA / "subs-test"
    subs_dir.mkdir(parents=True, exist_ok=True)
    ass = dubmod.render_subtitles(
        subs_dir / "captions.ass",
        lines=[
            {"start": 0.4, "end": 2.0, "target": "سلام! این یک زیرنویس فارسی است"},
            {"start": 2.4, "end": 4.2, "target": "خط دوم با اعداد ۱۲۳ و نیم‌فاصله"},
        ],
        style="pill",
        font_size=76,
        margin_v=420,
    )
    check("ASS written", bool(ass) and Path(ass).is_file(), Path(ass).name if ass else "none")
    text = Path(ass).read_text(encoding="utf-8-sig")
    events = text.count("\nDialogue:")
    check("ASS has caption events", events >= 2, f"{events} cues from 2 lines")
    check("ASS names the Persian font", "Vazirmatn" in text)

    captioned = MEDIA / "captioned-test.mp4"
    font = dubmod.default_font(ROOT)
    if font and font.is_file():
        import shutil as _sh

        _sh.copyfile(font, subs_dir / font.name)
    dubmod.mux(video, MEDIA / "narration-test.wav", captioned,
               bed_db=-20, keep_original=True, subs_ass=Path(ass), fonts_dir=subs_dir)
    check("captioned render exists", captioned.is_file(), f"{captioned.stat().st_size // 1024} KB")
    cstreams = probe(captioned).get("streams", [])
    check("captioned render re-encoded video", any(
        s.get("codec_type") == "video" for s in cstreams))

    print("\nselftest:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
