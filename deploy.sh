#!/bin/bash
# راه‌اندازی یک‌بارهٔ ربات روی هاست اشتراکی cPanel
# اجرا: bash ~/replybot/deploy.sh
# کارهایی که انجام می‌دهد: بررسی .env، پیدا کردن پایتون ۳.۹+، ساخت venv، نصب وابسته‌ها،
# نوشتن مسیر venv در run_bot.sh، تنظیم کران هر دقیقه، اجرای فوری ربات و نمایش لاگ.

APP_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$APP_DIR" || exit 1

echo "=================================="
echo "📁 پوشه: $APP_DIR"

# ۱) فایل .env
if [ ! -f "$APP_DIR/.env" ]; then
    echo "❌ فایل .env نیست. با این دستور بسازید (توکن ربات را جای‌گذاری کنید):"
    echo "   cat > $APP_DIR/.env << 'EOF'"
    echo "   BOT_TOKEN=توکن_ربات"
    echo "   ADMIN_IDS=1739167190,1138415115"
    echo "   EOF"
    exit 1
fi
echo "✅ .env هست"

# ۲) پیدا کردن پایتون ۳.۹ یا بالاتر
find_python() {
    local path
    for path in \
        "$APP_DIR/venv/bin/python" \
        "$HOME"/virtualenv/*/*/bin/python \
        "$HOME"/virtualenv/*/bin/python \
        /opt/alt/python3*/bin/python3* \
        /usr/local/bin/python3.1* /usr/local/bin/python3 \
        /usr/bin/python3.1* /usr/bin/python3; do
        [ -x "$path" ] || continue
        if "$path" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' >/dev/null 2>&1; then
            echo "$path"
            return 0
        fi
    done
    return 1
}

PY="$(find_python)"
if [ -z "$PY" ]; then
    echo "❌ پایتون ۳.۹+ پیدا نشد."
    echo "   Tools → Setup Python App → Create Application:"
    echo "   نسخه ۳.۱۲، App root = replybot، startup file = main.py"
    echo "   بعد همین اسکریپت را دوباره اجرا کنید."
    exit 1
fi
echo "✅ پایتون: $PY ($("$PY" --version 2>&1))"

# ۳) ساخت venv و نصب وابسته‌ها
if [ ! -x "$APP_DIR/venv/bin/python" ]; then
    echo "== ساخت venv =="
    "$PY" -m venv "$APP_DIR/venv" || { echo "❌ ساخت venv ناموفق بود."; exit 1; }
fi
echo "== نصب وابسته‌ها =="
"$APP_DIR/venv/bin/pip" install --quiet --upgrade pip
"$APP_DIR/venv/bin/pip" install --quiet -r "$APP_DIR/requirements.txt" || {
    echo "❌ نصب وابسته‌ها ناموفق بود."
    exit 1
}
echo "✅ python-telegram-bot: $("$APP_DIR/venv/bin/python" -c 'import telegram; print(telegram.__version__)' 2>&1)"

# ۴) مسیر venv در run_bot.sh
sed -i 's|^VENV_ACTIVATE=.*|VENV_ACTIVATE="$APP_DIR/venv/bin/activate"|' "$APP_DIR/run_bot.sh"
echo "✅ run_bot.sh: $(grep -m1 '^VENV_ACTIVATE=' "$APP_DIR/run_bot.sh")"

# ۵) کران هر دقیقه (خط تکراری قبلی حذف می‌شود)
CRON_LINE="* * * * * /bin/bash $APP_DIR/run_bot.sh >/dev/null 2>&1"
( crontab -l 2>/dev/null | grep -v -F "$APP_DIR/run_bot.sh"; echo "$CRON_LINE" ) | crontab -
echo "✅ کران:"
crontab -l | grep -F "$APP_DIR/run_bot.sh"

# ۶) اجرای فوری؛ نسخهٔ قبلی اول بسته می‌شود تا نسخهٔ تازه بالا بیاید
pkill -f "$APP_DIR/main.py" >/dev/null 2>&1
mkdir -p "$APP_DIR/logs"
: > "$APP_DIR/logs/cron.log"
bash "$APP_DIR/run_bot.sh"
sleep 15
echo "== لاگ =="
tail -n 30 "$APP_DIR/logs/cron.log"
echo "=================================="
