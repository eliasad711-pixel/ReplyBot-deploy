"""دکمه پیام: گرفتن متن از کاربر در خصوصی و ارسال آن در گروه پیام"""

import time

from telegram.ext import Application, CallbackQueryHandler, MessageHandler, filters

from data.storage import settings
from handlers.utils import KEYBOARD_TEXTS, ban_keyboard, esc, is_banned, user_limiter
from logs.logger_config import logger

PENDING_TTL = 10 * 60  # ثانیه

PENDING = {}  # user_id -> {'ts': ...}


def cleanup_expired():
    limit = time.time() - PENDING_TTL
    for uid in [u for u, p in PENDING.items() if p['ts'] < limit]:
        del PENDING[uid]


def cancel(user_id):
    PENDING.pop(user_id, None)


async def msg_start(update, context):
    """دکمه «پیام» در گروه → درخواست متن از کاربر در خصوصی"""
    query = update.callback_query
    user_id = query.from_user.id
    if is_banned(user_id):
        await query.answer('⛔️ دسترسی شما به ربات مسدود شده است.', show_alert=True)
        return
    if not settings.data.get('message_button_enabled', True):
        await query.answer('⚠️ ارسال پیام غیرفعال است.', show_alert=True)
        return
    if not user_limiter.check(user_id):
        await query.answer('⚠️ درخواست‌های زیادی ارسال کرده‌اید؛ کمی بعد تلاش کنید.', show_alert=True)
        return
    PENDING[user_id] = {'ts': time.time()}
    try:
        await context.bot.send_message(
            user_id,
            '💬 لطفاً متن پیام خود را در همین چت ارسال کنید.\n'
            'پیام شما در گروه برای مدیریت نمایش داده می‌شود.\n'
            'برای لغو، دستور /cancel را بفرستید.',
        )
        await query.answer('📖 به پیام خصوصی مراجعه کنید.', show_alert=True)
    except Exception:
        PENDING.pop(user_id, None)
        await query.answer('⚠️ ابتدا ربات را استارت کنید و دوباره تلاش کنید.', show_alert=True)


class _PendingTextFilter(filters.MessageFilter):
    """کاربری که ربات منتظر متن پیام او است"""

    def filter(self, message):
        if not message.text or message.text.startswith('/'):
            return False
        if message.text in KEYBOARD_TEXTS:
            return False
        return message.from_user.id in PENDING


pending_text_filter = _PendingTextFilter()


async def start_message_private(update, context):
    """شروع گرفتن متن پیام از کیبورد خصوصی کاربر عادی"""
    message = update.effective_message
    user_id = update.effective_user.id
    if is_banned(user_id):
        await message.reply_text('⛔️ دسترسی شما به ربات مسدود شده است.')
        return
    if not settings.data.get('message_button_enabled', True):
        await message.reply_text('⚠️ ارسال پیام در حال حاضر غیرفعال است.')
        return
    if not user_limiter.check(user_id):
        await message.reply_text('⚠️ درخواست‌های زیادی ارسال کرده‌اید؛ کمی بعد تلاش کنید.')
        return
    PENDING[user_id] = {'ts': time.time()}
    await message.reply_text(
        '💬 لطفاً متن پیام خود را در همین چت ارسال کنید.\n'
        'پیام شما در گروه پیام برای مدیریت نمایش داده می‌شود.\n'
        'برای لغو، دستور /cancel را بفرستید.'
    )


async def msg_text_handler(update, context):
    """دریافت متن کاربر و ارسال آن در گروه پیام"""
    message = update.message
    user = message.from_user
    if is_banned(user.id):
        PENDING.pop(user.id, None)
        await message.reply_text('⛔️ دسترسی شما به ربات مسدود شده است.')
        return
    if not user_limiter.check(user.id):
        await message.reply_text('⚠️ پیام‌های زیادی فرستاده‌اید؛ کمی بعد دوباره تلاش کنید.')
        return
    PENDING.pop(user.id, None)
    group_id = settings.data.get('message_group_id')
    if not group_id:
        await message.reply_text('⚠️ گروه پیام هنوز تنظیم نشده است؛ بعداً دوباره تلاش کنید.')
        return
    header = f'👤 {esc(user.first_name) or "کاربر"}'
    if user.username:
        header += f' | @{esc(user.username)}'
    text = (
        '💬 پیام مستقیم کاربر\n'
        f'{header}\n'
        f'🆔 <code>{user.id}</code>\n'
        '——————————\n'
        f'{esc(message.text)}'
    )
    try:
        await context.bot.send_message(group_id, text, reply_markup=ban_keyboard(user.id))
    except Exception as exc:
        logger.warning('ارسال پیام کاربر به گروه پیام ناموفق بود: %s', exc)
        await message.reply_text('⚠️ در ارسال پیام به گروه مشکلی پیش آمد؛ بعداً دوباره تلاش کنید.')
        return
    await message.reply_text('✅ پیام شما در گروه ارسال شد.')


def register(application: Application):
    application.add_handler(CallbackQueryHandler(msg_start, pattern=r'^msg:start$'), group=1)
    application.add_handler(
        MessageHandler(filters.ChatType.PRIVATE & pending_text_filter, msg_text_handler),
        group=2,
    )
