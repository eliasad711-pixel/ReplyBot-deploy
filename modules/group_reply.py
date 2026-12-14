"""ریپلای گروه: پیام اطلاعیه، دریافت پیام کاربران و نمایش پاسخ ادمین در گروه"""

import time

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, ReplyParameters
from telegram.ext import Application, MessageHandler, filters

from data.storage import settings
from handlers.config import is_admin
from handlers.utils import ban_keyboard, esc, is_banned, send_to_admins, user_limiter
from logs.logger_config import logger

BTN_REG = 'reg:start'
BTN_MSG = 'msg:start'

FORWARD_TTL = 24 * 60 * 60   # مدت اعتبار نگاشت ریپلای‌های ادمین
FORWARD_LIMIT = 500          # سقف نگاشت‌های همزمان

ANNOUNCE_TEXT = (
    '👋 به گروه خوش آمدید.\n'
    '💬 برای ارتباط با مدیریت، به همین پیام ریپلای کنید.\n'
    'با دکمه‌های زیر هم می‌توانید در فرم ثبت‌نام شرکت کنید یا مستقیم پیام بفرستید.'
)

# نگاشت «آیدی پیام فورواردشده در چت ادمین» → مشخصات پیام کاربر در گروه
FORWARD_MAP = {}


def announce_buttons():
    """کیبورد پیام اطلاعیه بر اساس وضعیت فعال/غیرفعال دکمه‌ها"""
    rows = []
    if settings.data.get('register_button_enabled', True):
        rows.append([InlineKeyboardButton('📝 ثبت‌نام', callback_data=BTN_REG)])
    if settings.data.get('message_button_enabled', True):
        rows.append([InlineKeyboardButton('💬 پیام', callback_data=BTN_MSG)])
    return InlineKeyboardMarkup(rows) if rows else None


async def send_announce(bot):
    """ارسال پیام اطلاعیه در گروه پیام و ذخیره آیدی آن"""
    group_id = settings.data.get('message_group_id')
    if not group_id:
        raise ValueError('گروه پیام تنظیم نشده است')
    msg = await bot.send_message(group_id, ANNOUNCE_TEXT, reply_markup=announce_buttons())
    settings.data['announce_message_id'] = msg.message_id
    settings.save()
    return msg


async def update_announce(bot):
    """به‌روزرسانی کیبورد پیام اطلاعیه موجود (اگر هنوز موجود باشد)"""
    group_id = settings.data.get('message_group_id')
    msg_id = settings.data.get('announce_message_id')
    if not group_id or not msg_id:
        return
    try:
        await bot.edit_message_text(
            ANNOUNCE_TEXT, chat_id=group_id, message_id=msg_id,
            reply_markup=announce_buttons(),
        )
    except Exception:
        pass


def _remember_forward(admin_chat_id, msg_id, user_id, user_msg_id):
    now = time.time()
    FORWARD_MAP[msg_id] = {
        'chat_id': admin_chat_id,
        'user_id': user_id,
        'user_msg_id': user_msg_id,
        'ts': now,
    }
    if len(FORWARD_MAP) > FORWARD_LIMIT:
        oldest = min(FORWARD_MAP, key=lambda k: FORWARD_MAP[k]['ts'])
        del FORWARD_MAP[oldest]


def _prune_forwards():
    limit = time.time() - FORWARD_TTL
    for key in [k for k, v in FORWARD_MAP.items() if v['ts'] < limit]:
        del FORWARD_MAP[key]


class _GroupAnnounceFilter(filters.MessageFilter):
    """ریپلای کاربر (غیر ادمین) به پیام اطلاعیه در گروه"""

    def filter(self, message):
        if not message.text or message.text.startswith('/'):
            return False
        if not message.reply_to_message:
            return False
        group_id = settings.data.get('message_group_id')
        if not group_id or message.chat_id != group_id:
            return False
        announce_id = settings.data.get('announce_message_id')
        if not announce_id or message.reply_to_message.message_id != announce_id:
            return False
        return not is_admin(message.from_user.id)


group_announce_filter = _GroupAnnounceFilter()


class _AdminReplyFilter(filters.MessageFilter):
    """ریپلای ادمین در خصوصی روی پیام فورواردشده از گروه"""

    def filter(self, message):
        if not message.text:
            return False
        if not message.reply_to_message:
            return False
        return message.reply_to_message.message_id in FORWARD_MAP


admin_reply_filter = _AdminReplyFilter()


async def user_group_reply(update, context):
    """ریپلای کاربر به پیام اطلاعیه → ارسال خصوصی متن به همه ادمین‌ها"""
    message = update.message
    user = message.from_user
    if is_banned(user.id):
        return
    if not user_limiter.check(user.id):
        await message.reply_text('⚠️ پیام‌های زیادی فرستاده‌اید؛ کمی بعد دوباره تلاش کنید.')
        return
    try:
        header = f'👤 {esc(user.first_name) or "کاربر"}'
        if user.username:
            header += f' | @{esc(user.username)}'
        text = (
            '💬 پیام جدید از گروه\n'
            f'{header}\n'
            f'🆔 <code>{user.id}</code>\n'
            '——————————\n'
            f'{esc(message.text)}'
        )
        sent = await send_to_admins(context.bot, text, reply_markup=ban_keyboard(user.id))
        for admin_chat_id, msg_id in sent:
            _remember_forward(admin_chat_id, msg_id, user.id, message.message_id)
        if sent:
            await message.reply_text('✅ پیام شما به مدیریت ارسال شد.')
        else:
            await message.reply_text('⚠️ در ارسال پیام به مدیریت مشکلی پیش آمد.')
    except Exception as exc:
        logger.warning('ارسال پیام کاربر به ادمین‌ها ناموفق بود: %s', exc)
        await message.reply_text('⚠️ در ارسال پیام به مدیریت مشکلی پیش آمد.')


async def admin_group_reply(update, context):
    """پاسخ ادمین (ریپلای روی پیام فورواردشده در خصوصی) → نمایش در گروه با ریپلای پیام کاربر"""
    message = update.message
    _prune_forwards()
    info = FORWARD_MAP.get(message.reply_to_message.message_id)
    group_id = settings.data.get('message_group_id')
    if not group_id:
        await message.reply_text('⚠️ گروه پیام هنوز تنظیم نشده است.')
        return
    if not info:
        await message.reply_text('⚠️ پیام اصلی قدیمی شده؛ لطفاً از خود گروه پاسخ دهید.')
        return
    try:
        await context.bot.send_message(
            group_id,
            '👤 پاسخ مدیریت:\n\n' + esc(message.text),
            reply_parameters=ReplyParameters(message_id=info['user_msg_id']),
            reply_markup=ban_keyboard(info['user_id']),
        )
        await message.reply_text('✅ پاسخ شما در گروه ارسال شد.')
    except Exception as exc:
        logger.warning('ارسال پاسخ ادمین به گروه ناموفق بود: %s', exc)
        await message.reply_text('⚠️ ارسال پاسخ به گروه ناموفق بود.')


def register(application: Application):
    application.add_handler(
        MessageHandler(filters.ChatType.GROUPS & group_announce_filter, user_group_reply),
        group=2,
    )
    application.add_handler(
        MessageHandler(filters.ChatType.PRIVATE & admin_reply_filter, admin_group_reply),
        group=2,
    )
