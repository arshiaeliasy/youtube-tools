"""common.py — shared helpers for the shorts + dubbing pipelines.

No third-party imports: this module must work with the DSH bundled Python
(which has numpy/pandas/Pillow but no ffmpeg bindings, no torch).
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

IS_WIN = os.name == "nt"
FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
FFPROBE = shutil.which("ffprobe") or "ffprobe"

# Windows consoles default to cp1252 in some shells; the pipeline prints Persian
# and arrows, so force UTF-8 with replacement instead of dying mid-render.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pass


# --------------------------------------------------------------------------
# process helpers
# --------------------------------------------------------------------------
def run(
    cmd: list[str],
    *,
    capture: bool = True,
    check: bool = True,
    cwd: str | Path | None = None,
) -> subprocess.CompletedProcess:
    """Run a command, stream nothing by default, raise with stderr on failure."""
    proc = subprocess.run(
        [str(c) for c in cmd],
        capture_output=capture,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=str(cwd) if cwd else None,
    )
    if check and proc.returncode != 0:
        tail = (proc.stderr or proc.stdout or "").strip().splitlines()[-25:]
        raise RuntimeError(
            f"command failed ({proc.returncode}): {' '.join(str(c) for c in cmd)}\n"
            + "\n".join(tail)
        )
    return proc


def ffmpeg(*args: str, check: bool = True, cwd: str | Path | None = None) -> str:
    return run(
        [FFMPEG, "-hide_banner", "-nostdin", "-loglevel", "error", "-y", *args], check=check, cwd=cwd
    ).stderr


def probe(path: Path) -> dict:
    """ffprobe -show_streams/-show_format as dict."""
    out = run(
        [FFPROBE, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)]
    ).stdout
    return json.loads(out)


def duration_seconds(path: Path) -> float:
    info = probe(path)
    for stream in info.get("streams", []):
        if stream.get("codec_type") == "video" and stream.get("duration"):
            return float(stream["duration"])
        if stream.get("codec_type") == "audio" and stream.get("duration"):
            return float(stream["duration"])
    return float(info.get("format", {}).get("duration", 0.0))


# --------------------------------------------------------------------------
# time helpers  (ffmpeg accepts HH:MM:SS.mmm; manifests also accept seconds or 12:34)
# --------------------------------------------------------------------------
_TIME_RE = re.compile(r"^(?:(\d+):)?(?:(\d{1,2}):)?(\d{1,2}(?:\.\d+)?)$")


def parse_time(value: str | int | float) -> float:
    """'95' | '95.5' | '1:35' | '00:01:35.500' -> seconds."""
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    if not text:
        raise ValueError("empty time value")
    m = _TIME_RE.match(text)
    if not m:
        raise ValueError(f"unrecognised time value: {value!r} (use 95, 1:35 or 00:01:35.5)")
    groups = m.groups()
    if groups[0] is not None:  # h:m:s
        h, mm, ss = int(groups[0]), int(groups[1] or 0), float(groups[2])
        return h * 3600 + mm * 60 + ss
    if groups[1] is not None:  # m:s
        return int(groups[1]) * 60 + float(groups[2])
    return float(groups[2])


def fmt_time(seconds: float, *, srt: bool = False) -> str:
    ms = int(round(float(seconds) * 1000))
    h, rem = divmod(ms, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1_000)
    sep = "," if srt else "."
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}"


def short_time(seconds: float) -> str:
    """Compact label like 01:35 (for reports)."""
    total = int(round(seconds))
    return f"{total // 60:02d}:{total % 60:02d}"


# --------------------------------------------------------------------------
# json / srt
# --------------------------------------------------------------------------
def load_json(path: Path) -> dict:
    # utf-8-sig: manifests written by PowerShell / Notepad often carry a BOM
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def save_json(path: Path, data) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def srt_from_segments(segments: list[dict], *, word_level: bool = False) -> str:
    """segments: [{'start': s, 'end': e, 'text': str, 'words': [{'start','end','text'}]}]

    word_level=True emits one cue per 1-3 words so short-form captions can follow
    the voice (the usual TikTok/Shorts look).
    """
    cues: list[tuple[float, float, str]] = []
    for seg in segments:
        words = seg.get("words") or []
        if word_level and words:
            chunk: list[dict] = []
            for w in words:
                chunk.append(w)
                text = " ".join(x["text"].strip() for x in chunk)
                if len(chunk) >= 3 or re.search(r"[.!?؟،]$", w["text"].strip()):
                    cues.append((chunk[0]["start"], chunk[-1]["end"], text))
                    chunk = []
            if chunk:
                cues.append((chunk[0]["start"], chunk[-1]["end"], " ".join(x["text"].strip() for x in chunk)))
        else:
            text = (seg.get("text") or "").strip()
            if text:
                cues.append((float(seg["start"]), float(seg["end"]), text))

    lines: list[str] = []
    for i, (start, end, text) in enumerate(cues, 1):
        if end <= start:
            end = start + 0.6
        lines += [str(i), f"{fmt_time(start, srt=True)} --> {fmt_time(end, srt=True)}", text, ""]
    return "\n".join(lines)


# --------------------------------------------------------------------------
# fonts (Persian rendering needs the font file, not a system font name)
# --------------------------------------------------------------------------
def find_font(candidates: list[Path]) -> Path | None:
    for c in candidates:
        if Path(c).is_file():
            return Path(c)
    return None


def default_font(project_root: Path | None = None) -> Path | None:
    """Vazirmatn shipped in assets/fonts of the project, else a Persian-capable
    system font. Tahoma is the Windows fallback because it covers Persian."""
    candidates: list[Path] = []
    if project_root:
        candidates.append(Path(project_root) / "assets" / "fonts" / "Vazirmatn-Variable.ttf")
    here = Path(__file__).resolve()
    for up in (here.parents[1], here.parents[2] if len(here.parents) > 2 else here.parent):
        candidates.append(Path(up) / "assets" / "fonts" / "Vazirmatn-Variable.ttf")
    if IS_WIN:
        win_fonts = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
        candidates += [
            win_fonts / "Vazirmatn-Variable.ttf",
            win_fonts / "tahoma.ttf",
            win_fonts / "arial.ttf",
        ]
    return find_font(candidates)


# --------------------------------------------------------------------------
# misc
# --------------------------------------------------------------------------
def human_mb(path_or_bytes) -> str:
    n = path_or_bytes if isinstance(path_or_bytes, (int, float)) else Path(path_or_bytes).stat().st_size
    return f"{n / 1_048_576:.1f} MB"


def require_file(path: Path, what: str) -> Path:
    p = Path(path)
    if not p.is_file():
        sys.exit(f"missing {what}: {p}")
    return p


def link_or_copy(src: Path, dst: Path) -> Path:
    """Make dst refer to src without copying bytes when the OS allows it.

    Used to give a big model file a colon-free name inside a scratch folder (see
    transcribe.py): creating a junction/hardlink under the workspace normally needs no
    elevation, and if the OS refuses we copy instead.
    """
    src, dst = Path(src), Path(dst)
    if dst.exists():
        return dst
    try:
        if IS_WIN and src.is_dir():
            subprocess.run(["cmd", "/c", "mklink", "/J", str(dst), str(src)],
                           capture_output=True, text=True, check=True)
            return dst
        os.link(src, dst)  # hardlink; no admin rights needed on the same volume
        return dst
    except Exception:  # noqa: BLE001
        if src.is_dir():
            shutil.copytree(src, dst)
        else:
            shutil.copyfile(src, dst)
        return dst


def check_tools(require_ffmpeg: bool = True) -> list[str]:
    """Return a list of problems (empty == ok)."""
    problems: list[str] = []
    if require_ffmpeg:
        for name, path in (("ffmpeg", FFMPEG), ("ffprobe", FFPROBE)):
            if not shutil.which(path):
                problems.append(f"{name} not found on PATH")
    venv_python = Path(__file__).resolve().parents[1] / ".venv" / ("Scripts/python.exe" if IS_WIN else "bin/python")
    return problems
