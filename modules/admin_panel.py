import time

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ChatMemberStatus, ChatType
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, MessageHandler, filters

from data.storage import (
    DEFAULT_BUTTON_TEXTS,
    add_course,
    button_text,
    enabled_courses,
    get_course,
    q_options,
    q_text,
    settings,
)
from handlers.config import ADMIN_IDS, is_admin
from handlers.utils import ban_keyboard, esc, format_registration, set_banned, toggle_banned
from handlers.utils import is_keyboard_text
from logs.logger_config import logger
from modules import group_reply, registration

PENDING_TTL = 5 * 60

PENDING = {}

CANCEL_ROWS = InlineKeyboardMarkup([[InlineKeyboardButton('🔙 لغو', callback_data='adm:cancel')]])

BUTTON_FIELDS = (
    ('continue', 'ادامه ثبت‌نام'),
    ('course_info', 'اطلاعات دوره'),
    ('cancel', 'لغو'),
    ('prev', 'قبلی'),
    ('next', 'بعدی'),
    ('summary', 'خلاصه و ثبت نهایی'),
    ('confirm', 'تأیید و ثبت نهایی'),
    ('edit_answers', 'ویرایش پاسخ‌ها'),
    ('register', 'ثبت‌نام (انتخاب دوره)'),
    ('register_course', 'ثبت‌نام در این دوره'),
    ('back_to_course', 'بازگشت به دوره'),
    ('back_to_form', 'بازگشت به فرم'),
    ('course_list', 'فهرست دوره‌ها'),
    ('course_list_full', 'فهرست دوره‌ها (اطلاعات دوره)'),
    ('announce_register', 'ثبت‌نام در اطلاعیه'),
    ('announce_message', 'پیام در اطلاعیه'),
    ('ban_user', 'مسدود کردن کاربر'),
    ('unban_user', 'رفع مسدودی کاربر'),
    ('msg_cancel', 'لغو در پیام ناشناس'),
    ('key_register', 'دکمهٔ ثبت‌نام (کیبورد)'),
    ('key_message', 'دکمهٔ پیام ناشناس (کیبورد)'),
    ('key_help', 'دکمهٔ راهنما (کیبورد)'),
    ('key_admin_panel', 'دکمهٔ پنل مدیریت (کیبورد)'),
)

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
    announce = settings.data.get('announce') or {}
    announce_course = get_course(announce.get('course_id'))
    courses = list(settings.data.get('courses', []))
    enabled_count = 0
    for c in courses:
        if c.get('enabled', True):
            enabled_count = enabled_count + 1
    for c in courses:
        if not c.get('enabled', True):
            pass
    return (
        '🛠 پنل مدیریت\n'
        '——————————\n'
        f'👥 گروه پیام: {_chat_label(settings.data.get("message_group_id"))}\n'
        f'📣 کانال ثبت‌نام: {_chat_label(settings.data.get("registration_channel_id"))}\n'
        f'📢 کانال اطلاعیه: {_chat_label(settings.data.get("announce_channel_id"))}\n'
        f'🎓 دوره‌ها: {len(courses)} (فعال: {enabled_count})\n'
        f'📢 اطلاعیهٔ فعال: {esc(announce_course.get("title")) if announce_course else "ندارد"}\n'
        f'📥 ثبت‌نام‌های اخیر (حافظه): {len(registration.recent_records())}\n'
        f'🚫 مسدودها: {len(settings.data.get("banned_users", []))}'
    )


def _menu_rows():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton('📥 ثبت‌نام‌های اخیر', callback_data='adm:r'),
         InlineKeyboardButton('🎓 دوره‌ها', callback_data='adm:c')],
        [InlineKeyboardButton('👥 تنظیم گروه پیام', callback_data='adm:set:msg'),
         InlineKeyboardButton('📣 تنظیم کانال ثبت‌نام', callback_data='adm:set:reg')],
        [InlineKeyboardButton('📢 تنظیم کانال اطلاعیه', callback_data='adm:set:ann'),
         InlineKeyboardButton('📢 ارسال اطلاعیه', callback_data='adm:ann')],
        [
            InlineKeyboardButton(
                _toggle_label('message_button_enabled', '💬 دکمهٔ پیام: فعال', '💬 دکمهٔ پیام: خاموش'),
                callback_data='adm:tgl:msg',
            ),
            InlineKeyboardButton(
                _toggle_label('register_button_enabled', '📝 دکمهٔ ثبت‌نام: فعال', '📝 دکمهٔ ثبت‌نام: خاموش'),
                callback_data='adm:tgl:reg',
            ),
        ],
        [InlineKeyboardButton('🚫 کاربران مسدود', callback_data='adm:ban')],
        [InlineKeyboardButton('🔤 متن دکمه‌ها', callback_data='adm:btns')],
        [InlineKeyboardButton('🔄 به‌روزرسانی', callback_data='adm:menu')],
    ])


async def send_menu(update, context):
    await context.bot.send_message(update.effective_chat.id, _menu_text(), reply_markup=_menu_rows())


def _button_texts_text():
    lines = ['🔤 متن دکمه‌ها', '——————————']
    for key, label in BUTTON_FIELDS:
        lines.append(f'• {label}: {esc(button_text(key))}')
    lines.append('——————————')
    lines.append('روی هر دکمه بزنید و متن جدید را بفرستید. برای برگشت به پیش‌فرض، «پیش‌فرض» را بفرستید.')
    return '\n'.join(lines)


def _button_texts_rows():
    rows = []
    for key, label in BUTTON_FIELDS:
        rows.append([InlineKeyboardButton(f'✏️ {label}', callback_data=f'adm:btn:{key}')])
    rows.append([InlineKeyboardButton('🔙 منوی اصلی', callback_data='adm:menu')])
    return InlineKeyboardMarkup(rows)


def _courses_text():
    courses = settings.data.get('courses', [])
    if not courses:
        return ('🎓 دوره‌ها\n——————————\n'
                'هیچ دوره‌ای تعریف نشده است. با «افزودن دوره» اولین دوره را بسازید؛ هر دوره سؤال‌های خودش را دارد.')
    lines = ['🎓 دوره‌ها', '——————————']
    for c in courses:
        state = 'فعال' if c.get('enabled', True) else 'خاموش'
        lines.append(f"• {esc(c.get('title', 'دوره'))} | {len(c.get('questions', []))} سؤال | {state}")
    lines.append('——————————')
    lines.append('روی هر دوره بزنید تا مدیریت شود.')
    return '\n'.join(lines)


def _courses_rows():
    rows = []
    for c in settings.data.get('courses', []):
        state = 'فعال' if c.get('enabled', True) else 'خاموش'
        rows.append([InlineKeyboardButton(
            f"🎓 {c.get('title', 'دوره')} ({state})", callback_data=f"adm:c:v:{c.get('id')}")])
    rows.append([InlineKeyboardButton('➕ افزودن دوره', callback_data='adm:c:add')])
    rows.append([InlineKeyboardButton('🔙 منوی اصلی', callback_data='adm:menu')])
    return InlineKeyboardMarkup(rows)


def _course_view(course):
    if not course:
        return None, None
    state = 'فعال' if course.get('enabled', True) else 'خاموش'
    cid = course.get('id')
    info_state = 'تنظیم شده' if course.get('info_text') else 'تنظیم نشده'
    completion_state = 'تنظیم شده' if course.get('completion_message') else 'تنظیم نشده'
    text = (
        f"🎓 {esc(course.get('title', 'دوره'))}\n"
        '——————————\n'
        f'وضعیت: {state}\n'
        f"سؤال‌ها: {len(course.get('questions', []))}\n"
        f'اطلاعات دوره: {info_state}\n'
        f'پیام پس از ثبت‌نام: {completion_state}\n'
        '——————————\n'
        'از این بخش می‌توانید فرم و پیام‌های دوره را مدیریت کنید.'
    )
    rows = InlineKeyboardMarkup([
        [InlineKeyboardButton('❓ سؤال‌های دوره', callback_data=f'adm:q:{cid}')],
        [InlineKeyboardButton('📝 تنظیم اطلاعات دوره', callback_data=f'adm:c:info:{cid}')],
        [InlineKeyboardButton('💌 پیام پس از ثبت‌نام', callback_data=f'adm:c:after:{cid}')],
        [InlineKeyboardButton('✏️ تغییر عنوان', callback_data=f'adm:c:title:{cid}')],
        [InlineKeyboardButton('⬆️ فعال/خاموش', callback_data=f'adm:c:tgl:{cid}')],
        [InlineKeyboardButton('🗑 حذف دوره', callback_data=f'adm:c:del:{cid}')],
        [InlineKeyboardButton('🔙 فهرست دوره‌ها', callback_data='adm:c')],
    ])
    return text, rows


def _questions_text(course):
    if not course:
        return '⚠️ این دوره دیگر وجود ندارد.'
    questions = course.get('questions', [])
    if not questions:
        return (f"❓ سؤال‌های «{esc(course.get('title', 'دوره'))}»\n——————————\n"
                'هیچ سؤالی تعریف نشده است. با «افزودن سؤال» اولین سؤال را بسازید.')
    lines = [f"❓ سؤال‌های «{esc(course.get('title', 'دوره'))}»", '——————————']
    n = 0
    for q in questions:
        n = n + 1
        opts = q_options(q)
        if opts is not None:
            lines.append(f'{n}. {esc(q_text(q))}')
            lines.append(f'   🔘 گزینه‌ها: {esc(" | ".join(opts))}')
        else:
            lines.append(f'{n}. {esc(q_text(q))}')
    lines.append('——————————')
    lines.append('روی هر سؤال بزنید تا ویرایش/ترتیب/حذف شود.')
    return '\n'.join(lines)


def _questions_rows(course):
    if not course:
        return InlineKeyboardMarkup([[InlineKeyboardButton('🔙 منوی اصلی', callback_data='adm:menu')]])
    cid = course.get('id')
    rows = []
    i = 0
    for q in course.get('questions', []):
        label = q_text(q) if len(q_text(q)) <= 24 else q_text(q)[:24] + '…'
        rows.append([InlineKeyboardButton(f'{i + 1}. {label}', callback_data=f'adm:q:v:{cid}:{i}')])
        i = i + 1
    rows.append([InlineKeyboardButton('➕ افزودن سؤال', callback_data=f'adm:q:add:{cid}')])
    rows.append([InlineKeyboardButton('🔙 دوره', callback_data=f'adm:c:v:{cid}')])
    return InlineKeyboardMarkup(rows)


def _question_view(course, i):
    cid = course.get('id')
    questions = course.get('questions', [])
    q = questions[i]
    opts = q_options(q)
    text = (
        f"❓ سؤال {i + 1} از {len(questions)} — {esc(course.get('title', 'دوره'))}\n"
        '——————————\n'
        f'{esc(q_text(q))}'
    )
    rows = []
    if opts is not None:
        text += '\n——————————\n🔘 گزینه‌ها:\n' + '\n'.join(f'• {esc(o)}' for o in opts)
        rows.append([InlineKeyboardButton('✏️ ویرایش متن سؤال', callback_data=f'adm:q:edit:{cid}:{i}')])
        rows.append([InlineKeyboardButton('🔘 ویرایش گزینه‌ها', callback_data=f'adm:q:opts:{cid}:{i}')])
        rows.append([InlineKeyboardButton('✍️ به حالت متن آزاد', callback_data=f'adm:q:txt:{cid}:{i}')])
    else:
        text += '\n——————————\n✍️ متن آزاد (کاربر تایپ میکند)'
        rows.append([InlineKeyboardButton('✏️ ویرایش متن', callback_data=f'adm:q:edit:{cid}:{i}')])
        rows.append([InlineKeyboardButton('🔘 گزینه‌دار کردن', callback_data=f'adm:q:opts:{cid}:{i}')])
    rows.append([InlineKeyboardButton('⬆️ بالا', callback_data=f'adm:q:up:{cid}:{i}'),
                 InlineKeyboardButton('⬇️ پایین', callback_data=f'adm:q:down:{cid}:{i}')])
    rows.append([InlineKeyboardButton('🗑 حذف', callback_data=f'adm:q:del:{cid}:{i}')])
    rows.append([InlineKeyboardButton('🔙 فهرست سؤال‌ها', callback_data=f'adm:q:{cid}')])
    return text, InlineKeyboardMarkup(rows)


def _parse_question_input(text, current):
    current_opts = q_options(current)
    current_text = q_text(current) if current_opts is not None else current
    if '\n' in text or '|' in text:
        if '\n' in text:
            parts = [p.strip() for p in text.splitlines() if p.strip()]
        else:
            parts = [p.strip() for p in text.split('|') if p.strip()]
        if len(parts) >= 2:
            return {'text': parts[0], 'options': parts[1:]}
    if current_opts is not None:
        return {'text': text, 'options': current_opts}
    return text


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
    lines.append('برای رفع مسدودی، روی دکمهٔ هر کاربر بزنید.')
    return '\n'.join(lines)


def _banned_rows():
    rows = []
    for uid in settings.data.get('banned_users', []):
        rows.append([InlineKeyboardButton(f'♻️ رفع مسدودی {uid}', callback_data=f'adm:ban:un:{uid}')])
    rows.append([InlineKeyboardButton('🔙 منوی اصلی', callback_data='adm:menu')])
    return InlineKeyboardMarkup(rows)


def _forwarded_chat_id(message):
    origin = getattr(message, 'forward_origin', None)
    if origin is not None:
        for attr in ('chat', 'sender_chat'):
            chat = getattr(origin, attr, None)
            if chat is not None:
                return chat.id
    legacy = getattr(message, 'forward_from_chat', None)
    return legacy.id if legacy is not None else None


async def _apply_target(bot, chat_id, need_channel, key=None):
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
    else:
        if chat.type not in (ChatType.GROUP, ChatType.SUPERGROUP, 'group', 'supergroup'):
            raise ValueError('این چت گروه نیست؛ برای گروه پیام یک گروه انتخاب کنید.')
    if key is None:
        key = 'registration_channel_id' if need_channel else 'message_group_id'
    others = [k for k in ('message_group_id', 'registration_channel_id', 'announce_channel_id')
              if k != key]
    for other in others:
        if settings.data.get(other) and int(settings.data[other]) == int(chat_id):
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

    if data == 'adm:cancel':
        PENDING.pop(chat_id, None)
        await query.answer('لغو شد.')
        try:
            await query.edit_message_text('❌ لغو شد.')
        except Exception:
            pass
        return

    if data == 'adm:c':
        await query.edit_message_text(_courses_text(), reply_markup=_courses_rows())
        await query.answer()
        return

    if data == 'adm:btns':
        await query.edit_message_text(_button_texts_text(), reply_markup=_button_texts_rows())
        await query.answer()
        return

    if data.startswith('adm:btn:'):
        key = data[len('adm:btn:'):]
        if key not in DEFAULT_BUTTON_TEXTS:
            await query.answer('این دکمه پیدا نشد.', show_alert=True)
            return
        label = dict(BUTTON_FIELDS).get(key, key)
        PENDING[chat_id] = {'action': 'btn_text', 'key': key, 'ts': time.time()}
        await context.bot.send_message(
            chat_id,
            f'✏️ متن جدید دکمهٔ «{esc(label)}» را بفرستید.\n'
            f'متن فعلی: {esc(button_text(key))}\n\n'
            'برای برگشت به متن پیش‌فرض، «پیش‌فرض» را بفرستید.',
            reply_markup=CANCEL_ROWS,
        )
        await query.answer()
        return

    if data == 'adm:c:add':
        PENDING[chat_id] = {'action': 'c_add', 'ts': time.time()}
        await context.bot.send_message(chat_id, '➕ عنوان دورهٔ جدید را ارسال کنید.', reply_markup=CANCEL_ROWS)
        await query.answer()
        return

    if data.startswith('adm:c:v:'):
        course = get_course(parts[3])
        text, rows = _course_view(course)
        if not text:
            await query.answer('این دوره حذف شده است.', show_alert=True)
            return
        await query.edit_message_text(text, reply_markup=rows)
        await query.answer()
        return

    if data.startswith('adm:c:title:'):
        PENDING[chat_id] = {'action': 'c_title', 'course_id': parts[3], 'ts': time.time()}
        await context.bot.send_message(chat_id, '✏️ عنوان جدید دوره را ارسال کنید.', reply_markup=CANCEL_ROWS)
        await query.answer()
        return

    if data.startswith('adm:c:info:') or data.startswith('adm:c:after:'):
        course = get_course(parts[3])
        if not course:
            await query.answer('این دوره دیگر وجود ندارد.', show_alert=True)
            return
        is_info = data.startswith('adm:c:info:')
        action = 'c_info' if is_info else 'c_after'
        field = 'info_text' if is_info else 'completion_message'
        label = 'اطلاعات دوره' if is_info else 'پیام پس از ثبت‌نام'
        current = 'تنظیم شده' if course.get(field) else 'تنظیم نشده'
        PENDING[chat_id] = {'action': action, 'course_id': parts[3], 'ts': time.time()}
        await context.bot.send_message(
            chat_id,
            f'📝 متن {label} را بفرستید.\nوضعیت فعلی: {current}\n\n'
            'برای پاک کردن متن فعلی، «حذف» را بفرستید.',
            reply_markup=CANCEL_ROWS,
        )
        await query.answer()
        return

    if data.startswith('adm:c:tgl:'):
        course = get_course(parts[3])
        if not course:
            await query.answer('این دوره حذف شده است.', show_alert=True)
            return
        course['enabled'] = not course.get('enabled', True)
        settings.save()
        registration.clear_all_sessions()
        text, rows = _course_view(course)
        await query.edit_message_text(text, reply_markup=rows)
        await query.answer('وضعیت دوره تغییر کرد.')
        return

    if data.startswith('adm:c:del:'):
        course = get_course(parts[3])
        if course:
            settings.data['courses'].remove(course)
            announce = settings.data.get('announce') or {}
            if str(announce.get('course_id')) == str(course.get('id')):
                settings.data['announce'] = None
            settings.save()
            registration.clear_all_sessions()
        await query.edit_message_text(_courses_text(), reply_markup=_courses_rows())
        await query.answer('دوره حذف شد.')
        return

    if data.startswith('adm:q:v:'):
        course = get_course(parts[3])
        questions = course.get('questions', []) if course else []
        i = int(parts[4])
        if course and 0 <= i < len(questions):
            text, rows = _question_view(course, i)
            await query.edit_message_text(text, reply_markup=rows)
        await query.answer()
        return

    if data.startswith('adm:q:edit:'):
        PENDING[chat_id] = {'action': 'q_edit', 'course_id': parts[3], 'index': int(parts[4]), 'ts': time.time()}
        await context.bot.send_message(chat_id, '✏️ متن جدید سؤال را ارسال کنید.', reply_markup=CANCEL_ROWS)
        await query.answer()
        return

    if data.startswith('adm:q:up:') or data.startswith('adm:q:down:'):
        course = get_course(parts[3])
        questions = course.get('questions', []) if course else []
        i = int(parts[4])
        j = i - 1 if data.startswith('adm:q:up:') else i + 1
        if course and 0 <= i < len(questions) and 0 <= j < len(questions):
            questions[i], questions[j] = questions[j], questions[i]
            settings.save()
            registration.clear_all_sessions()
        await query.edit_message_text(_questions_text(course), reply_markup=_questions_rows(course))
        await query.answer()
        return

    if data.startswith('adm:q:del:'):
        course = get_course(parts[3])
        questions = course.get('questions', []) if course else []
        i = int(parts[4])
        if course and 0 <= i < len(questions):
            questions.pop(i)
            settings.save()
            registration.clear_all_sessions()
        await query.edit_message_text(_questions_text(course), reply_markup=_questions_rows(course))
        await query.answer('سؤال حذف شد.')
        return

    if data.startswith('adm:q:add:'):
        PENDING[chat_id] = {'action': 'q_add', 'course_id': parts[3], 'ts': time.time()}
        await context.bot.send_message(
            chat_id,
            '➕ متن سؤال جدید را ارسال کنید.\n'
            'برای سؤال گزینه‌ای، گزینه‌ها را با | جدا کنید:\n'
            'مثال: وضعیت شما؟ | دانشجو هستم | دانشجو نیستم',
            reply_markup=CANCEL_ROWS,
        )
        await query.answer()
        return

    if data.startswith('adm:q:opts:'):
        course = get_course(parts[3])
        i = int(parts[4])
        if not course or i >= len(course.get('questions', [])):
            await query.answer('این سؤال دیگر وجود ندارد.', show_alert=True)
            return
        PENDING[chat_id] = {'action': 'q_opts', 'course_id': parts[3], 'index': i, 'ts': time.time()}
        await context.bot.send_message(
            chat_id,
            '🔘 گزینه‌های سؤال را بفرستید؛ هر گزینه در یک خط، یا با | جدا کنید.\n'
            'مثال: دانشجو هستم | دانشجو نیستم',
            reply_markup=CANCEL_ROWS,
        )
        await query.answer()
        return

    if data.startswith('adm:q:txt:'):
        course = get_course(parts[3])
        i = int(parts[4])
        questions = course.get('questions', []) if course else []
        if course and 0 <= i < len(questions):
            questions[i] = q_text(questions[i])
            settings.save()
            registration.clear_all_sessions()
            text, rows = _question_view(course, i)
            await query.edit_message_text(text, reply_markup=rows)
            await query.answer('به حالت متن آزاد برگشت.')
        else:
            await query.answer('این سؤال دیگر وجود ندارد.', show_alert=True)
        return

    if data.startswith('adm:q:'):
        course = get_course(data[len('adm:q:'):])
        if not course:
            await query.answer('این دوره حذف شده است.', show_alert=True)
            return
        await query.edit_message_text(_questions_text(course), reply_markup=_questions_rows(course))
        await query.answer()
        return

    if data == 'adm:set:msg':
        PENDING[chat_id] = {'action': 'set_msg', 'ts': time.time()}
        await context.bot.send_message(
            chat_id,
            '👥 تنظیم گروه پیام:\n'
            '• در خود گروه دستور /setgroup را بفرستید، یا\n'
            '• آیدی عددی گروه (منفی، مثل ‎-1001234567890) را همین‌جا بفرستید، یا\n'
            '• یک پیام از گروه را به همین چت فوروارد کنید.',
            reply_markup=CANCEL_ROWS,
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
            'برای کانال، ربات باید ادمین باشد تا ثبت‌نام‌ها را بفرستد و ویرایش ممکن باشد.',
            reply_markup=CANCEL_ROWS,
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
            'ربات باید ادمین این کانال باشد تا پیام اطلاعیه را بفرستد.',
            reply_markup=CANCEL_ROWS,
        )
        await query.answer()
        return

    if data == 'adm:ann':
        enabled = enabled_courses()
        if not enabled:
            await query.answer('اول یک دوره بسازید و فعال کنید.', show_alert=True)
            return
        if len(enabled) == 1:
            course = enabled[0]
            try:
                await group_reply.send_announce(context.bot, course.get('id'))
                await context.bot.send_message(
                    chat_id, f"📢 اطلاعیه «{course.get('title', 'دوره')}» در کانال اطلاعیه ارسال شد.")
            except Exception as exc:
                logger.warning('ارسال اطلاعیه ناموفق بود: %s', exc)
                await context.bot.send_message(
                    chat_id,
                    '⚠️ ارسال اطلاعیه ناموفق بود؛ اول کانال اطلاعیه را تنظیم کنید و مطمئن شوید ربات ادمین آن است.',
                )
            await query.answer()
            return
        rows = [[InlineKeyboardButton(f"🎓 {c.get('title', 'دوره')}", callback_data=f"adm:ann:c:{c.get('id')}")]
                for c in enabled]
        rows.append([InlineKeyboardButton('🔙 منوی اصلی', callback_data='adm:menu')])
        await query.edit_message_text('📢 کدام دوره اطلاعیه بگیرد؟', reply_markup=InlineKeyboardMarkup(rows))
        await query.answer()
        return

    if data.startswith('adm:ann:c:'):
        course = get_course(parts[3])
        if not course:
            await query.answer('این دوره حذف شده است.', show_alert=True)
            return
        try:
            await group_reply.send_announce(context.bot, course.get('id'))
            await context.bot.send_message(
                chat_id, f"📢 اطلاعیه «{course.get('title', 'دوره')}» در کانال اطلاعیه ارسال شد.")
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
        await query.answer('وضعیت دکمهٔ پیام تغییر کرد.')
        return

    if data == 'adm:tgl:reg':
        settings.data['register_button_enabled'] = not settings.data.get('register_button_enabled', True)
        settings.save()
        await group_reply.update_announce(context.bot)
        await query.edit_message_text(_menu_text(), reply_markup=_menu_rows())
        await query.answer('وضعیت دکمهٔ ثبت‌نام تغییر کرد.')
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
        logger.warning('به‌روزرسانی دکمهٔ مسدودی ناموفق بود: %s', exc)
    await query.answer(
        '⛔️ کاربر مسدود شد.' if banned else '✅ مسدودی کاربر برداشته شد.',
        show_alert=True,
    )


async def edit_cmd(update, context):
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
    def filter(self, message):
        if not message.text or message.text.startswith('/'):
            return False
        if is_keyboard_text(message.text):
            return False
        return message.from_user is not None and is_admin(message.from_user.id) and message.from_user.id in PENDING


admin_pending_filter = _AdminPendingFilter()


async def admin_text_handler(update, context):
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

    if action == 'btn_text':
        key = pending.get('key')
        PENDING.pop(admin_id, None)
        if key not in DEFAULT_BUTTON_TEXTS:
            await context.bot.send_message(admin_id, '⚠️ این دکمه دیگر وجود ندارد.')
            return
        if text == 'پیش‌فرض':
            texts = settings.data.get('button_texts')
            if isinstance(texts, dict):
                texts.pop(key, None)
        else:
            if len(text) > 64:
                PENDING[admin_id] = pending
                await context.bot.send_message(
                    admin_id,
                    '⚠️ متن دکمه حداکثر ۶۴ نویسه باشد؛ دوباره بفرستید.',
                    reply_markup=CANCEL_ROWS,
                )
                return
            texts = settings.data.get('button_texts')
            if not isinstance(texts, dict):
                texts = {}
                settings.data['button_texts'] = texts
            texts[key] = text
        settings.save()
        await context.bot.send_message(admin_id, '✅ متن دکمه به‌روز شد.')
        await context.bot.send_message(
            admin_id, _button_texts_text(), reply_markup=_button_texts_rows())
        return

    if action == 'c_add':
        course = add_course(text)
        PENDING.pop(admin_id, None)
        await context.bot.send_message(
            admin_id, f"✅ دوره «{course.get('title')}» ساخته شد؛ حالا سؤال‌هایش را اضافه کنید.")
        text_view, rows_view = _course_view(course)
        await context.bot.send_message(admin_id, text_view, reply_markup=rows_view)
        return

    if action == 'c_title':
        course = get_course(pending.get('course_id'))
        PENDING.pop(admin_id, None)
        if course:
            course['title'] = text
            settings.save()
            await context.bot.send_message(admin_id, '✅ عنوان دوره به‌روز شد.')
            text_view, rows_view = _course_view(course)
            await context.bot.send_message(admin_id, text_view, reply_markup=rows_view)
        else:
            await context.bot.send_message(admin_id, '⚠️ این دوره دیگر وجود ندارد.')
        return

    if action in ('c_info', 'c_after'):
        course = get_course(pending.get('course_id'))
        PENDING.pop(admin_id, None)
        if not course:
            await context.bot.send_message(admin_id, '⚠️ این دوره دیگر وجود ندارد.')
            return
        field = 'info_text' if action == 'c_info' else 'completion_message'
        label = 'اطلاعات دوره' if action == 'c_info' else 'پیام پس از ثبت‌نام'
        course[field] = '' if text == 'حذف' else text
        settings.save()
        await context.bot.send_message(admin_id, f'✅ {label} به‌روز شد.')
        text_view, rows_view = _course_view(course)
        await context.bot.send_message(admin_id, text_view, reply_markup=rows_view)
        return

    if action == 'q_add':
        course = get_course(pending.get('course_id'))
        PENDING.pop(admin_id, None)
        if course:
            course.setdefault('questions', []).append(_parse_question_input(text, ''))
            settings.save()
            registration.clear_all_sessions()
            await context.bot.send_message(admin_id, '✅ سؤال اضافه شد.')
            await context.bot.send_message(admin_id, _questions_text(course), reply_markup=_questions_rows(course))
        else:
            await context.bot.send_message(admin_id, '⚠️ این دوره دیگر وجود ندارد.')
        return

    if action == 'q_opts':
        course = get_course(pending.get('course_id'))
        i = pending.get('index', -1)
        PENDING.pop(admin_id, None)
        questions = course.get('questions', []) if course else []
        if not course or not (0 <= i < len(questions)):
            await context.bot.send_message(admin_id, '⚠️ این سؤال دیگر وجود ندارد.')
            return
        if '\n' in text:
            parts = [p.strip() for p in text.splitlines() if p.strip()]
        else:
            parts = [p.strip() for p in text.split('|') if p.strip()]
        if len(parts) < 2:
            await context.bot.send_message(
                admin_id, '⚠️ حداقل دو گزینه لازم است؛ با | یا هر گزینه در یک خط بفرستید.')
            return
        questions[i] = {'text': q_text(questions[i]), 'options': parts}
        settings.save()
        registration.clear_all_sessions()
        await context.bot.send_message(admin_id, '✅ گزینه‌های سؤال ثبت شد.')
        text, rows = _question_view(course, i)
        await context.bot.send_message(admin_id, text, reply_markup=rows)
        return

    if action == 'q_edit':
        course = get_course(pending.get('course_id'))
        i = pending.get('index', -1)
        PENDING.pop(admin_id, None)
        questions = course.get('questions', []) if course else []
        if course and 0 <= i < len(questions):
            questions[i] = _parse_question_input(text, questions[i])
            settings.save()
            registration.clear_all_sessions()
            await context.bot.send_message(admin_id, '✅ متن سؤال به‌روز شد.')
        else:
            await context.bot.send_message(admin_id, '⚠️ این سؤال یا دوره دیگر وجود ندارد.')
        if course:
            await context.bot.send_message(admin_id, _questions_text(course), reply_markup=_questions_rows(course))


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
