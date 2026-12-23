"""translate_only.py — fill work/translation.json from work/transcript.json.

Useful when you want to review the translation before spending TTS time, or when
another machine has the API key.

  python translate_only.py --model deepseek-chat --key-file .secrets/deepseek.key
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import load_json, save_json  # noqa: E402
from dub import translate_simple  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="work")
    ap.add_argument("--target", default="Persian")
    ap.add_argument("--model", default="deepseek-chat")
    ap.add_argument("--key-file", default=None)
    args = ap.parse_args()

    work = Path(args.work).resolve()
    transcript = work / "transcript.json"
    if not transcript.is_file():
        sys.exit(f"run dub.py first to create {transcript}")
    segments = load_json(transcript).get("segments", [])

    api_key = os.environ.get("DEEPSEEK_API_KEY", "")
    if args.key_file:
        api_key = Path(args.key_file).read_text(encoding="utf-8-sig").strip()
    if not api_key:
        sys.exit("no API key: pass --key-file or set DEEPSEEK_API_KEY")

    lines = translate_simple(segments, api_key=api_key, model=args.model, target=args.target)
    save_json(work / "translation.json", {"segments": lines})
    print(f"wrote {work / 'translation.json'} ({len(lines)} lines)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())