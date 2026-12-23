"""transcribe.py — speech-to-text for a long video using ffmpeg's built-in whisper.cpp.

This needs NO Python packages. It requires one ggml whisper model file
(models/ggml-small.bin — see docs/report.md and scripts/setup.ps1).

  python transcribe.py VIDEO [--model MODEL.bin] [--lang auto] [--translate] \
                            [--out work/transcript] [--words]

Writes, next to --out:
  <out>.srt         subtitle cues with timecodes
  <out>.json        {"segments":[{"start","end","text"}], "source", "model", ...}
  <out>.txt         plain transcript with [hh:mm:ss] markers (easy to scan)
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
import shutil as _shutil
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (  # noqa: E402
    FFMPEG,
    run,
    fmt_time,
    link_or_copy as _link,
    load_json,
    probe,
    save_json,
)


def parse_srt(text: str) -> list[dict]:
    """Parse ffmpeg's SRT output into [{start,end,text}] (seconds)."""
    cues: list[dict] = []
    blocks = re.split(r"\r?\n\s*\r?\n", text.strip())
    for block in blocks:
        lines = [ln for ln in block.splitlines() if ln.strip()]
        if len(lines) < 2:
            continue
        timing = None
        text_lines: list[str] = []
        for i, ln in enumerate(lines):
            if "-->" in ln:
                timing = ln
                text_lines = lines[i + 1 :]
                break
        if not timing:
            continue
        left, right = [p.strip() for p in timing.split("-->")]
        try:
            start = _srt_time(left)
            end = _srt_time(right)
        except ValueError:
            continue
        text = " ".join(t.strip() for t in text_lines).strip()
        if text:
            cues.append({"start": start, "end": end, "text": text})
    return cues


def _srt_time(value: str) -> float:
    value = value.split()[0].replace(",", ".")
    parts = value.split(":")
    if len(parts) != 3:
        raise ValueError(value)
    h, m, s = parts
    return int(h) * 3600 + int(m) * 60 + float(s)


def voices_hint() -> str:
    return ""


def main() -> int:
    ap = argparse.ArgumentParser(description="Transcribe audio/video with ffmpeg's whisper filter.")
    ap.add_argument("source", help="video or audio file")
    ap.add_argument("--model", required=True, help="ggml whisper model, e.g. models/ggml-small.bin")
    ap.add_argument("--lang", default="auto", help="ISO code (fa, en, ...) or 'auto'")
    ap.add_argument("--translate", action="store_true", help="translate to English during transcription")
    ap.add_argument("--out", default=None, help="output stem (default: work/<source-name>)")
    ap.add_argument("--max-len", type=int, default=0, help="max segment length in characters (0 = model default)")
    args = ap.parse_args()

    source = Path(args.source).resolve()
    model = Path(args.model).resolve()
    if not source.is_file():
        sys.exit(f"missing source: {source}")
    if not model.is_file():
        sys.exit(
            f"missing whisper model: {model}\n"
            "  Download it once with scripts/setup.ps1 (see docs/report.md)."
        )

    info = probe(source)
    has_audio = any(s.get("codec_type") == "audio" for s in info.get("streams", []))
    if not has_audio:
        sys.exit(f"no audio stream in {source}")

    out_stem = Path(args.out) if args.out else source.with_suffix("")
    out_stem.parent.mkdir(parents=True, exist_ok=True)

    # Scratch files go in a plain project subdirectory, never in %TEMP%.
    # tempfile.TemporaryDirectory() is the wrong tool on Windows: it locks the new
    # directory down to the creating user, so a sandboxed or restricted-token ffmpeg
    # gets "Permission denied" writing its own output. A normal directory has no such ACL.
    td = out_stem.parent / '.tmp'
    if td.exists():
        _shutil.rmtree(td, ignore_errors=True)
    td.mkdir(parents=True, exist_ok=True)
    wav = Path(td) / "audio.wav"
    # 16 kHz mono is what whisper.cpp wants; the filter handles any input.
    run([FFMPEG, "-hide_banner", "-nostdin", "-loglevel", "error", "-y", "-i", str(source),
         "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(wav)])

    # The whisper filter takes file paths as option values, and on Windows every
    # absolute path contains a colon ("C:/...") which ffmpeg's filter parser reads as
    # the next option separator. Quotes do NOT help. The robust fix is to run ffmpeg
    # with its working directory set to the scratch folder and pass bare file names,
    # so no filter value ever contains a colon.
    # A 465 MB model is not copied: a directory junction gives the scratch folder a
    # colon-free name for it without moving any bytes.
    model_in_scratch = td / model.name
    _link(model, model_in_scratch)
    filter_desc = (
        f"whisper=model={model_in_scratch.name}:destination=out.srt"
        f":language={args.lang}:format=srt:translate={'true' if args.translate else 'false'}"
        + (f":max_len={args.max_len}" if args.max_len else "")
    )
    run(
        [FFMPEG, "-hide_banner", "-nostdin", "-loglevel", "error", "-y",
         "-i", wav.name, "-af", filter_desc, "-f", "null", "-"],
        cwd=td,
    )
    raw = (Path(td) / "out.srt").read_text(encoding="utf-8", errors="replace")
    _shutil.rmtree(td, ignore_errors=True)  # keep the tree clean; content is in `raw`

    cues = parse_srt(raw)
    if not cues:
        sys.exit(
            "whisper produced no cues. Usually this means the model or audio is wrong; "
            "try a shorter clip, or pass --lang explicitly."
        )

    srt_path = out_stem.with_suffix(".srt")
    srt_path.write_text(raw, encoding="utf-8")

    segments = [{"start": c["start"], "end": c["end"], "text": c["text"]} for c in cues]
    payload = {
        "source": str(source),
        "model": str(model),
        "language": args.lang,
        "duration": max(c["end"] for c in cues),
        "segments": segments,
    }
    save_json(out_stem.with_suffix(".json"), payload)

    txt = [f"[{fmt_time(c['start'])[:8]}] {c['text']}" for c in cues]
    out_stem.with_suffix(".txt").write_text("\n".join(txt) + "\n", encoding="utf-8")

    print(f"transcribed {fmt_time(cues[-1]['end'])[:8]} of audio -> {len(cues)} cues")
    print(f"  srt : {srt_path}")
    print(f"  json: {out_stem.with_suffix('.json')}")
    print(f"  txt : {out_stem.with_suffix('.txt')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
