"""پنل ادمین: تنظیم گروه پیام و کانال ثبت‌نام، سؤال‌ها، ثبت‌نام‌های اخیر، دکمه‌ها و مسدودها"""

import time

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ChatMemberStatus, ChatType
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, MessageHandler, filters

from data.storage import settings
from handlers.config import ADMIN_IDS, is_admin
from handlers.utils import ban_keyboard, esc, format_registration, set_banned, toggle_banned
from handlers.utils import KEYBOARD_TEXTS
from logs.logger_config import logger
from modules import group_reply, registration

PENDING_TTL = 5 * 60  # ثانیه

PENDING = {}  # admin_id -> {'action': ..., 'index': ..., 'ts': ...}

ADMIN_STATUSES = {
    ChatMemberStatus.OWNER,
    ChatMemberStatus.ADMINISTRATOR,
    'creator',
    'administrator',
}


def cleanup_expired():
    limit = time.time() - PENDING_TTL
    for uid in [u for u, p in PENDING.items() if p['ts'] < limit]:
        del PENDING[uid]


def cancel(admin_id):
    PENDING.pop(admin_id, None)


def _toggle_label(key, on_text, off_text):
    return on_text if settings.data.get(key, True) else off_text


def _chat_label(chat_id):
    return 'تنظیم نشده' if not chat_id else f'<code>{chat_id}</code>'


def _menu_text():
    announce_id = settings.data.get('announce_message_id')
    questions = settings.data.get('questions', [])
    return (
        '🛠 پنل مدیریت\n'
        '——————————\n'
        f'👥 گروه پیام: {_chat_label(settings.data.get("message_group_id"))}\n'
        f'📣 کانال ثبت‌نام: {_chat_label(settings.data.get("registration_channel_id"))}\n'
        f'📢 کانال اطلاعیه: {_chat_label(settings.data.get("announce_channel_id"))}\n'
        f'📢 پیام اطلاعیه: {"ارسال نشده" if not announce_id else f"ارسال شده (آیدی {announce_id})"}\n'
        f'❓ سؤال‌های ثبت‌نام: {len(questions)}\n'
        f'📥 ثبت‌نام‌های اخیر (حافظه): {len(registration.recent_records())}\n'
        f'🚫 مسدودها: {len(settings.data.get("banned_users", []))}'
    )


def _menu_rows():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton('📥 ثبت‌نام‌های اخیر', callback_data='adm:r'),
         InlineKeyboardButton('❓ سؤال‌های ثبت‌نام', callback_data='adm:q')],
        [InlineKeyboardButton('👥 تنظیم گروه پیام', callback_data='adm:set:msg'),
         InlineKeyboardButton('📣 تنظیم کانال ثبت‌نام', callback_data='adm:set:reg')],
        [InlineKeyboardButton('📢 تنظیم کانال اطلاعیه', callback_data='adm:set:ann'),
         InlineKeyboardButton('📢 ارسال اطلاعیه', callback_data='adm:ann')],
        [
            InlineKeyboardButton(
                _toggle_label('message_button_enabled', '💬 دکمه پیام: فعال', '💬 دکمه پیام: خاموش'),
                callback_data='adm:tgl:msg',
            ),
            InlineKeyboardButton(
                _toggle_label('register_button_enabled', '📝 دکمه ثبت‌نام: فعال', '📝 دکمه ثبت‌نام: خاموش'),
                callback_data='adm:tgl:reg',
            ),
        ],
        [InlineKeyboardButton('🚫 کاربران مسدود', callback_data='adm:ban')],
        [InlineKeyboardButton('🔄 بروزرسانی', callback_data='adm:menu')],
    ])


async def send_menu(update, context):
    """ارسال منوی اصلی به‌صورت پیام جدید (برای دستور /start و /panel)"""
    await context.bot.send_message(update.effective_chat.id, _menu_text(), reply_markup=_menu_rows())


def _questions_text():
    questions = settings.data.get('questions', [])
    if not questions:
        return '❓ سؤال‌های ثبت‌نام\n——————————\nهیچ سؤالی تعریف نشده است. با دکمه «افزودن سؤال» اولین سؤال را بسازید.'
    lines = ['❓ سؤال‌های ثبت‌نام', '——————————']
    for i, q in enumerate(questions, 1):
        lines.append(f'{i}. {esc(q)}')
    lines.append('——————————')
    lines.append('روی هر سؤال بزنید تا ویرایش/ترتیب/حذف شود.')
    return '\n'.join(lines)


def _questions_rows():
    questions = settings.data.get('questions', [])
    rows = []
    for i, q in enumerate(questions):
        label = q if len(q) <= 24 else q[:24] + '…'
        rows.append([InlineKeyboardButton(f'{i + 1}. {label}', callback_data=f'adm:q:v:{i}')])
    rows.append([InlineKeyboardButton('➕ افزودن سؤال', callback_data='adm:q:add')])
    rows.append([InlineKeyboardButton('🔙 منوی اصلی', callback_data='adm:menu')])
    return InlineKeyboardMarkup(rows)


def _question_view(i):
    questions = settings.data.get('questions', [])
    text = f'❓ سؤال {i + 1} از {len(questions)}\n——————————\n{esc(questions[i])}'
    rows = InlineKeyboardMarkup([
        [InlineKeyboardButton('✏️ ویرایش متن', callback_data=f'adm:q:edit:{i}')],
        [InlineKeyboardButton('⬆️ بالا', callback_data=f'adm:q:up:{i}'),
         InlineKeyboardButton('⬇️ پایین', callback_data=f'adm:q:down:{i}')],
        [InlineKeyboardButton('🗑 حذف', callback_data=f'adm:q:del:{i}')],
        [InlineKeyboardButton('🔙 فهرست سؤال‌ها', callback_data='adm:q')],
    ])
    return text, rows


def _registrants_text():
    regs = registration.recent_records()
    if not regs:
        return (
            '📥 ثبت‌نام‌های اخیر\n'
            '——————————\n'
            'در این اجرا هنوز ثبت‌نامی ثبت نشده است.\n'
            '(ثبت‌نام‌ها به کانال ثبت‌نام می‌روند و روی دیسک ذخیره نمی‌شوند.)'
        )
    lines = [f'📥 ثبت‌نام‌های اخیر ({len(regs)})', '——————————']
    for i, r in enumerate(regs, 1):
        lines.append(f'{i}. {esc(r.get("first_name") or "کاربر")} | 🆔 <code>{r.get("user_id")}</code>')
    lines.append('——————————')
    lines.append('این فهرست فقط در حافظه است و با ری‌استارت پاک می‌شود.')
    return '\n'.join(lines)


def _registrants_rows():
    rows = []
    for r in registration.recent_records():
        name = r.get('first_name') or 'کاربر'
        rows.append([InlineKeyboardButton(
            f'👤 {name} ({r.get("user_id")})', callback_data=f'adm:r:v:{r.get("user_id")}')])
    rows.append([InlineKeyboardButton('🔙 منوی اصلی', callback_data='adm:menu')])
    return InlineKeyboardMarkup(rows)


def _banned_text():
    banned = settings.data.get('banned_users', [])
    if not banned:
        return '🚫 کاربران مسدود\n——————————\nهیچ کاربری مسدود نیست.'
    lines = [f'🚫 کاربران مسدود ({len(banned)})', '——————————']
    for i, uid in enumerate(banned, 1):
        lines.append(f'{i}. 🆔 <code>{uid}</code>')
    lines.append('——————————')
    lines.append('برای رفع مسدودی، روی دکمه هر کاربر بزنید.')
    return '\n'.join(lines)


def _banned_rows():
    rows = []
    for uid in settings.data.get('banned_users', []):
        rows.append([InlineKeyboardButton(f'♻️ رفع مسدودی {uid}', callback_data=f'adm:ban:un:{uid}')])
    rows.append([InlineKeyboardButton('🔙 منوی اصلی', callback_data='adm:menu')])
    return InlineKeyboardMarkup(rows)


def _forwarded_chat_id(message):
    """شناسه چتی که پیام از آن فوروارد شده است (اگر باشد)"""
    origin = getattr(message, 'forward_origin', None)
    if origin is not None:
        for attr in ('chat', 'sender_chat'):
            chat = getattr(origin, attr, None)
            if chat is not None:
                return chat.id
    legacy = getattr(message, 'forward_from_chat', None)
    return legacy.id if legacy is not None else None


async def _apply_target(bot, chat_id, need_channel, key=None):
    """ثبت گروه پیام، کانال ثبت‌نام یا کانال اطلاعیه با بررسی نوع چت، دسترسی ربات و جدابودن چت‌ها"""
    chat = await bot.get_chat(chat_id)
    if need_channel:
        if chat.type not in (ChatType.CHANNEL, 'channel', ChatType.GROUP, 'group',
                             ChatType.SUPERGROUP, 'supergroup'):
            raise ValueError('این چت نه کانال است نه گروه؛ برای ثبت‌نام یک کانال (یا گروه) جدا انتخاب کنید.')
        if chat.type in (ChatType.CHANNEL, 'channel'):
            member = await bot.get_chat_member(chat_id, bot.id)
            if member.status not in ADMIN_STATUSES:
                raise ValueError(
                    'ربات در این کانال ادمین نیست؛ اول ربات را با دسترسی ارسال پیام ادمین کنید.')
        if key is None:
            key = 'registration_channel_id'
            others = ['message_group_id']
    else:
        if chat.type not in (ChatType.GROUP, ChatType.SUPERGROUP, 'group', 'supergroup'):
            raise ValueError('این چت گروه نیست؛ برای گروه پیام یک گروه انتخاب کنید.')
        if key is None:
            key = 'message_group_id'
            others = ['registration_channel_id']
    if key == 'announce_channel_id':
        others = ['message_group_id', 'registration_channel_id']
    for other in others:
        if other != key and settings.data.get(other) and int(settings.data[other]) == int(chat_id):
            raise ValueError('این چت از قبل به‌عنوان چت دیگری ثبت شده است؛ چت‌ها باید جدا باشند.')
    settings.data[key] = chat_id
    settings.save()


async def admin_callback(update: Update, context):
    query = update.callback_query
    if not is_admin(query.from_user.id):
        await query.answer('⚠️ این پنل فقط برای ادمین‌ها است.', show_alert=True)
        return
    data = query.data
    parts = data.split(':')
    chat_id = query.from_user.id

    if data == 'adm:menu':
        await query.edit_message_text(_menu_text(), reply_markup=_menu_rows())
        await query.answer()
        return

    if data == 'adm:q':
        await query.edit_message_text(_questions_text(), reply_markup=_questions_rows())
        await query.answer()
        return

    if data == 'adm:q:add':
        PENDING[chat_id] = {'action': 'q_add', 'ts': time.time()}
        await context.bot.send_message(chat_id, '➕ متن سؤال جدید را ارسال کنید. (لغو: /cancel)')
        await query.answer()
        return

    if data.startswith('adm:q:v:'):
        i = int(parts[3])
        questions = settings.data.get('questions', [])
        if 0 <= i < len(questions):
            text, rows = _question_view(i)
            await query.edit_message_text(text, reply_markup=rows)
        await query.answer()
        return

    if data.startswith('adm:q:edit:'):
        i = int(parts[3])
        PENDING[chat_id] = {'action': 'q_edit', 'index': i, 'ts': time.time()}
        await context.bot.send_message(chat_id, '✏️ متن جدید سؤال را ارسال کنید. (لغو: /cancel)')
        await query.answer()
        return

    if data.startswith('adm:q:up:') or data.startswith('adm:q:down:'):
        i = int(parts[3])
        j = i - 1 if data.startswith('adm:q:up:') else i + 1
        questions = settings.data.get('questions', [])
        if 0 <= i < len(questions) and 0 <= j < len(questions):
            questions[i], questions[j] = questions[j], questions[i]
            settings.save()
            registration.clear_all_sessions()
        await query.edit_message_text(_questions_text(), reply_markup=_questions_rows())
        await query.answer()
        return

    if data.startswith('adm:q:del:'):
        i = int(parts[3])
        questions = settings.data.get('questions', [])
        if 0 <= i < len(questions):
            questions.pop(i)
            settings.save()
            registration.clear_all_sessions()
        await query.edit_message_text(_questions_text(), reply_markup=_questions_rows())
        await query.answer('سؤال حذف شد.')
        return

    if data == 'adm:set:msg':
        PENDING[chat_id] = {'action': 'set_msg', 'ts': time.time()}
        await context.bot.send_message(
            chat_id,
            '👥 تنظیم گروه پیام:\n'
            '• در خود گروه دستور /setgroup را بفرستید، یا\n'
            '• آیدی عددی گروه (منفی، مثل ‎-1001234567890) را همین‌جا بفرستید، یا\n'
            '• یک پیام از گروه را به همین چت فوروارد کنید.\n'
            '(لغو: /cancel)',
        )
        await query.answer()
        return

    if data == 'adm:set:reg':
        PENDING[chat_id] = {'action': 'set_reg', 'ts': time.time()}
        await context.bot.send_message(
            chat_id,
            '📣 تنظیم مقصد ثبت‌نام (کانال یا گروه جدا):\n'
            '• در خود کانال/گروه دستور /setgroup را بفرستید، یا\n'
            '• یک پیام از آن چت را به همین چت فوروارد کنید، یا\n'
            '• آیدی عددی آن چت (مثل ‎-1001234567890) را همین‌جا بفرستید.\n'
            'برای کانال، ربات باید ادمین باشد تا ثبت‌نام‌ها را بفرستد و ویرایش ممکن باشد.\n'
            '(لغو: /cancel)',
        )
        await query.answer()
        return

    if data == 'adm:set:ann':
        PENDING[chat_id] = {'action': 'set_ann', 'ts': time.time()}
        await context.bot.send_message(
            chat_id,
            '📢 تنظیم کانال اطلاعیه (تنها جای دکمه‌های اینلاین ثبت‌نام و پیام):\n'
            '• یک پست از آن کانال را به همین چت فوروارد کنید، یا\n'
            '• آیدی عددی آن چت (مثل ‎-1001234567890) را همین‌جا بفرستید.\n'
            'ربات باید ادمین این کانال باشد تا پیام اطلاعیه را بفرستد.\n'
            '(لغو: /cancel)',
        )
        await query.answer()
        return

    if data == 'adm:ann':
        try:
            await group_reply.send_announce(context.bot)
            await context.bot.send_message(chat_id, '📢 پیام اطلاعیه (با دکمه‌های ثبت‌نام و پیام) در کانال اطلاعیه ارسال شد.')
        except Exception as exc:
            logger.warning('ارسال اطلاعیه ناموفق بود: %s', exc)
            await context.bot.send_message(
                chat_id,
                '⚠️ ارسال اطلاعیه ناموفق بود؛ اول کانال اطلاعیه را تنظیم کنید و مطمئن شوید ربات ادمین آن است.',
            )
        await query.answer()
        return

    if data == 'adm:tgl:msg':
        settings.data['message_button_enabled'] = not settings.data.get('message_button_enabled', True)
        settings.save()
        await group_reply.update_announce(context.bot)
        await query.edit_message_text(_menu_text(), reply_markup=_menu_rows())
        await query.answer('وضعیت دکمه پیام تغییر کرد.')
        return

    if data == 'adm:tgl:reg':
        settings.data['register_button_enabled'] = not settings.data.get('register_button_enabled', True)
        settings.save()
        await group_reply.update_announce(context.bot)
        await query.edit_message_text(_menu_text(), reply_markup=_menu_rows())
        await query.answer('وضعیت دکمه ثبت‌نام تغییر کرد.')
        return

    if data == 'adm:r':
        await query.edit_message_text(_registrants_text(), reply_markup=_registrants_rows())
        await query.answer()
        return

    if data.startswith('adm:r:v:'):
        uid = int(parts[3])
        record = next((r for r in registration.recent_records() if r.get('user_id') == uid), None)
        if record:
            rows = InlineKeyboardMarkup([
                [InlineKeyboardButton('📄 خروجی متنی برای کپی', callback_data=f'adm:r:exp:{uid}')],
                [InlineKeyboardButton('🗑 حذف از فهرست', callback_data=f'adm:r:del:{uid}')],
                [InlineKeyboardButton('🔙 فهرست ثبت‌نام‌ها', callback_data='adm:r')],
            ])
            await query.edit_message_text(format_registration(record), reply_markup=rows)
        await query.answer()
        return

    if data.startswith('adm:r:exp:'):
        uid = int(parts[3])
        record = next((r for r in registration.recent_records() if r.get('user_id') == uid), None)
        if record:
            await context.bot.send_message(chat_id, '⬇️ خروجی متنی (برای کپی):\n\n' + format_registration(record))
        await query.answer()
        return

    if data.startswith('adm:r:del:'):
        uid = int(parts[3])
        registration.forget(uid)
        await query.edit_message_text(_registrants_text(), reply_markup=_registrants_rows())
        await query.answer('از فهرست حافظه حذف شد.')
        return

    if data == 'adm:ban':
        await query.edit_message_text(_banned_text(), reply_markup=_banned_rows())
        await query.answer()
        return

    if data.startswith('adm:ban:un:'):
        uid = int(parts[3])
        set_banned(uid, False)
        await query.edit_message_text(_banned_text(), reply_markup=_banned_rows())
        await query.answer('مسدودی برداشته شد.')
        return

    await query.answer()


async def ban_callback(update: Update, context):
    """دکمه اینلاین مسدودسازی زیر پیام‌های کاربر (گروه پیام و کانال ثبت‌نام)"""
    query = update.callback_query
    if not is_admin(query.from_user.id):
        await query.answer('⚠️ فقط ادمین‌ها می‌توانند کاربر را مسدود کنند.', show_alert=True)
        return
    try:
        target_id = int(query.data.split(':', 1)[1])
    except (IndexError, ValueError):
        await query.answer()
        return
    if target_id in ADMIN_IDS:
        await query.answer('⚠️ ادمین‌ها مسدود نمی‌شوند.', show_alert=True)
        return
    banned = toggle_banned(target_id)
    try:
        await query.edit_message_reply_markup(reply_markup=ban_keyboard(target_id))
    except Exception as exc:
        logger.warning('بروزرسانی دکمه مسدودی ناموفق بود: %s', exc)
    await query.answer(
        '⛔️ کاربر مسدود شد.' if banned else '✅ مسدودی کاربر برداشته شد.',
        show_alert=True,
    )


async def edit_cmd(update, context):
    """ویرایش متن پیام ربات در گروه یا کانال: ریپلای + /edit متن جدید"""
    message = update.effective_message
    if not message:
        return
    target = message.reply_to_message
    new_text = ' '.join(context.args).strip()
    if not target or not target.from_user or target.from_user.id != context.bot.id:
        await message.reply_text('✏️ روی پیامی که ربات فرستاده ریپلای کنید و بنویسید:\n<code>/edit متن جدید</code>')
        return
    if not new_text:
        await message.reply_text('⚠️ متن جدید را کنار دستور بنویسید: /edit متن جدید')
        return
    try:
        await context.bot.edit_message_text(
            new_text,
            chat_id=target.chat_id,
            message_id=target.message_id,
            reply_markup=target.reply_markup,
        )
        await message.reply_text('✅ پیام ویرایش شد.')
    except Exception as exc:
        logger.warning('ویرایش پیام ربات ناموفق بود: %s', exc)
        await message.reply_text('⚠️ ویرایش ناموفق بود؛ شاید پیام قدیمی است یا فرستنده‌اش ربات نیست.')


async def setgroup_handler(update, context):
    """تنظیم گروه پیام با دستور /setgroup در خود گروه (فقط ادمین)"""
    if not is_admin(update.effective_user.id):
        return
    chat_id = update.effective_chat.id
    channel_id = settings.data.get('registration_channel_id')
    if channel_id and int(channel_id) == chat_id:
        await update.message.reply_text('⚠️ این چت کانال ثبت‌نام است؛ گروه پیام باید چت دیگری باشد.')
        return
    settings.data['message_group_id'] = chat_id
    settings.save()
    await update.message.reply_text(
        '✅ این گروه به‌عنوان گروه پیام ثبت شد. حالا از پنل، پیام اطلاعیه را ارسال کنید.')


async def setchannel_handler(update, context):
    """تنظیم کانال ثبت‌نام با دستور /setgroup در خود کانال"""
    message = update.effective_message
    try:
        await _apply_target(context.bot, update.effective_chat.id, True)
    except ValueError as exc:
        await message.reply_text(f'⚠️ {exc}')
        return
    except Exception as exc:
        logger.warning('ثبت کانال ثبت‌نام ناموفق بود: %s', exc)
        await message.reply_text('⚠️ ثبت کانال ناموفق بود؛ مطمئن شوید ربات ادمین کانال است.')
        return
    await message.reply_text('✅ این کانال به‌عنوان کانال ثبت‌نام ثبت شد.')


class _AdminPendingFilter(filters.MessageFilter):
    """ادمینی که پنل منتظر ورودی متنی او است"""

    def filter(self, message):
        if not message.text or message.text.startswith('/'):
            return False
        if message.text in KEYBOARD_TEXTS:
            return False
        return message.from_user is not None and is_admin(message.from_user.id) and message.from_user.id in PENDING


admin_pending_filter = _AdminPendingFilter()


async def admin_text_handler(update, context):
    """دریافت ورودی متنی ادمین (افزودن/ویرایش سؤال، تنظیم گروه پیام و کانال ثبت‌نام)"""
    message = update.message
    admin_id = message.from_user.id
    pending = PENDING.get(admin_id)
    if not pending:
        return
    pending['ts'] = time.time()
    action = pending['action']
    text = message.text.strip()

    if action in ('set_msg', 'set_reg', 'set_ann'):
        need_channel = action != 'set_msg'
        chat_id = _forwarded_chat_id(message)
        if chat_id is None:
            if not text.lstrip('-').isdigit():
                await context.bot.send_message(
                    admin_id,
                    '⚠️ یا آیدی عددی چت را بفرستید یا یک پیام از آن چت را فوروارد کنید.',
                )
                return
            chat_id = int(text)
        key = {'set_msg': 'message_group_id', 'set_reg': 'registration_channel_id',
               'set_ann': 'announce_channel_id'}[action]
        try:
            await _apply_target(context.bot, chat_id, need_channel, key=key)
        except ValueError as exc:
            await context.bot.send_message(admin_id, f'⚠️ {exc}')
            return
        except Exception:
            await context.bot.send_message(
                admin_id,
                '⚠️ این چت پیدا نشد؛ مطمئن شوید ربات عضو/ادمین آن چت است و آیدی درست است.',
            )
            return
        PENDING.pop(admin_id, None)
        label = {'set_msg': 'گروه پیام', 'set_reg': 'کانال ثبت‌نام', 'set_ann': 'کانال اطلاعیه'}[action]
        await context.bot.send_message(admin_id, f'✅ {label} ثبت شد.')
        await context.bot.send_message(admin_id, _menu_text(), reply_markup=_menu_rows())
        return

    questions = settings.data.get('questions', [])

    if action == 'q_add':
        questions.append(text)
        settings.save()
        registration.clear_all_sessions()
        PENDING.pop(admin_id, None)
        await context.bot.send_message(admin_id, '✅ سؤال اضافه شد.')
        await context.bot.send_message(admin_id, _questions_text(), reply_markup=_questions_rows())
        return

    if action == 'q_edit':
        i = pending.get('index', -1)
        PENDING.pop(admin_id, None)
        if 0 <= i < len(questions):
            questions[i] = text
            settings.save()
            registration.clear_all_sessions()
            await context.bot.send_message(admin_id, '✅ متن سؤال بروزرسانی شد.')
        else:
            await context.bot.send_message(admin_id, '⚠️ این سؤال دیگر وجود ندارد.')
        await context.bot.send_message(admin_id, _questions_text(), reply_markup=_questions_rows())


def register(application: Application):
    application.add_handler(
        CommandHandler('setgroup', setgroup_handler, filters=filters.ChatType.GROUPS), group=0)
    application.add_handler(
        CommandHandler('edit', edit_cmd, filters=filters.ChatType.GROUPS), group=0)
    application.add_handler(
        MessageHandler(
            filters.UpdateType.CHANNEL_POST & filters.Regex(r'^/setgroup'),
            setchannel_handler,
        ),
        group=0,
    )
    application.add_handler(CallbackQueryHandler(admin_callback, pattern=r'^adm:'), group=1)
    application.add_handler(CallbackQueryHandler(ban_callback, pattern=r'^ban:'), group=1)
    application.add_handler(
        MessageHandler(filters.ChatType.PRIVATE & admin_pending_filter, admin_text_handler),
        group=2,
    )
