#!/bin/bash
# اجرای ربات با کران هر دقیقه (اگر از قبل در حال اجرا باشد کاری نمیکند)
# * * * * * /bin/bash /home/USERNAME/replybot/run_bot.sh >/dev/null 2>&1

APP_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$APP_DIR" || exit 1

VENV_ACTIVATE="${VENV_ACTIVATE:-$HOME/virtualenv/replybot/3.12/bin/activate}"
if [ -f "$VENV_ACTIVATE" ]; then
    # shellcheck disable=SC1090
    source "$VENV_ACTIVATE"
fi

mkdir -p "$APP_DIR/logs"

if pgrep -f "$APP_DIR/main.py" > /dev/null 2>&1; then
    exit 0
fi

nohup python "$APP_DIR/main.py" >> "$APP_DIR/logs/cron.log" 2>&1 &
echo "$(date '+%Y-%m-%d %H:%M:%S') ربات اجرا شد (pid=$!)" >> "$APP_DIR/logs/cron.log"
