from telegram.ext import Application, CommandHandler, MessageHandler, filters

from handlers.config import is_admin
from handlers.utils import (
    KEY_ADMIN_PANEL,
    KEY_HELP,
    KEY_MSG,
    KEY_REG,
    button_text,
    esc,
    user_keyboard,
)
from modules import admin_panel, registration, send_message

WELCOME_TEXT = (
    'سلام وقتتون بخیر عزیز🌱\n'
    '\n'
    'ممنونم از اینکه کانال محفل روان‌شناسی رو دنبال می‌کنید. 💚\n'
    '\n'
    'ما اینجا سعی می‌کنیم تا جایی که میشه کارگاه‌هایی رو معرفی کنیم:\n'
    '\n'
    '💯 رایگان باشن یا هزینه پایین و کیفیت بالا داشته باشن، تا دانشجویان روان‌شناسی بتونن ازشون استفاده کنن. 🙂🫱🏻🫲🏻\n'
    '\n'
    'همچنین درباره دغدغه‌های دانشجویان هم در کانال صحبت می‌کنیم.\n'
    '\n'
    'اگر دوست داشتید برای اطلاع رسانی کارگاه های بعدی، می‌توانید عضو کانال بشید:\n'
    '\n'
    '🆔 https://t.me/Association_psy'
)


async def start_cmd(update, context):
    admin = is_admin(update.effective_user.id)
    if admin == True:
        await admin_panel.send_menu(update, context)
        await update.effective_message.reply_text(
            'دکمه‌های کاربری و پنل مدیریت در دسترس‌اند:',
            reply_markup=user_keyboard(show_admin=True),
        )
    else:
        await update.effective_message.reply_text(WELCOME_TEXT, reply_markup=user_keyboard())


async def panel_cmd(update, context):
    if is_admin(update.effective_user.id):
        await admin_panel.send_menu(update, context)
        await update.effective_message.reply_text(
            'دکمه‌های کاربری و پنل مدیریت در دسترس‌اند:',
            reply_markup=user_keyboard(show_admin=True),
        )


async def cancel_cmd(update, context):
    user_id = update.effective_user.id
    registration.SESSIONS.pop(user_id, None)
    send_message.cancel(user_id)
    admin_panel.cancel(user_id)
    await update.effective_message.reply_text('✅ فرایند جاری لغو شد.')


async def fallback_text(update, context):
    message = update.effective_message
    text = message.text or ''
    if text == button_text('key_register') or text == KEY_REG:
        await registration.start_registration_private(update, context)
        return
    if text == button_text('key_message') or text == KEY_MSG:
        await send_message.start_message_private(update, context)
        return
    if text == button_text('key_admin_panel') or text == KEY_ADMIN_PANEL:
        if is_admin(update.effective_user.id):
            await admin_panel.send_menu(update, context)
        else:
            await message.reply_text(WELCOME_TEXT, reply_markup=user_keyboard())
        return
    if text == button_text('key_help') or text == KEY_HELP:
        await message.reply_text(
            WELCOME_TEXT,
            reply_markup=user_keyboard(show_admin=is_admin(update.effective_user.id)),
        )
        return
    if is_admin(update.effective_user.id):
        await message.reply_text(
            f'🛠 برای باز کردن پنل، دکمهٔ «{esc(button_text("key_admin_panel"))}» یا دستور /panel را بزنید.',
            reply_markup=user_keyboard(show_admin=True),
        )
    else:
        await message.reply_text(WELCOME_TEXT, reply_markup=user_keyboard())


def register(application: Application):
    application.add_handler(CommandHandler('start', start_cmd, filters=filters.ChatType.PRIVATE), group=0)
    application.add_handler(CommandHandler('help', start_cmd, filters=filters.ChatType.PRIVATE), group=0)
    application.add_handler(CommandHandler('panel', panel_cmd, filters=filters.ChatType.PRIVATE), group=0)
    application.add_handler(CommandHandler('cancel', cancel_cmd, filters=filters.ChatType.PRIVATE), group=0)
    application.add_handler(
        MessageHandler(filters.ChatType.PRIVATE & filters.TEXT & ~filters.COMMAND, fallback_text),
        group=2,
    )
