# راهنمای قدم‌به‌قدم فارسی

این فایل را می‌توانی چاپ کنی و کنار دستت بگذاری. هر قدم می‌گوید **چه کاری، چرا، و
چه چیزی باید ببینی**. اگر قدمی خطا داد، همان‌جا بایست و خطا را بخوان — هر پیام خطا
می‌گوید دقیقاً چه چیزی کم است.

---

## مرحله ۰ — باز کردن ترمینال درست

1. پوشه‌ی `dubbing` (ریشهٔ همین پروژه) را باز کن.
2. در نوار آدرس بالای پنجره بنویس `powershell` و Enter بزن. یک پنجره‌ی PowerShell
   **در همین پوشه** باز می‌شود.

از این به بعد همه‌ی دستورها را همین‌جا می‌زنی.
اگر روزی پیام «اجرای اسکریپت مجاز نیست» گرفتی، دستور را با این شروع کن:
`powershell -ExecutionPolicy Bypass -File ...`

---

## مرحله ۱ — دانلود یک‌باره‌ی ابزارها و صداها (~۵۵۰ مگابایت)

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
```

این کار سه چیز می‌آورد: مدل تشخیص گفتار، صدای فارسی Piper، و بسته‌های پایتون
(`piper-tts`, `onnxruntime`, `edge-tts`). حدود ۱۰ تا ۲۵ دقیقه طول می‌کشد.

**چه چیزی باید ببینی:** در پایان چند خط `ok ...` و یک فایل نمونه‌ی صدا.

**چک:** 

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1 -CheckOnly
```

باید همه‌ی خط‌ها `ok` باشند.

**اختیاری ولی توصیه‌شده — مقایسه‌ی همه‌ی صداهای فارسی:**

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1 -AllVoices
```

> **یادداشت نسخه:** در اجرای اول `setup.ps1` دو ایراد بود — آدرس مدل VAD که ۴۰۴ می‌داد
> (کل آن مرحله حذف شد؛ پایپ‌لاین به آن نیاز ندارد) و جمله‌ی فارسیِ داخل فایل PowerShell
> که به‌هم می‌ریخت و `edge-tts` را می‌شکست (متن به `scripts\voice_sample.py` منتقل شد).
> هر دو اصلاح شده‌اند. اگر دوباره خطای `unicode` روی متن فارسی دیدی، نسخه‌ی قدیمی را
> اجرا می‌کنی.

---

## مرحله ۲ — یک جمله‌ی فارسی را با گوش انتخاب کن

قبل از دوبله‌ی ویدیوی واقعی، صدای گوینده را انتخاب کن. یک ویدیوی کوتاه (۱۰ ثانیه)
در پوشه‌ی `input\` بگذار و بعد:

```powershell
# طبیعی‌ترین گزینه (صدای نورال مایکروسافت)
python scripts\dub.py "input\test.mp4" --engine edge --voice farid --no-subs

# گزینه‌ی محلی، اگر آفلاین می‌خواهی
python scripts\dub.py "input\test.mp4" --engine piper --voice ganji --no-subs
```

**تصمیم:** فایل خروجی در `output\test-fa.mp4` ساخته می‌شود. گوش کن. اگر صدای
`edge` برایت طبیعی‌تر بود، همان را نگه دار (کیفیت بهتر است). اگر نه، `piper --voice ganji`،
`gyro` یا `reza_ibrahim` را هم امتحان کن.

---

## مرحله ۳ — کلید ترجمه را بگذار (یا ترجمه را خودت بده)

دو راه داری. **راه ساده‌تر** این است که کلید DeepSeek را بگذاری تا ترجمه خودکار شود:

1. پوشه‌ی `.secrets` را بساز.
2. فایلی به نام `deepseek.key` بساز و **فقط** کلید را داخلش بنویس (بدون فاصله‌ی اضافه).

```powershell
New-Item -ItemType Directory -Force .secrets | Out-Null
notepad .secrets\deepseek.key     # کلید را بچسبان، ذخیره کن، ببند
```

**راه دیگر:** کلید نداری؟ یک‌بار اجرا کن تا فایل ترجمه ساخته شود، خودت پرش کن،
بعد دوباره اجرا کن:

```powershell
python scripts\dub.py "input\my-short.mp4"
notepad work\translation.json      # فیلد target را فارسی کن
python scripts\dub.py "input\my-short.mp4"
```

**مهم:** ترجمه را **روان** بنویس، نه تحت‌اللفظی. همان‌طور که یک آدم فارسی‌زبان می‌گوید.

---

## مرحله ۴ — دوبله‌ی نهایی با صدا و زیرنویس دلخواه

```powershell
python scripts\dub.py "input\my-short.mp4" `
    --engine edge --voice farid --speed 1.08 --pitch -15 `
    --sub-style karaoke --sub-size 76 --sub-margin 420 `
    --api-key-file .secrets\deepseek.key
```

| بخش دستور | یعنی چه |
|---|---|
| `--engine edge --voice farid` | طبیعی‌ترین صدای مرد فارسی |
| `--speed 1.08` | ۸٪ تندتر؛ صدا زنده‌تر می‌شود |
| `--pitch -15` | کمی بم‌تر؛ از حالت نازک و رباتی درمی‌آید |
| `--sub-style karaoke` | زیرنویس کادردار با هایلایت کلمه‌ی فعال |
| `--sub-size 76` | اندازه‌ی مناسب موبایل |
| `--sub-margin 420` | زیرنویس از لبه‌ی پایین بالاتر می‌آید |
| `--api-key-file` | ترجمه‌ی خودکار |

**خروجی:** `output\my-short-fa.mp4`
**گزارش:** `docs\dub-report.json` — ببین چه خط‌هایی علامت خورده‌اند.

---

## مرحله ۵ — بازبینی خروجی (این را رد نکن)

ویدیو را ببین و این چهار چیز را چک کن:

1. **صدا از تصویر جدا نیفتاده باشد** — هر جمله باید با حرکت لب یا با صحنه هم‌زمان باشد.
2. **زیرنویس داخل کادر و خوانا باشد** — روی موبایل هم امتحان کن.
3. **صدا رباتی نباشد** — اگر بود، `--speed` را به ۱.۱۲ ببر و `--pitch` را ۱۰ واحد کم کن.
4. **خط‌های علامت‌خورده را کوتاه کن** — هر خط در `dub-report.json` که `note` دارد
   یعنی فارسی‌اش از پنجره‌ی زمانی بلندتر شده. متن را کوتاه‌تر کن و مرحله ۴ را تکرار کن.

---

## رفع اشکال سریع

| مشکل | راه‌حل |
|---|---|
| `missing whisper model` | مرحله ۱ را اجرا کن |
| `Piper failed` | `python -m pip install piper-tts onnxruntime` در همان venv |
| `edge-tts failed` | اینترنت لازم دارد؛ یا `--engine piper` بزن |
| زیرنویس رندر نمی‌شود | مطمئن شو فونت در `assets\fonts\` هست |
| صدا خش دارد | `--speed` را نزدیک ۱.۰ بیاور |
| فارسی چپ‌چین/جدا نمایش داده می‌شود | فونت را عوض کن؛ وزیرمتن درست است، فونت بدون پوشش فارسی نه |
| خروجی طولش از ویدیو بیشتر است | `--no-original-audio` را بزن یا ترجمه را کوتاه کن |

---

## خلاصه‌ی سه دستور

```powershell
# ۱
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1

# ۲ (تست صدا)
python scripts\dub.py "input\test.mp4" --engine edge --voice farid --no-subs

# ۳ (نهایی)
python scripts\dub.py "input\my-short.mp4" --engine edge --voice farid --speed 1.08 `
    --pitch -15 --sub-style karaoke --sub-size 76 --api-key-file .secrets\deepseek.key
```