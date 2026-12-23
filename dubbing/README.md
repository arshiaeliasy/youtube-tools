# دوبله — Dubbing a short into Persian

این پوشه دوبله‌ی یک ویدیوی کوتاه به فارسی را انجام می‌دهد: ترنسکریپت، ترجمه،
گفتار فارسی طبیعی، **زیرنویس زیبای فارسی**، جا دادن هر خط در پنجره‌ی زمانی خودش،
و میکس روی تصویر اصلی.

👉 **از این‌جا شروع کن: [`docs/step-by-step-fa.md`](docs/step-by-step-fa.md)** — راهنمای قدم‌به‌قدم فارسی.
برای انتخاب صدا و استایل زیرنویس: [`docs/subtitle-styles.md`](docs/subtitle-styles.md).

وضعیت فعلی: **کل زنجیره نوشته و آفلاین تست شده** (جا دادن خط در پنجره، ساخت ترک، میکس،
و رندر زیرنویس فارسی سوزانده‌شده). مدل‌ها باید یک‌بار دانلود شوند.

## دو موتور صدا

| موتور | طبیعی‌بودن | اینترنت | دستور |
|---|---|---|---|
| `edge` — صدای نورال مایکروسافت (`fa-IR-FaridNeural`, `fa-IR-DilaraNeural`) | ★★★★★ | لازم | `--engine edge --voice farid` |
| `piper` — محلی، ۶ صدای فارسی | ★★★☆☆ | لازم نیست | `--engine piper --voice ganji` |

اینجا **صداگزینی واقعی** انجام می‌شود: با `--speed`، `--pitch`، `--sentence-pause` و
`--expressiveness` می‌توانی از حالت رباتی بیرون بیایی. جزئیات در راهنمای بالا.

## وضعیت اجزا

| جزء | وضعیت | توضیح |
|---|---|---|
| ffmpeg 9.1 + فیلتر whisper | ✅ نصب | ترنسکریپت، atempo، adelay، amix، mux |
| `scripts/subs.py` — موتور زیرنویس ASS | ✅ تست‌شده | ۴ استایل: pill، karaoke، neon، clean |
| `scripts/tts.py` — دو موتور صدا | ✅ تست‌شده | piper + edge-tts |
| اسکریپت‌های `dub.py` / `selftest.py` | ✅ تست‌شده | `selftest: PASS` |
| `ggml-small.bin` (whisper) | ⬇️ دانلود کن | مدل گفتار |
| صداهای فارسی Piper | ⬇️ دانلود کن | `-AllVoices` همه‌ی ۶ صدا را می‌آورد |
| `piper-tts` + `onnxruntime` + `edge-tts` | ⬇️ دانلود کن | در `%LOCALAPPDATA%\dsh-media\venv` |

## اجرا

```powershell
# ۱. یک‌بار
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1

# ۲. طبیعی‌ترین صدا + زیرنویس کادردار با هایلایت کلمه
python scripts\dub.py "input\my-short.mp4" `
    --engine edge --voice farid --speed 1.08 --pitch -15 `
    --sub-style karaoke --sub-size 76 --sub-margin 420 `
    --api-key-file .secrets\deepseek.key

# یا کاملاً محلی و آفلاین:
python scripts\dub.py "input\my-short.mp4" --engine piper --voice ganji

# یا بدون ترجمه‌ی خودکار: اول اجرا کن تا translation.json ساخته شود،
# دستی پر کن، بعد دوباره اجرا کن.
```

نکته: اگر کلید API نداری، اسکریپت فایل `work\translation.json` را با متن اصلی
پر می‌کند و می‌گوید دستی ترجمه کن — همین حالت را می‌توانی به من بسپاری.

## فایل‌ها

- `scripts/dub.py` — خط لوله‌ی کامل دوبله
- `scripts/subs.py` — ساخت زیرنویس ASS با استایل (کادر گرد، هایلایت کلمه)
- `scripts/tts.py` — موتورهای صدا (Piper محلی + edge نورال)
- `scripts/translate_only.py` — فقط ترجمه (بدون TTS)
- `scripts/transcribe.py` — ترنسکریپت مستقل
- `scripts/selftest.py` — تست آفلاین همه‌ی مراحل غیر از TTS و whisper
- `scripts/smoke.ps1` — تست سلامت پوشه
- `translation.schema.json` — نمونه‌ی فایل ترجمه
- `skills/faceless-shorts` — اسکیل صداگذاری فارسی محلی (منبع مدل Piper و متن فارسی)
- `docs/step-by-step-fa.md` — راهنمای قدم‌به‌قدم
- `docs/subtitle-styles.md` — انتخاب صدا و استایل زیرنویس

## محدودیت‌های واقعی

- **صدای دوبله صدای گوینده‌ی اصلی نیست.** گوینده‌ی فارسی جای او حرف می‌زند.
  برای شبیه‌سازی صدای خودِ گوینده، مدل کلون صدا لازم است (نصب سنگین + ملاحظات رضایت).
- **`edge` به اینترنت نیاز دارد** (فقط هنگام ساخت صدا). اگر آفلاین لازم داری، `piper`.
- **طول فارسی ≠ طول انگلیسی.** هر خط تا ۱.۳۵ برابر جمع/کش می‌شود؛ خطوطی که بیشتر
  جا نمی‌شوند در `docs/dub-report.json` علامت‌گذاری می‌شوند تا متن‌شان کوتاه شود.
- **موسیقی/افکت اصلی** با `--bed-db` (پیش‌فرض ۱۸- دسی‌بل) زیر صدا می‌ماند.
- **دوبله‌ی صدای دیگران** حق شخصیت/صدا دارد؛ فقط محتوایی که اجازه‌اش را داری.
