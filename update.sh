#!/bin/bash
# بهروزرسانی ربات از مخزن و ریاستارت آن: bash ~/replybot/update.sh

APP_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$APP_DIR" || exit 1

echo "گرفتن نسخه جدید از مخزن"
git checkout -- . || true
git pull --ff-only || { echo "بهروزرسانی گیت ناموفق بود؛ دستی بررسی کنید: git status"; exit 1; }

if [ ! -x "$APP_DIR/venv/bin/python" ]; then
    echo "محیط پایتون نیست؛ اول deploy.sh را اجرا کنید."
    exit 1
fi

"$APP_DIR/venv/bin/pip" install --quiet --upgrade pip
"$APP_DIR/venv/bin/pip" install --quiet -r requirements.txt || {
    echo "نصب وابسته‌ها ناموفق بود."
    exit 1
}

pkill -f "$APP_DIR/main.py" >/dev/null 2>&1
sleep 2
bash "$APP_DIR/run_bot.sh"
sleep 15
echo "لاگ:"
tail -n 20 "$APP_DIR/logs/cron.log"
