"""نقطه ورود ربات"""

from telegram.constants import ParseMode
from telegram.ext import Application, Defaults

from logs import logger_config
logger = logger_config.logger

from handlers.config import bot_token

if not bot_token or bot_token == 'your_bot_token_here':
    raise SystemExit('⚠️ مقدار BOT_TOKEN را در فایل .env کامل کنید.')

# ساخت فایل‌های پیش‌فرض داده
from data import create_defaults
create_defaults()

from modules import group_reply, registration, send_message
from modules import admin_panel
from handlers import commands

CLEANUP_INTERVAL = 60  # ثانیه


async def cleanup_job(context):
    """پاک‌سازی دوره‌ای جلسه‌های منقضی (ثبت‌نام، متن پیام، اکشن ادمین)"""
    registration.cleanup_expired()
    send_message.cleanup_expired()
    admin_panel.cleanup_expired()


def main():
    application = (
        Application.builder()
        .token(bot_token)
        .defaults(Defaults(parse_mode=ParseMode.HTML))
        .build()
    )
    # ترتیب مهم است: هندلرهای حالت‌دار (جلسه ثبت‌نام/پیام/پنل) قبل از fallback
    group_reply.register(application)
    registration.register(application)
    send_message.register(application)
    admin_panel.register(application)
    commands.register(application)
    application.job_queue.run_repeating(cleanup_job, interval=CLEANUP_INTERVAL, first=CLEANUP_INTERVAL)
    print('BOT IS RUNNING...!')
    application.run_polling()


if __name__ == '__main__':
    main()
