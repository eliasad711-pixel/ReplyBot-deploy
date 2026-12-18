import time

from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CallbackQueryHandler, MessageHandler, filters

from data.storage import button_text, settings
from handlers.utils import is_keyboard_text, ban_keyboard, esc, is_banned, user_limiter
from modules.group_reply import remember_group_message
from logs.logger_config import logger

PENDING_TTL = 10 * 60

PENDING = {}

def cancel_rows():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(button_text('msg_cancel'), callback_data='msg:cancel')],
    ])


def cleanup_expired():
    limit = time.time() - PENDING_TTL
    for uid in [u for u, p in PENDING.items() if p['ts'] < limit]:
        del PENDING[uid]


def cancel(user_id):
    PENDING.pop(user_id, None)


async def msg_start(update, context):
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
            '💬 لطفاً پیام خود را (متن، عکس، فایل...) در همین چت ارسال کنید.\n'
            'پیام شما ناشناس در گروه پیام نمایش داده می‌شود.',
            reply_markup=cancel_rows(),
        )
        await query.answer('📖 به پیام خصوصی مراجعه کنید.', show_alert=True)
    except Exception:
        PENDING.pop(user_id, None)
        await query.answer('⚠️ ابتدا ربات را استارت کنید و دوباره تلاش کنید.', show_alert=True)


class _PendingTextFilter(filters.MessageFilter):
    def filter(self, message):
        if message.text and message.text.startswith('/'):
            return False
        if message.text and is_keyboard_text(message.text):
            return False
        return message.from_user is not None and message.from_user.id in PENDING


pending_text_filter = _PendingTextFilter()


async def start_message_private(update, context):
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
        '💬 لطفاً پیام خود را (متن، عکس، فایل...) در همین چت ارسال کنید.\n'
        'پیام شما ناشناس در گروه پیام نمایش داده می‌شود.',
        reply_markup=cancel_rows(),
    )


async def msg_text_handler(update, context):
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
    if group_id == None:
        await message.reply_text('⚠️ گروه پیام هنوز تنظیم نشده است؛ بعداً دوباره تلاش کنید.')
        return
    try:
        sent = await context.bot.copy_message(
            chat_id=group_id, from_chat_id=user.id, message_id=message.message_id,
            reply_markup=ban_keyboard(user.id),
        )
        msg_id = sent.message_id
    except Exception as exc:
        logger.warning('کپی فنی پیام ناموفق بود؛ ارسال متنی: %s', exc)
        try:
            sent = await context.bot.send_message(
                group_id,
                '💬 پیام ناشناس\n——————————\n' + esc(message.text or '📎 (عکس یا فایل)'),
                reply_markup=ban_keyboard(user.id),
            )
            msg_id = sent.message_id
        except Exception as exc2:
            logger.warning('ارسال پیام کاربر به گروه پیام ناموفق بود: %s', exc2)
            await message.reply_text('⚠️ در ارسال پیام مشکلی پیش آمد؛ بعداً دوباره تلاش کنید.')
            return
    remember_group_message(msg_id, user.id, message.message_id)
    await message.reply_text('✅ پیام شما ارسال شد.')


async def msg_cancel(update, context):
    query = update.callback_query
    PENDING.pop(query.from_user.id, None)
    await query.answer('لغو شد.')
    try:
        await query.edit_message_text('❌ لغو شد.')
    except Exception:
        pass


def register(application: Application):
    application.add_handler(CallbackQueryHandler(msg_start, pattern=r'^msg:start$'), group=1)
    application.add_handler(CallbackQueryHandler(msg_cancel, pattern=r'^msg:cancel$'), group=1)
    application.add_handler(
        MessageHandler(filters.ChatType.PRIVATE & pending_text_filter, msg_text_handler),
        group=2,
    )
