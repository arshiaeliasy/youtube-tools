"""clips.py — render Shorts (9:16) from a long video, driven by clips.json.

  python clips.py clips.json --transcript work/transcript.json [--no-burn] [--dry-run]

Each clip in the manifest becomes output/<slug>/ with
  <slug>.mp4  1080x1920, H.264 + AAC, faststart
  <slug>.srt  word-level subtitles for that clip
  <slug>.json title/caption/hashtags + exact times (ready to upload)

Subtitle timing comes from the transcript JSON produced by transcribe.py. When a
clip has no words in the transcript the render still works; subtitles are skipped
with a warning instead of failing the whole batch.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (  # noqa: E402
    default_font,
    duration_seconds,
    fmt_time,
    load_json,
    parse_time,
    run,
    save_json,
    srt_from_segments,
)


# ---------------------------------------------------------------------------
# subtitle preparation
# ---------------------------------------------------------------------------
def words_for_range(segments: list[dict], start: float, end: float) -> list[dict]:
    """Take transcript segments overlapping [start,end], shift to clip time,
    and split each segment into words with proportional timing."""
    picked: list[dict] = []
    for seg in segments:
        s, e = float(seg["start"]), float(seg["end"])
        if e <= start or s >= end:
            continue
        words = (seg.get("text") or "").split()
        if not words:
            continue
        # clamp the segment to the clip window
        cs = max(s, start)
        ce = min(e, end)
        span = max(ce - cs, 0.01)
        weights = [max(len(w.strip(".,!?؟،:;»«()")), 1) for w in words]
        total_w = sum(weights)
        cursor = cs
        for w, weight in zip(words, weights):
            dur = span * weight / total_w
            picked.append(
                {
                    "start": round(cursor - start, 3),
                    "end": round(cursor + dur - start, 3),
                    "text": w,
                }
            )
            cursor += dur
    return picked


def style_string(opts: dict, font: Path | None) -> str:
    size = int(opts.get("font_size", 84))
    primary = opts.get("primary_color", "&H00FFFFFF")
    highlight = opts.get("highlight_color", "&H0000C8FF")
    pos = opts.get("position", "bottom")
    alignment = {"bottom": 2, "center": 5, "top": 8}.get(pos, 2)
    margin_v = int(opts.get("margin_v", 260))
    parts = [
        f"Alignment={alignment}",
        f"PrimaryColour={primary}",
        f"SecondaryColour={highlight}",
        f"OutlineColour=&H00000000",
        f"BackColour=&H64000000",
        "BorderStyle=1",
        "Outline=6",
        "Shadow=2",
        f"MarginV={margin_v}",
        "Bold=1",
    ]
    if font and font.is_file():
        parts.insert(0, f"FontName={font.name.split('.')[0]}")
    else:
        parts.insert(0, "FontName=Arial")
    return ",".join(parts)


def build_filter(
    *,
    mode: str,
    zoom: float,
    srt_name: str | None,
    style: str,
    font: Path | None,
) -> str:
    """9:16 1080x1920 pipeline, single ffmpeg filtergraph."""
    W, H = 1080, 1920
    bg = f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},boxblur=40:8[bg]"
    if mode == "crop":
        fg = (
            f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase,"
            f"crop={W}:{H}[fg]"
        )
    else:  # blur-fill: fit the whole frame, blurred bars behind
        fg = f"[0:v]scale={W}:-2[fg]"
    if zoom and abs(float(zoom) - 1.0) > 1e-6:
        fg = fg.replace("[fg]", f",scale=iw*{zoom}:-2,scale={W}:-2[fg]")
    chain = [bg, fg, "[bg][fg]overlay=(W-w)/2:(H-h)/2[v0]"]
    if srt_name:
        sub = f"[v0]subtitles=filename={srt_name}"
        if font and font.is_file():
            sub += f":fontsdir=."
        sub += f":force_style='{style.replace(chr(39), chr(92) + chr(39))}'[vout]"
        chain.append(sub)
    else:
        chain.append("[v0]null[vout]")
    return ";".join(chain)


# ---------------------------------------------------------------------------
def render_one(clip: dict, source: Path, transcript: list[dict], out_dir: Path, *, burn: bool) -> dict:
    slug = clip.get("slug") or "clip"
    start = parse_time(clip["start"])
    end = parse_time(clip["end"])
    if end <= start:
        raise ValueError(f"{slug}: end must be after start")
    target = out_dir / slug
    target.mkdir(parents=True, exist_ok=True)

    sub_opts = clip.get("subtitle") or {}
    visual = clip.get("visual") or {}
    font = default_font(target.parents[1])

    words = words_for_range(transcript, start, end) if transcript else []
    srt_path = target / f"{slug}.srt"
    use_subs = bool(burn and sub_opts.get("burn", True) and words)
    if use_subs:
        segments = [{"start": w["start"], "end": w["end"], "text": w["text"]} for w in words]
        mode = sub_opts.get("mode", "word")
        srt_path.write_text(srt_from_segments(segments, word_level=(mode == "word")), encoding="utf-8")
    elif srt_path.exists():
        srt_path.unlink()

    style = style_string(sub_opts, font)

    if use_subs:
        # libass resolves bare filename=/fontsdir= against the PROCESS cwd; run from
        # the clip folder so the srt and font are found by simple names.
        shutil.copyfile(srt_path, target / "subs.srt")
        if font and font.is_file():
            shutil.copyfile(font, target / font.name)
        filters = build_filter(
            mode=visual.get("mode", "blur-fill"),
            zoom=float(visual.get("zoom", 1.0)),
            srt_name="subs.srt",
            style=style,
            font=font,
        )
    else:
        filters = build_filter(
            mode=visual.get("mode", "blur-fill"),
            zoom=float(visual.get("zoom", 1.0)),
            srt_name=None,
            style=style,
            font=font,
        )

    mp4 = target / f"{slug}.mp4"
    bgm = Path(visual["bgm"]) if visual.get("bgm") else None
    cmd = [
        "ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "error", "-y",
        # -ss/-to BEFORE -i: input seek. After -i, libass gets no frame in the
        # window and silently renders nothing.
        "-ss", fmt_time(start), "-to", fmt_time(end), "-i", str(source),
    ]
    if bgm and bgm.is_file():
        cmd += ["-stream_loop", "-1", "-i", str(bgm)]
        filters += f";[1:a]volume={float(visual.get('bgm_db', -26))}dB[bgm]"
        amap = True
    else:
        amap = False

    cmd += [
        "-filter_complex", filters,
        "-map", "[vout]",
    ]
    cmd += ["-map", "[aout]"] if amap else ["-map", "0:a?"]
    cmd += [
        "-c:v", "libx264", "-preset", "medium", "-crf", "19",
        "-pix_fmt", "yuv420p", "-profile:v", "high", "-level", "4.2",
        "-r", "30",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
        "-movflags", "+faststart",
        str(mp4),
    ]
    # render with cwd = clip folder so subs.srt / font names resolve
    run(cmd, cwd=target)

    meta = {
        "slug": slug,
        "title": clip.get("title", ""),
        "caption": clip.get("caption", ""),
        "hashtags": clip.get("hashtags", []),
        "source": str(source),
        "source_start": fmt_time(start),
        "source_end": fmt_time(end),
        "duration": round(end - start, 2),
        "subtitle_cues": srt_path.read_text(encoding="utf-8").count("-->") if srt_path.exists() else 0,
        "file": mp4.name,
    }
    save_json(target / f"{slug}.json", meta)
    return meta


def main() -> int:
    ap = argparse.ArgumentParser(description="Render 9:16 Shorts from a long video.")
    ap.add_argument("manifest", nargs="?", default="clips.json")
    ap.add_argument("--transcript", default=None, help="transcript JSON from transcribe.py")
    ap.add_argument("--no-burn", action="store_true", help="write the SRT but do not burn subtitles in")
    ap.add_argument("--dry-run", action="store_true", help="validate the manifest only")
    ap.add_argument("--only", default=None, help="render a single slug")
    args = ap.parse_args()

    manifest_path = Path(args.manifest).resolve()
    data = load_json(manifest_path)
    base = manifest_path.parent
    source = (base / data["source"]).resolve() if not Path(data["source"]).is_absolute() else Path(data["source"])
    if not source.is_file():
        sys.exit(f"missing source video: {source}")
    total = duration_seconds(source)
    out_dir = (base / data.get("output_dir", "output")).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    transcript: list[dict] = []
    if args.transcript:
        # CLI paths follow normal shell rules (relative to cwd), unlike the manifest's
        # own fields which are relative to the manifest file.
        tp = Path(args.transcript).resolve()
        transcript = load_json(tp).get("segments", [])
        print(f"transcript: {len(transcript)} segments from {tp.name}")

    clips = data.get("shorts") or []
    if not clips:
        sys.exit("manifest has no 'shorts' entries")
    problems: list[str] = []
    for clip in clips:
        try:
            s, e = parse_time(clip["start"]), parse_time(clip["end"])
        except Exception as exc:  # noqa: BLE001
            problems.append(f"{clip.get('slug')}: {exc}")
            continue
        if s < 0 or e > total + 0.5:
            problems.append(f"{clip.get('slug')}: {fmt_time(s)}–{fmt_time(e)} is outside the {fmt_time(total)} video")
        if e - s < 5:
            problems.append(f"{clip.get('slug')}: only {e - s:.1f}s — too short for a Short")
        if s >= e:
            problems.append(f"{clip.get('slug')}: start is not before end")
    if problems:
        print("manifest problems:")
        for p in problems:
            print("  -", p)
        if args.dry_run or problems:
            return 1 if problems else 0
    print(f"source: {source.name} ({fmt_time(total)}), {len(clips)} clip(s)")
    if args.dry_run:
        print("dry run: ok")
        return 0

    rendered = []
    for i, clip in enumerate(clips, 1):
        if args.only and clip.get("slug") != args.only:
            continue
        print(f"[{i}/{len(clips)}] {clip.get('slug')} {clip['start']}→{clip['end']}…", flush=True)
        try:
            rendered.append(render_one(clip, source, transcript, out_dir, burn=not args.no_burn))
        except Exception as exc:  # noqa: BLE001
            print(f"  FAILED: {exc}")
    print(f"done: {len(rendered)} file(s) in {out_dir}")
    for m in rendered:
        print(f"  {m['file']}  {m['duration']}s  {m['subtitle_cues']} cues")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
