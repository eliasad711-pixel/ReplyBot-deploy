"""دستورهای عمومی خصوصی: شروع، پنل، لغو و پیام پیش‌فرض"""

from telegram.ext import Application, CommandHandler, MessageHandler, filters

from handlers.config import is_admin
from modules import admin_panel, registration, send_message

WELCOME_TEXT = (
    '👋 سلام!\n'
    'برای ارتباط با مدیریت:\n'
    '• به پیام اطلاعیه در گروه ریپلای دهید.\n'
    '• یا در گروه، دکمه‌های «ثبت‌نام» و «پیام» را بزنید.\n'
    'لغو فرایند جاری: /cancel'
)


async def start_cmd(update, context):
    if is_admin(update.effective_user.id):
        await admin_panel.send_menu(update, context)
    else:
        await update.effective_message.reply_text(WELCOME_TEXT)


async def panel_cmd(update, context):
    if is_admin(update.effective_user.id):
        await admin_panel.send_menu(update, context)


async def cancel_cmd(update, context):
    user_id = update.effective_user.id
    registration.SESSIONS.pop(user_id, None)
    send_message.cancel(user_id)
    admin_panel.cancel(user_id)
    await update.effective_message.reply_text('✅ فرایند جاری لغو شد.')


async def fallback_text(update, context):
    """متن بدون دستور در خصوصی (بدون جلسه فعال)"""
    if is_admin(update.effective_user.id):
        await update.effective_message.reply_text('🛠 برای باز کردن پنل، دستور /panel را بفرستید.')
    else:
        await update.effective_message.reply_text(WELCOME_TEXT)


def register(application: Application):
    application.add_handler(CommandHandler('start', start_cmd, filters=filters.ChatType.PRIVATE), group=0)
    application.add_handler(CommandHandler('help', start_cmd, filters=filters.ChatType.PRIVATE), group=0)
    application.add_handler(CommandHandler('panel', panel_cmd, filters=filters.ChatType.PRIVATE), group=0)
    application.add_handler(CommandHandler('cancel', cancel_cmd, filters=filters.ChatType.PRIVATE), group=0)
    # آخرین هندلر خصوصی: هر متن بدون جلسه فعال
    application.add_handler(
        MessageHandler(filters.ChatType.PRIVATE & filters.TEXT & ~filters.COMMAND, fallback_text),
        group=2,
    )
