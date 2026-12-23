"""tts.py — speech backends for the dubbing pipeline.

Two local/offline-capable backends, chosen with --engine:

  piper   local ONNX voices. Free, fast on CPU, no account. "amir" is the
          baseline voice; ganji / gyro / reza_ibrahim / magnoliasis and
          ganji_adabi are other Persian voices you can download and compare.
          Naturalness knobs: --speed (tempo) and --sentence-pause.

  edge    Microsoft neural voices (fa-IR-FaridNeural, fa-IR-DilaraNeural) via
          the edge-tts package: the most natural Persian available without an
          account. Needs internet at synthesis time. This is the recommended
          engine when the result must not sound robotic.

Both return a 16 kHz mono WAV so the rest of the pipeline is engine-agnostic.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

# Persian voices in rhasspy/piper-voices worth trying, best-known first.
PERSIAN_PIPER_VOICES = {
    "amir": "fa/fa_IR/amir/medium/fa_IR-amir-medium",
    "ganji": "fa/fa_IR/ganji/medium/fa_IR-ganji-medium",
    "gyro": "fa/fa_IR/gyro/medium/fa_IR-gyro-medium",
    "reza_ibrahim": "fa/fa_IR/reza_ibrahim/medium/fa_IR-reza_ibrahim-medium",
    "magnoliasis": "fa/fa_IR/magnoliasis/medium/fa_IR-magnoliasis-medium",
    "ganji_adabi": "fa/fa_IR/ganji_adabi/medium/fa_IR-ganji_adabi-medium",
}

# Microsoft neural Persian voices (edge-tts). Farid reads calmer; Dilara is warmer.
EDGE_VOICES = {
    "farid": "fa-IR-FaridNeural",
    "dilara": "fa-IR-DilaraNeural",
}

from common import run  # noqa: E402


def _child_env() -> dict[str, str]:
    """Environment for child Python processes that must handle Persian text.

    Without this, a Windows child interpreter decodes piped text using the console
    code page (cp1252 here), Persian arrives as lone surrogates, and piper's espeak
    phonemiser dies with "UnicodeEncodeError: surrogates not allowed".
    """
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def venv_python() -> str:
    """The isolated env setup.ps1 builds; falls back to the current interpreter."""
    candidates = [
        # what setup.ps1 actually builds
        Path(os.environ.get("LOCALAPPDATA", "")) / "dsh-media" / "venv"
        / ("Scripts/python.exe" if os.name == "nt" else "bin/python"),
        # a project-local venv, if the user made one instead
        Path(__file__).resolve().parents[1] / ".venv"
        / ("Scripts/python.exe" if os.name == "nt" else "bin/python"),
    ]
    for cand in candidates:
        if cand.is_file():
            return str(cand)
    return sys.executable


def _which_ffmpeg() -> str:
    return shutil.which("ffmpeg") or "ffmpeg"


def to_wav(src: Path, dst: Path, *, sample_rate: int = 24000) -> Path:
    """Normalise audio to mono and trim edge silence.

    24 kHz, not 16 kHz: Piper voices produce 22.05 kHz and edge-tts 24 kHz, so
    resampling down to 16 kHz threw away the top octave and is exactly what made the
    narration sound dull and "harsh". 16 kHz is only correct INSIDE whisper.
    """
    dst.parent.mkdir(parents=True, exist_ok=True)
    run([
        _which_ffmpeg(), "-hide_banner", "-nostdin", "-loglevel", "error", "-y",
        "-i", str(src),
        "-af", "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.03,"
               "areverse,silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.05,areverse",
        "-ar", str(sample_rate), "-ac", "1", "-c:a", "pcm_s16le", str(dst),
    ])
    return dst


# ---------------------------------------------------------------------------
# Piper
# ---------------------------------------------------------------------------
def synth_piper(
    text: str,
    voice_model: Path,
    out_wav: Path,
    *,
    speed: float = 1.0,
    sentence_pause: float = 0.25,
    noise_scale: float | None = None,
    noise_w: float | None = None,
) -> Path:
    """Local Piper synthesis. noise_scale/noise_w raise expressiveness slightly:
    the defaults are conservative, which is what makes Piper sound flat."""
    if not Path(voice_model).is_file():
        raise SystemExit(
            f"missing Piper voice model: {voice_model}\n"
            "Run scripts\\setup.ps1 (or setup.ps1 -AllVoices to fetch every Persian voice)."
        )
    py = venv_python()
    raw = out_wav.with_name(out_wav.stem + ".raw.wav")
    cmd = [
        py, "-m", "piper",
        "-m", str(voice_model),
        "-f", str(raw),
        "--length_scale", f"{1.0 / max(0.5, speed):.3f}",
        "--sentence_silence", f"{max(0.0, sentence_pause):.3f}",
    ]
    if noise_scale is not None:
        cmd += ["--noise_scale", f"{noise_scale:.3f}"]
    if noise_w is not None:
        # piper-tts spells this one differently from the other flags
        cmd += ["--noise_w_scale", f"{noise_w:.3f}"]
    config = Path(str(voice_model) + ".json")
    if config.is_file():
        cmd += ["-c", str(config)]

    proc = subprocess.run(
        cmd,
        input=text,
        text=True,
        capture_output=True,
        encoding="utf-8",   # write the pipe as UTF-8, not the console code page
        errors="replace",
        env=_child_env(),
    )
    if proc.returncode != 0:
        raise SystemExit(
            "Piper failed. Install it once:\n"
            f"  {py} -m pip install piper-tts onnxruntime\n\n"
            + (proc.stderr or proc.stdout or "")[-1500:]
        )
    return to_wav(raw, out_wav)


# ---------------------------------------------------------------------------
# edge-tts (Microsoft neural, most natural)
# ---------------------------------------------------------------------------
def synth_edge(
    text: str,
    out_wav: Path,
    *,
    voice: str = "fa-IR-FaridNeural",
    speed: float = 1.0,
    pitch: int = 0,
) -> Path:
    """Natural Persian via edge-tts. speed is applied through the voice's own
    rate control (which sounds better than post-hoc time stretching)."""
    py = venv_python()
    raw = out_wav.with_name(out_wav.stem + ".raw.mp3")
    rate = int(round((max(0.5, speed) - 1.0) * 100))
    cmd = [
        py, "-m", "edge_tts",
        "--voice", voice,
        # argparse reads a bare "-10" as an option name, so negative values must be
        # attached with "=": --pitch=-10Hz, not --pitch -10Hz.
        f"--rate={rate:+d}%",
        "--text", text,
        "--write-media", str(raw),
    ]
    if pitch:
        cmd += [f"--pitch={pitch:+d}Hz"]
    proc = subprocess.run(
        cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=_child_env()
    )
    if proc.returncode != 0 or not raw.is_file():
        raise SystemExit(
            "edge-tts failed (it needs internet). Install it once:\n"
            f"  {py} -m pip install edge-tts\n\n"
            + (proc.stderr or proc.stdout or "")[-1500:]
        )
    return to_wav(raw, out_wav)


def resolve_edge_voice(name: str) -> str:
    return EDGE_VOICES.get(name.strip().lower(), name)


_XTTS_CACHE: dict = {}


def synth_xtts(
    text: str,
    out_wav: Path,
    *,
    reference: Path,
    language: str = "fa",
    speed: float = 1.0,
) -> Path:
    """Persian voice cloning through the ParsVoice XTTS-v2 fine-tune.

    The model is loaded once per process: loading it costs several seconds and several
    hundred MB, and dub.py synthesises many lines in a row.
    """
    if "tts" not in _XTTS_CACHE:
        try:
            from TTS.api import TTS  # noqa: PLC0415
        except Exception as exc:  # noqa: BLE001
            raise SystemExit(
                "XTTS is not installed.\n"
                "  python scripts\\xtts_setup.py\n\n"
                f"({exc})"
            ) from exc
        _XTTS_CACHE["tts"] = TTS("MohammadJRanjbar/ParsVoice-XTTS", progress_bar=False)
        _XTTS_CACHE["speed"] = speed

    reference = Path(reference)
    if not reference.is_file():
        raise SystemExit(
            f"missing reference voice: {reference}\n"
            "Record 6-15 s of clean Persian speech and run:\n"
            "  python scripts\\xtts_setup.py --reference <clip.wav>"
        )
    raw = out_wav.with_name(out_wav.stem + ".raw.wav")
    _XTTS_CACHE["tts"].tts_to_file(
        text=text,
        speaker_wav=str(reference),
        language=language,
        speed=speed,
        file_path=str(raw),
    )
    return to_wav(raw, out_wav)


def synth(
    text: str,
    out_wav: Path,
    *,
    engine: str = "piper",
    voice_model: Path | None = None,
    voice: str = "farid",
    reference: Path | None = None,
    speed: float = 1.0,
    sentence_pause: float = 0.25,
    pitch: int = 0,
    expressiveness: float = 0.0,
) -> Path:
    """Unified entry point used by dub.py."""
    if engine == "xtts":
        if reference is None:
            raise SystemExit("engine xtts needs --reference <clip.wav>")
        return synth_xtts(text, out_wav, reference=reference, speed=speed)
    if engine == "edge":
        return synth_edge(text, out_wav, voice=resolve_edge_voice(voice), speed=speed, pitch=pitch)
    if engine != "piper":
        raise SystemExit(f"unknown engine: {engine} (use piper, edge or xtts)")
    voice_model = voice_model or Path("models/fa_IR-amir-medium.onnx")
    # nudge expressiveness only when asked; larger values make Piper unstable
    ns = 0.667 + 0.10 * expressiveness
    nw = 0.8 + 0.10 * expressiveness
    return synth_piper(
        text, voice_model, out_wav,
        speed=speed, sentence_pause=sentence_pause,
        noise_scale=ns, noise_w=nw,
    )
