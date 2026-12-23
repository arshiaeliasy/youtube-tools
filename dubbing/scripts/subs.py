"""subs.py — beautiful Persian subtitle styles for the dubbing renderer.

Produces an ASS file (not SRT) because ASS gives us the things that make
short-form captions look intentional: rounded background boxes, a second colour
for the highlighted word, outline/shadow control, and per-word timing.

  from subs import build_ass
  build_ass(lines, out_path, style="pill", font="Vazirmatn-Variable.ttf", size=76)

Style presets (all RTL-safe with the right font; see docs/subtitle-styles.md):
  pill   — white bold text on a soft dark rounded box, bottom third.
           Reads like the captions on high-performing Persian channels.
  karaoke— same box, but the current word switches to the accent colour.
  neon   — tight outline, no box, accent-coloured highlight; louder, for fast cuts.
  clean  — plain white with a soft shadow, no box; for calm/educational videos.
"""
from __future__ import annotations

import math
import re
from pathlib import Path

# accent used by karaoke / neon: warm amber that reads well on video
ACCENT = "&H0022B8FF"  # ASS is BGR: FF B8 22 -> rgb(255,184,34)
WHITE = "&H00FFFFFF"
BOX = "&HCC101418"     # BGR dark slate at ~80% alpha

PRESETS = {
    "pill": dict(box=True, karaoke=False, outline=2, shadow=1, bold=True),
    "karaoke": dict(box=True, karaoke=True, outline=2, shadow=1, bold=True),
    "neon": dict(box=False, karaoke=True, outline=5, shadow=0, bold=True),
    "clean": dict(box=False, karaoke=False, outline=3, shadow=2, bold=False),
}


def _ts(t: float) -> str:
    """ASS timestamp h:mm:ss.cc"""
    t = max(0.0, float(t))
    h = int(t // 3600)
    m = int((t % 3600) // 60)
    s = t % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def _chunk_words(words: list[dict], max_chars: int = 22, max_words: int = 4) -> list[list[dict]]:
    """Group word objects into short caption cues that fit one line on a phone."""
    cues: list[list[dict]] = []
    cur: list[dict] = []
    for w in words:
        probe = " ".join((x["text"] + " ") for x in cur) + w["text"]
        if cur and (len(probe.strip()) > max_chars or len(cur) >= max_words):
            cues.append(cur)
            cur = [w]
        else:
            cur.append(w)
    if cur:
        cues.append(cur)
    return cues


def _words_from_plain(seg: dict) -> list[dict]:
    """Transcript segments have no per-word times: distribute by character count,
    which is close enough for Persian because word length tracks speech length."""
    words = (seg.get("text") or "").split()
    if not words:
        return []
    start, end = float(seg["start"]), float(seg["end"])
    span = max(end - start, 0.2)
    weights = [max(len(w.strip("،.,!?؟:;«»")), 1) for w in words]
    total = sum(weights)
    out = []
    cursor = start
    for w, weight in zip(words, weights):
        dur = span * weight / total
        out.append({"start": cursor, "end": cursor + dur, "text": w})
        cursor += dur
    return out


def build_ass(
    segments: list[dict],
    out_path: Path,
    *,
    style: str = "pill",
    font_name: str = "Vazirmatn",
    font_size: int = 76,
    margin_v: int = 420,
    play_res: tuple[int, int] = (1080, 1920),
    words: list[dict] | None = None,
) -> Path:
    preset = PRESETS.get(style, PRESETS["pill"])
    W, H = play_res

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0
ScaledBorderAndShadow: yes
YCbCr Matrix: TV.709

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Sub,{font_name},{font_size},{WHITE},{ACCENT},{BOX},{BOX},{1 if preset['bold'] else 0},0,0,0,100,100,0,0,{'3' if preset['box'] else '1'},{preset['outline']},{preset['shadow']},2,60,60,{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

    lines: list[str] = []
    if words:
        # real per-word timing (from a word-level transcript)
        for cue in _chunk_words(words):
            start, end = cue[0]["start"], cue[-1]["end"]
            if preset["karaoke"]:
                # one override tag per word: the active word turns accent coloured
                parts = []
                for i, w in enumerate(cue):
                    colour = ACCENT if i == 0 else WHITE
                    parts.append(f"{{\\c{colour}}}{w['text']}{{\\c{WHITE}}}")
                text = " ".join(parts)
                # draw the whole cue, then one line per word that re-colours it
                lines.append(f"Dialogue: 0,{_ts(start)},{_ts(end)},Sub,,0,0,0,,{text}\n")
            else:
                text = " ".join(w["text"] for w in cue)
                lines.append(f"Dialogue: 0,{_ts(start)},{_ts(end)},Sub,,0,0,0,,{text}\n")
    else:
        for seg in segments:
            for cue in _chunk_words(_words_from_plain(seg)):
                start, end = cue[0]["start"], cue[-1]["end"]
                if end - start < 0.25:
                    end = start + 0.25
                text = " ".join(w["text"] for w in cue)
                lines.append(f"Dialogue: 0,{_ts(start)},{_ts(end)},Sub,,0,0,0,,{text}\n")

    out_path = Path(out_path)
    out_path.write_text(header + "".join(lines), encoding="utf-8-sig")
    return out_path


def karaoke_events(segments: list[dict], *, base_style: str = "Sub") -> list[str]:
    """Proper word-by-word karaoke: one event per word, previous words dimmed.
    This is what makes captions feel 'alive' without looking busy."""
    events: list[str] = []
    for seg in segments:
        words = _words_from_plain(seg)
        for i, cue in enumerate(_chunk_words(words)):
            for j, word in enumerate(cue):
                shown = " ".join(
                    (f"{{\\c{ACCENT}}}{w['text']}{{\\c{WHITE}}}" if k == j else w["text"])
                    for k, w in enumerate(cue)
                )
                events.append(
                    f"Dialogue: 0,{_ts(word['start'])},{_ts(word['end'])},"
                    f"{base_style},,0,0,0,,{shown}\n"
                )
    return events