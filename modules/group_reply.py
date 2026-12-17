import time

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, ReplyParameters
from telegram.ext import Application, MessageHandler, filters

from data.storage import get_course, load_state_dict, save_state_dict, settings
from handlers.config import is_admin
from handlers.utils import KEYBOARD_TEXTS, ban_keyboard, esc, is_banned, send_to_admins, user_limiter
from logs.logger_config import logger

BTN_REG = 'reg:start'
BTN_MSG = 'msg:start'

FORWARD_TTL = 24 * 60 * 60
FORWARD_LIMIT = 500

GROUP_TTL = 24 * 60 * 60
GROUP_LIMIT = 500

ANNOUNCE_TEXT = (
    'با دکمهٔ «ثبت‌نام» فرم ثبت‌نام خصوصی برای شما ارسال می‌شود.\n'
    'با دکمهٔ «پیام» هم می‌توانید مستقیم به مدیریت پیام بدهید.\n'
    '(ثبت‌نام از چت خصوصی خود ربات هم امکان‌پذیر است.)'
)

FORWARD_MAP = load_state_dict('forwards')

GROUP_MSG_MAP = load_state_dict('group_msgs')


def _announce_text(course_title):
    return f'📢 {esc(course_title) or "اطلاعیه"}\n——————————\n' + ANNOUNCE_TEXT


def announce_buttons():
    rows = []
    if settings.data.get('register_button_enabled', True):
        rows.append([InlineKeyboardButton('📝 ثبت‌نام', callback_data=BTN_REG)])
    if settings.data.get('message_button_enabled', True):
        rows.append([InlineKeyboardButton('💬 پیام ناشناس', callback_data=BTN_MSG)])
    return InlineKeyboardMarkup(rows) if rows else None


async def send_announce(bot, course_id):
    channel_id = settings.data.get('announce_channel_id')
    if not channel_id:
        raise ValueError('کانال اطلاعیه تنظیم نشده است')
    course = get_course(course_id)
    if not course:
        raise ValueError('این دوره پیدا نشد')
    msg = await bot.send_message(
        channel_id, _announce_text(course.get('title', '')),
        reply_markup=announce_buttons(),
    )
    settings.data['announce'] = {
        'course_id': course.get('id'), 'message_id': msg.message_id, 'chat_id': channel_id,
    }
    settings.save()
    return msg


async def update_announce(bot):
    announce = settings.data.get('announce') or {}
    channel_id = settings.data.get('announce_channel_id')
    msg_id = announce.get('message_id')
    if not channel_id or not msg_id:
        return
    course = get_course(announce.get('course_id'))
    if not course:
        return
    try:
        await bot.edit_message_text(
            _announce_text(course.get('title', '')),
            chat_id=channel_id, message_id=msg_id,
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
    save_state_dict('forwards', FORWARD_MAP)


def _prune_forwards():
    limit = time.time() - FORWARD_TTL
    expired = [k for k, v in FORWARD_MAP.items() if v['ts'] < limit]
    for key in expired:
        del FORWARD_MAP[key]
    if expired:
        save_state_dict('forwards', FORWARD_MAP)


def remember_group_message(msg_id, user_id, user_msg_id=None):
    """پیام کاربر که ربات در گروه پیام فرستاده؛ برای ریپلای مستقیم ادمین در گروه"""
    now = time.time()
    item = {'user_id': user_id, 'ts': now}
    if user_msg_id:
        item['user_msg_id'] = user_msg_id
    GROUP_MSG_MAP[msg_id] = item
    if len(GROUP_MSG_MAP) > GROUP_LIMIT:
        oldest = min(GROUP_MSG_MAP, key=lambda k: GROUP_MSG_MAP[k]['ts'])
        del GROUP_MSG_MAP[oldest]
    save_state_dict('group_msgs', GROUP_MSG_MAP)


def _prune_group_messages():
    limit = time.time() - GROUP_TTL
    expired = [k for k, v in GROUP_MSG_MAP.items() if v['ts'] < limit]
    for key in expired:
        del GROUP_MSG_MAP[key]
    if expired:
        save_state_dict('group_msgs', GROUP_MSG_MAP)


class _GroupAnnounceFilter(filters.MessageFilter):
    def filter(self, message):
        if message.text and message.text.startswith('/'):
            return False
        target = message.reply_to_message
        if not target:
            return False
        announce = settings.data.get('announce') or {}
        if announce.get('message_id') and target.message_id == announce['message_id']:
            chat_id = announce.get('chat_id')
            return not chat_id or message.chat_id == chat_id
        if target.message_id in GROUP_MSG_MAP:
            _prune_group_messages()
            return not is_admin(message.from_user.id)
        return False


group_announce_filter = _GroupAnnounceFilter()


class _AdminReplyFilter(filters.MessageFilter):
    def filter(self, message):
        if message.text and (message.text.startswith('/') or message.text in KEYBOARD_TEXTS):
            return False
        if not message.reply_to_message:
            return False
        return message.reply_to_message.message_id in FORWARD_MAP


admin_reply_filter = _AdminReplyFilter()


class _AdminGroupReplyFilter(filters.MessageFilter):
    """ادمینی که در گروه پیام روی پیام یک کاربر ریپلای زده است"""

    def filter(self, message):
        if message.text and message.text.startswith('/'):
            return False
        target = message.reply_to_message
        if not target:
            return False
        if not is_admin(message.from_user.id):
            return False
        _prune_group_messages()
        if target.message_id in GROUP_MSG_MAP:
            return True
        author = target.from_user
        return bool(author and not author.is_bot and author.id != message.from_user.id)


admin_group_reply_filter = _AdminGroupReplyFilter()


async def user_group_reply(update, context):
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
        body = esc(message.text) if message.text else '📎 (عکس یا فایل بدون متن)'
        text = (
            '💬 پیام جدید از گروه\n'
            f'{header}\n'
            f'🆔 <code>{user.id}</code>\n'
            '——————————\n'
            f'{body}'
        )
        sent = await send_to_admins(context.bot, text, reply_markup=ban_keyboard(user.id))
        for admin_chat_id, msg_id in sent:
            _remember_forward(admin_chat_id, msg_id, user.id, message.message_id)
            if not message.text:
                try:
                    copied = await context.bot.copy_message(
                        chat_id=admin_chat_id, from_chat_id=message.chat_id,
                        message_id=message.message_id,
                        reply_parameters=ReplyParameters(message_id=msg_id),
                    )
                    _remember_forward(admin_chat_id, copied.message_id, user.id, message.message_id)
                except Exception as exc:
                    logger.warning('کپی پیام کاربر برای ادمین ناموفق بود: %s', exc)
        if sent:
            await message.reply_text('✅ پیام شما ارسال شد.')
        else:
            await message.reply_text('⚠️ در ارسال پیام مشکلی پیش آمد.')
    except Exception as exc:
        logger.warning('ارسال پیام کاربر به ادمین‌ها ناموفق بود: %s', exc)
        await message.reply_text('⚠️ در ارسال پیام به مدیریت مشکلی پیش آمد.')


async def admin_group_reply(update, context):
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
        sent = await context.bot.copy_message(
            chat_id=group_id, from_chat_id=message.chat_id, message_id=message.message_id,
            reply_parameters=ReplyParameters(message_id=info['user_msg_id']),
            reply_markup=ban_keyboard(info['user_id']),
        )
        remember_group_message(sent.message_id, info['user_id'])
        try:
            await context.bot.copy_message(
                chat_id=info['user_id'], from_chat_id=message.chat_id,
                message_id=message.message_id,
            )
            await message.reply_text('✅ پیام شما ارسال شد و خصوصی هم برای کاربر رفت.')
        except Exception as exc:
            logger.warning('ارسال خصوصی پاسخ به کاربر ناموفق بود: %s', exc)
            await message.reply_text('✅ پاسخ در گروه ثبت شد؛ ولی ارسال خصوصی به کاربر ناموفق بود (شاید ربات را استارت نکرده است).')
    except Exception as exc:
        logger.warning('ارسال پاسخ ادمین به گروه ناموفق بود: %s', exc)
        await message.reply_text('⚠️ در ارسال پیام مشکلی پیش آمد.')


async def admin_reply_in_group(update, context):
    """ریپلای ادمین روی پیام کاربر در گروه پیام → کپی همان پیام، خصوصی برای کاربر"""
    message = update.message
    target = message.reply_to_message
    info = GROUP_MSG_MAP.get(target.message_id)
    if info:
        user_id = info['user_id']
        user_msg_id = info.get('user_msg_id')
    else:
        author = target.from_user
        if not author or author.is_bot or author.id == message.from_user.id:
            return
        user_id = author.id
        user_msg_id = None
    try:
        if user_msg_id:
            try:
                await context.bot.copy_message(
                    chat_id=user_id, from_chat_id=message.chat_id,
                    message_id=message.message_id,
                    reply_parameters=ReplyParameters(message_id=user_msg_id),
                )
            except Exception as exc:
                logger.warning('ارسال پاسخ به‌صورت ریپلای ناموفق بود: %s', exc)
                await context.bot.copy_message(
                    chat_id=user_id, from_chat_id=message.chat_id,
                    message_id=message.message_id)
        else:
            await context.bot.copy_message(
                chat_id=user_id, from_chat_id=message.chat_id,
                message_id=message.message_id)
        await message.reply_text('✅ پاسخ برای کاربر خصوصی ارسال شد.')
    except Exception as exc:
        logger.warning('ارسال پاسخ ادمین به کاربر ناموفق بود: %s', exc)
        await message.reply_text('⚠️ در ارسال پاسخ به کاربر مشکلی پیش آمد؛ شاید کاربر ربات را استارت نکرده است.')


def register(application: Application):
    application.add_handler(
        MessageHandler(filters.ChatType.GROUPS & group_announce_filter, user_group_reply),
        group=2,
    )
    application.add_handler(
        MessageHandler(filters.ChatType.GROUPS & admin_group_reply_filter, admin_reply_in_group),
        group=2,
    )
    application.add_handler(
        MessageHandler(filters.ChatType.PRIVATE & admin_reply_filter, admin_group_reply),
        group=2,
    )
