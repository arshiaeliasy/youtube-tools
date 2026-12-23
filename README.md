# YouTube Persian tools

ابزارهای پایتون برای تولید محتوای ویدیویی فارسی روی یوتیوب:

- **`dubbing/`** — دوبلهٔ یک ویدیوی کوتاه به فارسی: رونویسی گفتار، ترجمه، تولید گفتار فارسی (دو موتور: `edge-tts` و `piper`)، ساخت زیرنویس فارسی ASS و میکس روی تصویر اصلی.
- **`shorts-from-long-video/`** — تبدیل یک ویدیوی طولانی به چند شورت عمودی ۹:۱۶ با زیرنویس فارسی سوزانده‌شده و متادیتای آمادهٔ انتشار.

## شروع

هر ابزار راهنمای فارسی خودش را دارد:

- [`dubbing/README.md`](dubbing/README.md) و [`dubbing/docs/step-by-step-fa.md`](dubbing/docs/step-by-step-fa.md)
- [`shorts-from-long-video/README.md`](shorts-from-long-video/README.md)

پیش‌نیاز مشترک: `ffmpeg`، پایتون ۳.۱۰+ و دانلود یک‌بارهٔ مدل‌ها/ابزارها با اسکریپت‌های `scripts/setup.ps1`.
مدل‌های گفتار، فایل‌های ورودی/خروجی و نمونه‌های ویدیویی سنگین در مخزن نگه داشته نمی‌شوند.

فونت فارسی: [Vazirmatn](https://github.com/rastikerdar/vazirmatn) با مجوز SIL OFL 1.1 (فایل مجوز کنار فونت‌ها).
