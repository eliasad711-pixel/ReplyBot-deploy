"""نقطه ورود ربات"""

import atexit
import os

from telegram.constants import ParseMode
from telegram.ext import Application, Defaults

from logs import logger_config
logger = logger_config.logger

from handlers.config import bot_token, proxy_url

if not bot_token or bot_token == 'your_bot_token_here':
    raise SystemExit('⚠️ مقدار BOT_TOKEN را در فایل .env کامل کنید.')

# ساخت فایل‌های پیش‌فرض داده
from data import create_defaults
create_defaults()

from modules import group_reply, registration, send_message
from modules import admin_panel
from handlers import commands

CLEANUP_INTERVAL = 60  # ثانیه
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOCK_FILE = os.path.join(BASE_DIR, 'bot.lock')

# نگه‌داشتن قفل تا زمانی که پروسه زنده است (برای اجرای خودکار با cron)
_lock_handle = None


def acquire_single_instance():
    """جلوگیری از اجرای هم‌زمان دو نسخه از ربات (مهم برای اجرای خودکار با cron)"""
    global _lock_handle
    try:
        import fcntl
    except ImportError:  # ویندوز: قفل فایل نداریم، اجرای معمولی ادامه می‌یابد
        return True
    handle = open(LOCK_FILE, 'w')
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        return False
    handle.write(str(os.getpid()))
    handle.flush()
    _lock_handle = handle
    atexit.register(handle.close)
    return True


async def cleanup_job(context):
    """پاک‌سازی دوره‌ای جلسه‌های منقضی (ثبت‌نام، متن پیام، اکشن ادمین)"""
    registration.cleanup_expired()
    send_message.cleanup_expired()
    admin_panel.cleanup_expired()


def build_application():
    builder = (
        Application.builder()
        .token(bot_token)
        .defaults(Defaults(parse_mode=ParseMode.HTML))
        # شبکه‌های کند یا پروکسی: مهلت‌های پیش‌فرض ۵ ثانیه کافی نیست
        .connect_timeout(20.0)
        .read_timeout(20.0)
        .write_timeout(20.0)
        .pool_timeout(20.0)
        .get_updates_connect_timeout(20.0)
        .get_updates_read_timeout(30.0)
    )
    if proxy_url:
        # پروکسی برای هاست‌هایی که دسترسی مستقیم به api.telegram.org ندارند
        builder = builder.proxy(proxy_url).get_updates_proxy(proxy_url)
        logger.info('استفاده از پروکسی: %s', proxy_url)
    return builder.build()


def main():
    if not acquire_single_instance():
        print('⚠️ نسخهٔ دیگری از ربات همین حالا در حال اجراست. اجرای این نسخه متوقف شد.')
        return

    application = build_application()
    # ترتیب مهم است: هندلرهای حالت‌دار (جلسه ثبت‌نام/پیام/پنل) قبل از fallback
    group_reply.register(application)
    registration.register(application)
    send_message.register(application)
    admin_panel.register(application)
    commands.register(application)
    application.job_queue.run_repeating(cleanup_job, interval=CLEANUP_INTERVAL, first=CLEANUP_INTERVAL)
    print('BOT IS RUNNING...!')
    try:
        application.run_polling()
    except Exception as error:  # noqa: BLE001 - راهنمای خطاهای رایج راه‌اندازی
        logger.exception('ربات متوقف شد')
        print(
            '\n⚠️ ربات نتوانست به api.telegram.org وصل شود:\n'
            f'   {error}\n\n'
            '   اگر روی هاست یا سروری داخل ایران اجرا می‌کنید، تلگرام از آن شبکه\n'
            '   در دسترس نیست. مقدار PROXY_URL را در فایل .env تنظیم کنید\n'
            '   (مثال: socks5://127.0.0.1:1080 یا http://127.0.0.1:8080) و دوباره اجرا کنید.\n'
        )
        raise


if __name__ == '__main__':
    main()
