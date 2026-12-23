"""run_wizard.py — ask the few questions that matter, then run the dub.

  python scripts/run_wizard.py

Why a Python wizard and not a .ps1: Persian prompts must be written as UTF-8, and a
.ps1 file that Windows PowerShell reads without a BOM mangles them. This file is UTF-8
and the console is switched to UTF-8 on start.

Everything the pipeline needs can be expressed as flags, so the wizard only collects
flags and then calls dub.py in the same process.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
    sys.stdin.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
except Exception:  # noqa: BLE001
    pass

ROOT = Path(__file__).resolve().parents[1]
VIDEO_EXT = {".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi"}


def ask(prompt: str, default: str = "") -> str:
    suffix = f" [{default}]" if default else ""
    try:
        answer = input(f"{prompt}{suffix}: ").strip()
    except (EOFError, KeyboardInterrupt):
        print("\nبی‌خیال شد. هر وقت خواستی دوباره بزن.")
        raise SystemExit(0)
    return answer or default


def choose(prompt: str, options: list[tuple[str, str]], default: int = 1) -> str:
    print(f"\n{prompt}")
    for i, (key, label) in enumerate(options, 1):
        print(f"  {i}. {label}  ({key})")
    raw = ask(f"شماره را بزن", str(default))
    try:
        return options[int(raw) - 1][0]
    except (ValueError, IndexError):
        print("ورودی نامعتبر؛ گزینه‌ی پیش‌فرض انتخاب شد.")
        return options[default - 1][0]


def find_video() -> Path:
    videos = sorted(
        [p for p in (ROOT / "input").iterdir() if p.suffix.lower() in VIDEO_EXT and p.is_file()]
        if (ROOT / "input").is_dir()
        else []
    )
    if videos:
        if len(videos) == 1:
            print(f"\nویدیو پیدا شد: {videos[0].name}")
            return videos[0]
        opts = [(str(i), p.name) for i, p in enumerate(videos, 1)]
        idx = choose("کدام ویدیو؟", opts, 1)
        return videos[int(idx) - 1]
    print("\nدر پوشه‌ی input هیچ ویدیویی نیست.")
    while True:
        raw = ask("مسیر کامل فایل ویدیو را بچسبان (یا Enter برای انصراف)")
        if not raw:
            raise SystemExit("اول یک ویدیوی کوتاه در پوشه‌ی input بگذار، بعد دوباره بزن.")
        p = Path(raw.strip('"').strip("'"))
        if p.is_file():
            return p
        print("این مسیر وجود ندارد. دوباره.")


def main() -> int:
    print("=" * 60)
    print("  دوبله‌ی فارسی — ویزارد")
    print("=" * 60)

    # 0. environment
    model = ROOT / "models" / "ggml-small.bin"
    if not model.is_file():
        print("\nمدل تشخیص گفتار نیست. اول این را بزن:")
        print("  powershell -ExecutionPolicy Bypass -File scripts\\setup.ps1")
        return 1

    video = find_video()

    # 1. voice
    engine = choose(
        "صدای دوبله را انتخاب کن:",
        [
            ("xtts:ref", "کلون صدای خودت — طبیعی‌ترین، نیاز به کلیپ مرجع"),
            ("edge:farid", "مرد — نورال مایکروسافت"),
            ("edge:dilara", "زن — نورال مایکروسافت"),
            ("piper:amir", "مرد — محلی، بدون اینترنت"),
            ("piper:ganji", "مرد — محلی"),
            ("piper:mana-offline", "زن — «مانا»، صدای ضبط‌شده‌ی واقعی (باید وصل شود)"),
        ],
        2,
    )
    eng, voice = engine.split(":", 1)

    if voice.endswith("-offline"):
        print("\nصدای «مانا» (tiny-ava) هنوز به خط لوله وصل نشده.")
        print("توضیح و مقایسه: docs\\voice-options-fa.md")
        eng, voice = "piper", "amir"
        print("برای این اجرا از piper:amir استفاده می‌شود.")

    if eng == "xtts":
        ref = ROOT / "work" / "reference-voice" / "reference.wav"
        if not ref.is_file():
            print("\nکلون صدا هنوز آماده نیست. دوبار این را بزن:")
            print("  1) python scripts\\xtts_setup.py")
            print("  2) python scripts\\xtts_setup.py --reference <your-6-15s-clip.wav>")
            print("\nجزئیات و شرایط مجوز: docs\\voice-options-fa.md")
            eng, voice = "edge", "farid"
            print("برای این اجرا از صدای edge:farid استفاده می‌شود.")

    # 2. delivery
    speed = ask("\nسرعت گفتار (۱ = عادی، ۱.۱ = زنده‌تر)", "1.08")
    pitch = ask("تغییر زیر و بمی صدا به هرتز (۰ = عادی، -۱۵ = بم‌تر)", "-10" if eng == "edge" else "0")
    style = choose(
        "ظاهر زیرنویس:",
        [("pill", "کادر گرد، خوانا (پیش‌فرض)"), ("karaoke", "کادر + هایلایت کلمه"), ("neon", "بدون کادر، دور خط")],
        1,
    )

    # 3. translation
    key_file = ROOT / ".secrets" / "deepseek.key"
    has_key = key_file.is_file() and key_file.read_text(encoding="utf-8-sig").strip() != ""
    translation = ROOT / "work" / "translation.json"

    use_key = "n"
    if not has_key:
        print("\nکلید ترجمه‌ی خودکار نیست (فایل .secrets\\deepseek.key).")
        print("بدون کلید هم می‌شود: اسکریپت متن اصلی را استخراج می‌کند و تو ترجمه را می‌نویسی.")
    else:
        use_key = ask("\nکلید ترجمه پیدا شد. ترجمه‌ی خودکار انجام شود؟ (y/n)", "y")

    args = [
        str(video),
        "--engine", eng,
        "--voice", voice,
        "--speed", speed,
        "--sub-style", style,
        "--sub-size", "76",
    ]
    if eng == "edge":
        args += ["--pitch", pitch]
    if use_key.lower().startswith("y") and has_key:
        args += ["--api-key-file", str(key_file)]
    elif translation.is_file():
        args += ["--translation", str(translation)]

    print("\n" + "-" * 60)
    print("دستور نهایی:")
    print("  python scripts\\dub.py " + " ".join(args))
    print("-" * 60)

    from dub import main as dub_main  # same process: no second interpreter, no quoting bugs

    sys.argv = ["dub.py"] + args
    return dub_main()


if __name__ == "__main__":
    raise SystemExit(main())
