# Reply Bot

ربات تلگرام برای ثبت‌نام دوره‌ها و پیام‌های ناشناس.

## راه‌اندازی

Python 3.9 یا بالاتر لازم است.

```bash
pip install -r requirements.txt
```

فایل `.env` را پر کنید:

```
BOT_TOKEN=توکن ربات
ADMIN_IDS=شناسه‌های ادمین با کاما
```

اجرا:

```bash
python main.py
```

ربات را در گروه پیام عضو و در کانال ثبت‌نام ادمین کنید. گروه پیام، کانال ثبت‌نام و کانال اطلاعیه باید جدا باشند. تنظیم چت‌ها از پنل ادمین یا با `/setgroup` انجام می‌شود.

روی cPanel:

```bash
bash ~/replybot/deploy.sh
bash ~/replybot/update.sh
```
