"""دستورهای عمومی خصوصی: شروع، پنل، لغو و پیام پیش‌فرض"""

from telegram.ext import Application, CommandHandler, MessageHandler, filters

from handlers.config import is_admin
from handlers.utils import KEY_HELP, KEY_MSG, KEY_REG, user_keyboard
from modules import admin_panel, registration, send_message

WELCOME_TEXT = (
    '👋 سلام!\n'
    'از دکمه‌های زیر استفاده کنید:\n'
    '• «📝 ثبت‌نام» — فرم ثبت‌نام همین‌جا خصوصی باز می‌شود.\n'
    '• «💬 پیام به مدیریت» — پیام خصوصی‌تان در گروه پیام نمایش داده می‌شود.\n'
    '• «ℹ️ راهنما» — همین توضیح.\n'
    'در گروه پیام هم می‌توانید به پیام اطلاعیه ریپلای دهید.\n'
    'لغو فرایند جاری: /cancel'
)


async def start_cmd(update, context):
    if is_admin(update.effective_user.id):
        await admin_panel.send_menu(update, context)
        await update.effective_message.reply_text('دکمه‌های کاربری هم در دسترس‌اند:', reply_markup=user_keyboard())
    else:
        await update.effective_message.reply_text(WELCOME_TEXT, reply_markup=user_keyboard())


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
    """متن بدون دستور در خصوصی (بدون جلسه فعال) — شامل دکمه‌های شیشه‌ای کاربر"""
    message = update.effective_message
    text = message.text or ''
    if text == KEY_REG:
        await registration.start_registration_private(update, context)
        return
    if text == KEY_MSG:
        await send_message.start_message_private(update, context)
        return
    if text == KEY_HELP:
        await message.reply_text(WELCOME_TEXT, reply_markup=user_keyboard())
        return
    if is_admin(update.effective_user.id):
        await message.reply_text('🛠 برای باز کردن پنل، دستور /panel را بفرستید.')
    else:
        await message.reply_text(WELCOME_TEXT, reply_markup=user_keyboard())


def register(application: Application):
    application.add_handler(CommandHandler('start', start_cmd, filters=filters.ChatType.PRIVATE), group=0)
    application.add_handler(CommandHandler('help', start_cmd, filters=filters.ChatType.PRIVATE), group=0)
    application.add_handler(CommandHandler('panel', panel_cmd, filters=filters.ChatType.PRIVATE), group=0)
    application.add_handler(CommandHandler('cancel', cancel_cmd, filters=filters.ChatType.PRIVATE), group=0)
    # آخرین هندلر خصوصی: هر متن بدون جلسه فعال (و دکمه‌های شیشه‌ای)
    application.add_handler(
        MessageHandler(filters.ChatType.PRIVATE & filters.TEXT & ~filters.COMMAND, fallback_text),
        group=2,
    )
