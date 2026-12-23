"""dub.py — Persian dubbing for a short video.

Pipeline (each step skippable so re-runs are cheap):

  extract audio -> transcribe (ffmpeg whisper) -> translate -> TTS (Piper) ->
  fit each line into its original window -> optional background music -> mux

  python dub.py input/source.mp4 \
      --model models/ggml-small.bin \
      --voice models/fa_IR-amir-medium.onnx \
      --api-key-file .secrets/deepseek.key \
      --out output/source-fa.mp4

Translation sources, in priority order:
  1. --translation work/translation.json  (you or the assistant wrote it)
  2. --api-key-file / DEEPSEEK_API_KEY    (automatic, needs network)
  3. otherwise the run stops after transcription and tells you to fill the file

What it produces:
  work/original.wav          mono 16 kHz working copy
  work/transcript.json       [{start,end,text}] in the source language
  work/translation.json      [{start,end,source,target}] — editable by hand
  work/tts/<index>.wav       one narration file per line
  output/<name>-fa.mp4       final video, original bed music kept at reduced level
  docs/dub-report.json       per-line fit report (flagged lines need a human)
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (  # noqa: E402
    FFMPEG,
    default_font,
    duration_seconds,
    ffmpeg,
    fmt_time,
    link_or_copy as _link,
    load_json,
    parse_time,
    probe,
    run,
    save_json,
)
from subs import build_ass  # noqa: E402
from tts import synth as tts_synth  # noqa: E402

MAX_STRETCH = 1.35  # beyond this a line is flagged instead of being squashed


# ---------------------------------------------------------------------------
# 1. audio
# ---------------------------------------------------------------------------
def extract_audio(source: Path, out: Path) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    if not out.exists():
        ffmpeg("-i", str(source), "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(out))
    return out


# ---------------------------------------------------------------------------
# 2. transcription (ffmpeg whisper filter)
# ---------------------------------------------------------------------------
def transcribe(audio: Path, model: Path, lang: str) -> list[dict]:
    from transcribe import parse_srt  # local sibling module

    if not model.is_file():
        raise SystemExit(f"missing whisper model: {model}\nRun scripts/setup.ps1 first.")
    # Plain project scratch dir, not %TEMP% and not TemporaryDirectory(): the latter
    # ACL-locks the folder to the creating user, so a restricted-token ffmpeg cannot
    # write into it and fails with a bare "Permission denied".
    td = audio.parent / ".tmp"
    shutil.rmtree(td, ignore_errors=True)
    td.mkdir(parents=True, exist_ok=True)
    srt = td / "out.srt"
    wav = td / "in16k.wav"
    # -i accepts an absolute path fine; only FILTER values are colon-sensitive.
    run([FFMPEG, "-hide_banner", "-nostdin", "-loglevel", "error", "-y",
         "-i", str(audio), "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(wav)])
    # Run from the scratch dir with bare file names: a Windows absolute path contains a
    # colon, and ffmpeg's filter parser would read it as an option separator.
    model_in_scratch = td / model.name
    _link(model, model_in_scratch)
    run(
        [FFMPEG, "-hide_banner", "-nostdin", "-loglevel", "error", "-y",
         "-i", wav.name,
         "-af", f"whisper=model={model_in_scratch.name}:destination={srt.name}"
                f":language={lang}:format=srt",
         "-f", "null", "-"],
        cwd=td,
    )
    raw = srt.read_text(encoding="utf-8", errors="replace")
    shutil.rmtree(td, ignore_errors=True)
    segments = [{"start": c["start"], "end": c["end"], "text": c["text"]} for c in parse_srt(raw)]
    if not segments:
        raise SystemExit("transcription returned no segments (wrong model or silent audio?)")
    return segments


# ---------------------------------------------------------------------------
# 3. translation
# ---------------------------------------------------------------------------
def translate_simple(segments: list[dict], *, api_key: str, model: str, target: str, batch: int = 20) -> list[dict]:
    """DeepSeek chat API, batched. Returns [{'start','end','source','target'}]."""
    url = "https://api.deepseek.com/chat/completions"
    out: list[dict] = []
    for i in range(0, len(segments), batch):
        chunk = segments[i : i + batch]
        numbered = "\n".join(f"{j + 1}. {s['text']}" for j, s in enumerate(chunk))
        prompt = (
            f"Translate these spoken lines into {target}. Keep the meaning, tone and "
            "spoken rhythm; keep it short enough to be said in about the same time. "
            "Return ONLY a JSON array of strings, one translation per line, same order, "
            "no explanation.\n\n" + numbered
        )
        body = json.dumps(
            {
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.2,
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=body,
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
        )
        with urllib.request.urlopen(req, timeout=120) as resp:  # noqa: S310
            payload = json.loads(resp.read().decode("utf-8"))
        text = payload["choices"][0]["message"]["content"].strip()
        if text.startswith("```"):
            text = text.split("```")[1]
            if text.startswith("json"):
                text = text[4:]
        lines = json.loads(text)
        if len(lines) != len(chunk):
            raise SystemExit(
                f"translation returned {len(lines)} lines for {len(chunk)} inputs — "
                "re-run, or write work/translation.json by hand"
            )
        for seg, tr in zip(chunk, lines):
            out.append(
                {"start": seq_start(seg), "end": seq_end(seg), "source": seg["text"], "target": str(tr).strip()}
            )
    return out


def seq_start(seg: dict) -> float:
    return float(seg["start"])


def seq_end(seg: dict) -> float:
    return float(seg["end"])


# ---------------------------------------------------------------------------
# 4. TTS — backends live in tts.py; this wrapper keeps the old call shape
# ---------------------------------------------------------------------------
def synth_piper(text: str, voice_model: Path, out_wav: Path, *, speed: float = 1.0, **_ignored) -> Path:
    return tts_synth(text, out_wav, engine="piper", voice_model=Path(voice_model), speed=speed)


# ---------------------------------------------------------------------------
# 5. fit one line into its window and build the track
# ---------------------------------------------------------------------------
def fit_line(wav: Path, target: float, speed_hint: float = 1.0) -> tuple[Path, float, str]:
    """Return (path, applied_tempo, note). tempo>1 speeds up, <1 slows down."""
    dur = duration_seconds(wav)
    if dur <= 0.05:
        return wav, 1.0, "empty"
    tempo = dur / target if target > 0 else 1.0
    note = ""
    if tempo <= 1.0:
        # The line is SHORTER than its window: never slow it down to fill the gap.
        # Downward time-stretch is exactly what makes a dub sound drunk. Keep the voice
        # untouched and let the silence before the next line do the work.
        if tempo < 0.55:
            note = "much shorter than the window — fine, or add a pause"
        return wav, 1.0, note
    if tempo > MAX_STRETCH:
        tempo = MAX_STRETCH
        note = "too long after stretch — shorten the translation"
    if abs(tempo - 1.0) < 0.02:
        return wav, 1.0, note
    out = wav.with_name(wav.stem + "_fit.wav")
    ffmpeg("-i", str(wav), "-filter:a", f"atempo={tempo:.3f}", str(out))
    return out, tempo, note


def build_track(
    lines: list[dict],
    tts_dir: Path,
    out_wav: Path,
    total: float,
    *,
    voice_opts: dict,
    speech_tempo: float = 1.0,
) -> list[dict]:
    """Synthesise each line, fit it into its original window, place it in time.

    voice_opts is forwarded to tts.synth (engine, voice_model, voice, speed, ...).

    Two-stage fitting keeps the voice natural:
      1. ask the voice itself for the right speaking rate (voice_opts['speed'])
      2. only then stretch the result with atempo — and the default tempo is 1.0,
         so a line is left alone unless the caller asks for compression.
    """
    report: list[dict] = []
    chunks: list[tuple[float, Path]] = []
    for i, line in enumerate(lines):
        text = (line.get("target") or "").strip()
        if not text:
            report.append({"index": i, "start": line["start"], "skipped": "empty target"})
            continue
        raw = tts_dir / f"{i:03d}.wav"
        tts_synth(text, raw, **voice_opts)
        window = max(float(line["end"]) - float(line["start"]), 0.25)
        fitted, tempo, note = fit_line(raw, window * speech_tempo)
        chunks.append((float(line["start"]), fitted))
        report.append(
            {
                "index": i,
                "start": round(float(line["start"]), 3),
                "window": round(window, 2),
                "audio": round(duration_seconds(fitted), 2),
                "tempo": round(tempo, 3),
                "note": note,
            }
        )

    # Mix each chunk into a silent 16 kHz track with adelay (40 ms fades avoid clicks).
    sample_rate = 24000  # match the voices: 16 kHz was throwing away the top octave
    total_ms = int(max(total, max((s + 1 for s, _ in chunks), default=0)) * 1000) + 800
    args: list[str] = ["-f", "lavfi", "-i", f"anullsrc=r={sample_rate}:cl=mono:d={total_ms / 1000:.3f}"]
    filt = []
    for idx, (start, wav) in enumerate(chunks, 1):
        args += ["-i", str(wav)]
        filt.append(f"[{idx}:a]aresample={sample_rate},adelay={int(start * 1000)}|{int(start * 1000)}[d{idx}]")
    mix_inputs = "".join(f"[d{idx}]" for idx in range(1, len(chunks) + 1))
    filt.append(f"[0:a]{mix_inputs}amix=inputs={len(chunks) + 1}:duration=longest:normalize=0[out]")
    ffmpeg(*args, "-filter_complex", ";".join(filt), "-map", "[out]", "-c:a", "pcm_s16le", str(out_wav))
    return report


# ---------------------------------------------------------------------------
# 6. subtitles + mux
# ---------------------------------------------------------------------------
def render_subtitles(
    out_ass: Path,
    *,
    lines: list[dict] | None = None,
    transcript: list[dict] | None = None,
    style: str = "pill",
    font_size: int = 76,
    margin_v: int = 420,
    project_root: Path | None = None,
) -> Path | None:
    """Write the styled ASS file. Prefers the dub script (so captions match what
    is actually said); falls back to the source-language transcript."""
    segments: list[dict] = []
    for line in lines or []:
        target = (line.get("target") or "").strip()
        if target:
            segments.append({"start": float(line["start"]), "end": float(line["end"]), "text": target})
    if not segments:
        segments = transcript or []
    if not segments:
        return None
    font = default_font(project_root)
    font_name = "Vazirmatn" if font and "vazir" in font.name.lower() else (font.stem if font else "Arial")
    build_ass(segments, out_ass, style=style, font_name=font_name, font_size=font_size, margin_v=margin_v)
    return out_ass


def mux(
    source: Path,
    narration: Path,
    out: Path,
    *,
    bed_db: float,
    keep_original: bool,
    subs_ass: Path | None = None,
    fonts_dir: Path | None = None,
    crf: int = 19,
) -> None:
    has_audio = any(s.get("codec_type") == "audio" for s in probe(source).get("streams", []))
    out.parent.mkdir(parents=True, exist_ok=True)

    # Burn subtitles only when we must re-encode; otherwise copy the video stream.
    if subs_ass and subs_ass.is_file():
        vf = f"ass='{subs_ass.name}'" + (f":fontsdir='{fonts_dir.name}'" if fonts_dir else "")
        video_args = ["-vf", vf, "-c:v", "libx264", "-preset", "medium", "-crf", str(crf),
                      "-pix_fmt", "yuv420p", "-movflags", "+faststart"]
        cwd = subs_ass.parent
    else:
        video_args = ["-c:v", "copy", "-movflags", "+faststart"]
        cwd = None

    if has_audio and keep_original:
        # original bed under the narration (music/SFX stay, original voice ducked hard)
        ffmpeg(
            "-i", str(source), "-i", str(narration),
            "-filter_complex",
            f"[0:a]volume={bed_db}dB[bed];[1:a]volume=1.0[nar];"
            f"[bed][nar]amix=inputs=2:duration=longest:dropout_transition=0:normalize=0,"
            # keep the mix below full scale: amix with normalize=0 can sum past 0 dBFS
            # and clip, which is audible as crackle on a phone speaker
            f"loudnorm=I=-16:TP=-1.5:LRA=11[aout]",
            "-map", "0:v", "-map", "[aout]",
            *video_args,
            "-c:a", "aac", "-b:a", "128k", "-ar", "24000", "-shortest", str(out),
            cwd=cwd,
        )
    else:
        ffmpeg(
            "-i", str(source), "-i", str(narration),
            "-map", "0:v", "-map", "1:a",
            *video_args,
            "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
            "-c:a", "aac", "-b:a", "128k", "-ar", "24000", "-shortest", str(out),
            cwd=cwd,
        )


# ---------------------------------------------------------------------------
def main() -> int:
    ap = argparse.ArgumentParser(
        description="Dub a short video into Persian, with natural voice and styled captions."
    )
    ap.add_argument("source")
    ap.add_argument("--model", default="models/ggml-small.bin", help="whisper ggml model")
    ap.add_argument("--engine", default="piper", choices=["piper", "edge", "xtts"],
                    help="piper = local ONNX voice; edge = Microsoft neural voice (most natural, needs internet)")
    ap.add_argument("--voice", default="amir",
                    help="piper: amir|ganji|gyro|reza_ibrahim|magnoliasis|ganji_adabi or a path to .onnx; "
                         "edge: farid|dilara or a full Microsoft voice name")
    ap.add_argument("--voice-model", default=None, help="explicit path to a Piper .onnx (overrides --voice)")
    ap.add_argument("--reference", default=None,
                    help="xtts only: clean 6-15 s Persian clip whose voice/rhythm is cloned")
    ap.add_argument("--lang", default="auto", help="source language for transcription")
    ap.add_argument("--target", default="Persian", help="target language name for translation")
    ap.add_argument("--translation", default=None, help="pre-made translation JSON")
    ap.add_argument("--api-key-file", default=None)
    ap.add_argument("--api-model", default="deepseek-chat")
    ap.add_argument("--speed", type=float, default=1.0, help="speaking-rate multiplier (1.05-1.15 often sounds livelier)")
    ap.add_argument("--pitch", type=int, default=0, help="edge only: pitch shift in Hz, e.g. -20")
    ap.add_argument("--sentence-pause", type=float, default=0.25, help="piper only: pause between sentences (s)")
    ap.add_argument("--expressiveness", type=float, default=0.3,
                    help="piper only: 0 = flat/safe, 1 = livelier with a little instability")
    ap.add_argument("--speech-tempo", type=float, default=1.0,
                    help="how much extra room to allow before compressing a line (1.0 = never compress)")
    ap.add_argument("--bed-db", type=float, default=-18.0, help="original audio level under the dub")
    ap.add_argument("--no-original-audio", action="store_true", help="drop the original audio entirely")
    ap.add_argument("--sub-style", default="pill", choices=["pill", "karaoke", "neon", "clean"],
                    help="caption look (see docs/subtitle-styles.md)")
    ap.add_argument("--sub-size", type=int, default=76, help="caption font size at 1080x1920")
    ap.add_argument("--sub-margin", type=int, default=420, help="caption distance from the bottom, px")
    ap.add_argument("--no-subs", action="store_true", help="do not burn captions")
    ap.add_argument("--crf", type=int, default=19, help="x264 quality when captions are burned in")
    ap.add_argument("--out", default=None)
    ap.add_argument("--work", default="work")
    args = ap.parse_args()

    source = Path(args.source).resolve()
    if not source.is_file():
        sys.exit(f"missing source: {source}")
    work = Path(args.work).resolve()
    work.mkdir(parents=True, exist_ok=True)
    model = Path(args.model).resolve()
    out = Path(args.out).resolve() if args.out else (Path("output") / f"{source.stem}-fa.mp4").resolve()

    # resolve the voice for the chosen engine
    voice_opts: dict = {
        "engine": args.engine,
        "speed": args.speed,
        "pitch": args.pitch,
        "sentence_pause": args.sentence_pause,
        "expressiveness": args.expressiveness,
    }
    if args.engine == "xtts":
        ref = Path(args.reference).resolve() if args.reference else (work / "reference-voice" / "reference.wav")
        if not ref.is_file():
            sys.exit(
                f"engine xtts needs a reference clip; not found: {ref}\n"
                "  1. python scripts\\xtts_setup.py\n"
                "  2. python scripts\\xtts_setup.py --reference <your-clip.wav>"
            )
        voice_opts["reference"] = ref
    elif args.engine == "piper":
        from tts import PERSIAN_PIPER_VOICES

        if args.voice_model:
            voice_path = Path(args.voice_model).resolve()
        elif args.voice.lower() in PERSIAN_PIPER_VOICES:
            voice_path = (Path("models") / f"fa_IR-{args.voice.lower()}-medium.onnx").resolve()
        else:
            voice_path = Path(args.voice).resolve()
        voice_opts["voice_model"] = voice_path
    else:
        voice_opts["voice"] = args.voice

    audio = extract_audio(source, work / "original.wav")
    total = duration_seconds(source)

    transcript_path = work / "transcript.json"
    if transcript_path.is_file():
        segments = load_json(transcript_path).get("segments", [])
        print(f"transcript: reusing {transcript_path} ({len(segments)} segments)")
    else:
        print("transcribing…")
        segments = transcribe(audio, model, args.lang)
        save_json(transcript_path, {"source": str(source), "language": args.lang, "segments": segments})
        print(f"transcript: {len(segments)} segments -> {transcript_path}")

    lines_path = work / "translation.json"
    if args.translation:
        lines = load_json(Path(args.translation).resolve()).get("segments", [])
    elif lines_path.is_file():
        lines = load_json(lines_path).get("segments", [])
    else:
        api_key = os.environ.get("DEEPSEEK_API_KEY", "")
        if args.api_key_file:
            api_key = Path(args.api_key_file).read_text(encoding="utf-8-sig").strip()
        if not api_key:
            save_json(
                lines_path,
                {
                    "segments": [
                        {"start": s["start"], "end": s["end"], "source": s["text"], "target": ""}
                        for s in segments
                    ]
                },
            )
            print(f"\nno API key: filled {lines_path} with the source lines.")
            print("Edit the 'target' fields (or let the assistant translate them), then re-run.")
            return 2
        print("translating…")
        lines = translate_simple(segments, api_key=api_key, model=args.api_model, target=args.target)
        save_json(lines_path, {"segments": lines})

    filled = [l for l in lines if (l.get("target") or "").strip()]
    if not filled:
        print(f"nothing to say: every 'target' in {lines_path} is empty.")
        return 2
    print(f"translations: {len(filled)}/{len(lines)} lines filled")

    tts_dir = work / "tts"
    tts_dir.mkdir(parents=True, exist_ok=True)
    narration = work / "narration.wav"
    if args.engine == "piper":
        engine_label = f"piper:{Path(str(voice_opts['voice_model'])).stem}"
    elif args.engine == "xtts":
        engine_label = f"xtts:{Path(str(voice_opts['reference'])).name}"
    else:
        engine_label = "edge"
    print(f"synthesising and fitting ({engine_label}, speed {args.speed})…")
    report = build_track(
        lines, tts_dir, narration, total, voice_opts=voice_opts, speech_tempo=args.speech_tempo
    )

    subs_ass = None
    subs_dir = None
    if not args.no_subs:
        subs_dir = work / "subs"
        subs_dir.mkdir(parents=True, exist_ok=True)
        ass = render_subtitles(
            subs_dir / "captions.ass",
            lines=lines,
            transcript=segments,
            style=args.sub_style,
            font_size=args.sub_size,
            margin_v=args.sub_margin,
            project_root=Path(__file__).resolve().parents[1],
        )
        if ass:
            # copy the font next to the ass: libass resolves fontsdir relative to cwd
            font = default_font(Path(__file__).resolve().parents[1])
            if font and font.is_file():
                shutil.copyfile(font, subs_dir / font.name)
            subs_ass, subs_dir = ass, subs_dir
            print(f"captions: {ass.name} ({args.sub_style}, {args.sub_size}px)")

    mux(
        source, narration, out,
        bed_db=args.bed_db, keep_original=not args.no_original_audio,
        subs_ass=subs_ass, fonts_dir=subs_dir, crf=args.crf,
    )
    save_json(Path("docs") / "dub-report.json", {"source": str(source), "output": str(out), "lines": report})

    flagged = [r for r in report if r.get("note")]
    print(f"\nwrote {out}")
    print(f"  lines: {len(report)}  flagged: {len(flagged)}")
    for r in flagged:
        print(f"  ! line {r['index']} at {fmt_time(r.get('start', 0))}: {r['note']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
