"""ثبت‌نام: دوره‌ها با سؤال‌های جدا، جریان چندمرحله‌ای در چت خصوصی و ارسال نهایی به کانال ثبت‌نام"""

import time

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import Application, CallbackQueryHandler, MessageHandler, filters

from data.storage import get_course, enabled_courses, settings
from handlers.utils import (
    KEYBOARD_TEXTS,
    ban_keyboard,
    esc,
    format_registration,
    is_banned,
    now_str,
    send_to_admins,
    user_limiter,
)
from logs.logger_config import logger

SESSION_TTL = 15 * 60  # ثانیه؛ جلسه‌های بی‌فعالیت با این مهلت پاک می‌شوند

SESSIONS = {}  # user_id -> session (شامل course_id)

RECENT_LIMIT = 500   # سقف ثبت‌نام‌های نگه‌داری‌شده در حافظه
RECENT = []          # ثبت‌نام‌های اخیر؛ فقط در حافظه و کانال ثبت‌نام (نه روی دیسک)


def cleanup_expired():
    """حذف جلسه‌های ثبت‌نام منقضی‌شده"""
    limit = time.time() - SESSION_TTL
    for uid in [u for u, s in SESSIONS.items() if s['ts'] < limit]:
        del SESSIONS[uid]


def clear_all_sessions():
    """پاک‌کردن همه جلسه‌ها (بعد از تغییر سؤال‌ها توسط ادمین)"""
    SESSIONS.clear()


def remember(record):
    """نگه‌داشتن ثبت‌نام در حافظه برای نمایش در پنل (بدون ذخیره روی دیسک)"""
    RECENT[:] = [r for r in RECENT if r.get('user_id') != record.get('user_id')]
    RECENT.append(record)
    if len(RECENT) > RECENT_LIMIT:
        del RECENT[:len(RECENT) - RECENT_LIMIT]


def recent_records():
    return list(RECENT)


def forget(user_id):
    """حذف یک ثبت‌نام از حافظه"""
    RECENT[:] = [r for r in RECENT if r.get('user_id') != user_id]


def clear_recent():
    RECENT.clear()


def _course_questions(session):
    course = get_course(session.get('course_id'))
    return course.get('questions', []) if course else []


def _course_title(course_id):
    course = get_course(course_id)
    return (course or {}).get('title', '')


def _question_screen(session):
    questions = _course_questions(session)
    index = session['index']
    total = len(questions)
    title = _course_title(session.get('course_id'))
    head = f'📋 {esc(title)} — سؤال {index + 1} از {total}' if title else f'📋 ثبت‌نام — سؤال {index + 1} از {total}'
    answer = session['answers'][index] if index < len(session['answers']) else None
    text = (
        f'{head}\n'
        '——————————\n'
        f'❓ {esc(questions[index])}\n'
        '——————————\n'
        '✍️ پاسخ شما: '
    )
    if answer:
        text += f'\n{esc(answer)}\n'
    else:
        text += '— (هنوز پاسخ نداده‌اید)\n'
    text += '\nلطفاً متن پاسخ را در همین چت ارسال کنید.\n(برای ویرایش پاسخ، فقط متن جدید را بفرستید)'
    rows = []
    nav = []
    if index > 0:
        nav.append(InlineKeyboardButton('⬅️ قبلی', callback_data='reg:prev'))
    if index < total - 1:
        nav.append(InlineKeyboardButton('بعدی ➡️', callback_data='reg:next'))
    if nav:
        rows.append(nav)
    rows.append([InlineKeyboardButton('📝 خلاصه و ثبت نهایی', callback_data='reg:sum')])
    rows.append([InlineKeyboardButton('❌ لغو', callback_data='reg:cancel')])
    return text, InlineKeyboardMarkup(rows)


def _summary_screen(session):
    questions = _course_questions(session)
    title = _course_title(session.get('course_id'))
    lines = ['📋 خلاصه پاسخ‌های شما']
    if title:
        lines.append(f'🎓 دوره: {esc(title)}')
    lines.append('——————————')
    for i, q in enumerate(questions):
        answer = session['answers'][i] if i < len(session['answers']) else None
        lines.append(f'{i + 1}) {esc(q)}')
        lines.append(f'   ✍️ {esc(answer) if answer else "— (بی‌پاسخ)"}')
    lines.append('——————————')
    lines.append('پس از تأیید، ثبت‌نام شما نهایی و به کانال ثبت‌نام ارسال می‌شود.')
    rows = InlineKeyboardMarkup([
        [InlineKeyboardButton('✅ تأیید و ثبت نهایی', callback_data='reg:ok'),
         InlineKeyboardButton('✏️ ویرایش پاسخ‌ها', callback_data='reg:edit')],
        [InlineKeyboardButton('❌ لغو', callback_data='reg:cancel')],
    ])
    return '\n'.join(lines), rows


async def _show_screen(bot, user_id, session):
    """نمایش صفحه جاری؛ اول تلاش برای ویرایش پیام قبلی، بعد پیام جدید"""
    if session['stage'] == 'sum':
        text, rows = _summary_screen(session)
    else:
        text, rows = _question_screen(session)
    msg_id = session.get('msg_id')
    if msg_id:
        try:
            await bot.edit_message_text(text, chat_id=user_id, message_id=msg_id, reply_markup=rows)
            return
        except Exception:
            pass
    msg = await bot.send_message(user_id, text, reply_markup=rows)
    session['msg_id'] = msg.message_id


def _new_session(course_id):
    """جلسهٔ جدید برای یک دوره"""
    return {
        'stage': 'q',
        'course_id': str(course_id),
        'index': 0,
        'answers': [None] * len(_course_questions({'course_id': course_id})),
        'msg_id': None,
        'ts': time.time(),
    }


def _course_picker_rows():
    """دکمه‌های انتخاب دوره (فقط دوره‌های فعال)"""
    rows = []
    for course in enabled_courses():
        rows.append([InlineKeyboardButton(
            f'🎓 {course.get("title", "دوره")}', callback_data=f"reg:course:{course.get('id')}")])
    return InlineKeyboardMarkup(rows) if rows else None


async def _begin_session(context, user_id, course_id):
    """ساخت جلسه و نمایش اولین سؤال؛ اگر ارسال ناموفق بود جلسه پاک و False برمی‌گردد"""
    session = _new_session(course_id)
    SESSIONS[user_id] = session
    try:
        await _show_screen(context.bot, user_id, session)
        return True
    except Exception:
        SESSIONS.pop(user_id, None)
        return False


async def _start_session(query, context):
    """شروع ثبت‌نام از دکمهٔ پیام اطلاعیه (دورهٔ همان اطلاعیه)"""
    user_id = query.from_user.id
    if is_banned(user_id):
        await query.answer('⛔️ دسترسی شما به ربات مسدود شده است.', show_alert=True)
        return
    if not settings.data.get('register_button_enabled', True):
        await query.answer('⚠️ ثبت‌نام غیرفعال است.', show_alert=True)
        return
    announce = settings.data.get('announce') or {}
    course = get_course(announce.get('course_id'))
    if not course or not course.get('enabled', True):
        enabled = enabled_courses()
        if len(enabled) == 1:
            course = enabled[0]
        else:
            # اطلاعیه منقضی است؛ فهرست دوره‌ها خصوصی فرستاده می‌شود
            try:
                await context.bot.send_message(
                    user_id, '🎓 دورهٔ موردنظر را انتخاب کنید:', reply_markup=_course_picker_rows())
                await query.answer('📖 فهرست دوره‌ها در پیام خصوصی ارسال شد.', show_alert=True)
            except Exception:
                await query.answer('⚠️ ابتدا ربات را استارت کنید.', show_alert=True)
            return
    if not course.get('questions'):
        await query.answer('⚠️ هنوز سؤالی برای این دوره تعریف نشده است.', show_alert=True)
        return
    session = SESSIONS.get(user_id)
    if session:
        try:
            await _show_screen(context.bot, user_id, session)
            await query.answer('ادامه ثبت‌نام شما فعال است؛ به پیام خصوصی ربات مراجعه کنید.', show_alert=True)
        except Exception:
            await query.answer('⚠️ ابتدا ربات را استارت کنید.', show_alert=True)
        return
    if await _begin_session(context, user_id, course.get('id')):
        await query.answer('📖 فرم ثبت‌نام در پیام خصوصی برای شما ارسال شد.', show_alert=True)
    else:
        await query.answer('⚠️ ابتدا ربات را استارت کنید و دوباره تلاش کنید.', show_alert=True)


async def start_registration_private(update, context):
    """شروع ثبت‌نام از کیبورد خصوصی؛ با چند دوره فعال، فهرست انتخاب دوره می‌آید"""
    message = update.effective_message
    user_id = update.effective_user.id
    if is_banned(user_id):
        await message.reply_text('⛔️ دسترسی شما به ربات مسدود شده است.')
        return
    if not settings.data.get('register_button_enabled', True):
        await message.reply_text('⚠️ ثبت‌نام در حال حاضر غیرفعال است.')
        return
    session = SESSIONS.get(user_id)
    if session:
        await _show_screen(context.bot, user_id, session)
        await message.reply_text('فرم فعال شما نمایش داده شد؛ ادامه بدهید.')
        return
    enabled = enabled_courses()
    if not enabled:
        await message.reply_text('⚠️ فعلاً دوره‌ای برای ثبت‌نام باز نیست.')
        return
    if len(enabled) == 1:
        course = enabled[0]
        if not course.get('questions'):
            await message.reply_text('⚠️ هنوز سؤالی برای این دوره تعریف نشده است.')
            return
        if await _begin_session(context, user_id, course.get('id')):
            await message.reply_text('📖 فرم ثبت‌نام برای شما ارسال شد.')
        else:
            await message.reply_text('⚠️ در ارسال فرم مشکلی پیش آمد؛ دوباره تلاش کنید.')
        return
    await message.reply_text('🎓 دورهٔ موردنظر را انتخاب کنید:', reply_markup=_course_picker_rows())


async def _finalize(query, context, session):
    """ثبت نهایی پاسخ‌ها و ارسال آن به کانال ثبت‌نام"""
    user = query.from_user
    questions = _course_questions(session)
    record = {
        'user_id': user.id,
        'first_name': user.first_name or '',
        'username': user.username or '',
        'course': _course_title(session.get('course_id')),
        'questions': list(questions),
        'answers': [a or '' for a in session['answers']],
        'submitted_at': now_str(),
    }
    SESSIONS.pop(user.id, None)
    remember(record)
    try:
        await query.edit_message_text('✅ ثبت‌نام شما با موفقیت نهایی شد. ممنون از همکاری شما!')
    except Exception:
        pass

    text = format_registration(record)
    channel_id = settings.data.get('registration_channel_id')
    posted = False
    if channel_id:
        try:
            await context.bot.send_message(channel_id, text, reply_markup=ban_keyboard(user.id))
            posted = True
        except Exception as exc:
            logger.warning('ارسال ثبت‌نام به کانال ثبت‌نام ناموفق بود: %s', exc)
    if not posted:
        # کانال تنظیم یا در دسترس نیست؛ برای اینکه چیزی گم نشود، به ادمین‌ها می‌رود
        try:
            await send_to_admins(
                context.bot,
                '⚠️ کانال ثبت‌نام تنظیم یا در دسترس نیست؛ این ثبت‌نام فقط به‌صورت خصوصی رسید.\n\n'
                + text,
                reply_markup=ban_keyboard(user.id),
            )
        except Exception as exc:
            logger.warning('ارسال ثبت‌نام به ادمین‌ها ناموفق بود: %s', exc)


async def reg_callback(update: Update, context):
    """دکمه‌های جریان ثبت‌نام (شروع، انتخاب دوره، قبلی، بعدی، خلاصه، تأیید، لغو)"""
    query = update.callback_query
    data = query.data
    user_id = query.from_user.id

    if data == 'reg:start':
        await _start_session(query, context)
        return

    if data.startswith('reg:course:'):
        course_id = data.split(':', 2)[2]
        if is_banned(user_id):
            await query.answer('⛔️ دسترسی شما به ربات مسدود شده است.', show_alert=True)
            return
        course = get_course(course_id)
        if not course or not course.get('enabled', True):
            await query.answer('⚠️ این دوره دیگر فعال نیست.', show_alert=True)
            return
        if not course.get('questions'):
            await query.answer('⚠️ هنوز سؤالی برای این دوره تعریف نشده است.', show_alert=True)
            return
        session = SESSIONS.get(user_id)
        if session:
            if str(session.get('course_id')) == str(course_id):
                await _show_screen(context.bot, user_id, session)
                await query.answer('فرم فعال شما نمایش داده شد.', show_alert=True)
                return
            await query.answer('اول فرم فعال خود را کامل یا لغو کنید (/cancel).', show_alert=True)
            return
        if await _begin_session(context, user_id, course_id):
            await query.answer(f'📖 فرم «{course.get("title", "دوره")}" ارسال شد.', show_alert=True)
        else:
            await query.answer('⚠️ ابتدا ربات را استارت کنید و دوباره تلاش کنید.', show_alert=True)
        return

    if is_banned(user_id):
        await query.answer('⛔️ دسترسی شما به ربات مسدود شده است.', show_alert=True)
        return

    session = SESSIONS.get(user_id)
    if not session:
        await query.answer('جلسه ثبت‌نامی فعال نیست؛ از دکمه ثبت‌نام شروع کنید.', show_alert=True)
        return

    if not get_course(session.get('course_id')):
        SESSIONS.pop(user_id, None)
        await query.answer('این دوره حذف شده است؛ دوباره ثبت‌نام را شروع کنید.', show_alert=True)
        return

    session['ts'] = time.time()
    total = len(_course_questions(session))

    if data == 'reg:prev':
        if session['stage'] == 'sum':
            session['stage'] = 'q'
            session['index'] = max(0, total - 1)
        else:
            session['index'] = max(0, session['index'] - 1)
        await _show_screen(context.bot, user_id, session)
        await query.answer()
    elif data == 'reg:next':
        if session['stage'] == 'sum':
            await query.answer()
            return
        if session['index'] < total - 1:
            session['index'] += 1
        await _show_screen(context.bot, user_id, session)
        await query.answer()
    elif data == 'reg:sum':
        if session['stage'] != 'sum':
            unanswered = [i + 1 for i, a in enumerate(session['answers']) if not a]
            if unanswered:
                await query.answer('اول به سؤال‌های ' + '، '.join(map(str, unanswered)) + ' پاسخ دهید.', show_alert=True)
                return
        session['stage'] = 'sum'
        await _show_screen(context.bot, user_id, session)
        await query.answer()
    elif data == 'reg:edit':
        session['stage'] = 'q'
        session['index'] = 0
        await _show_screen(context.bot, user_id, session)
        await query.answer()
    elif data == 'reg:ok':
        if session['stage'] != 'sum':
            await query.answer('اول پاسخ‌ها را کامل کنید.', show_alert=True)
            return
        await _finalize(query, context, session)
    elif data == 'reg:cancel':
        SESSIONS.pop(user_id, None)
        await query.answer('ثبت‌نام لغو شد.', show_alert=True)
        try:
            await query.edit_message_text('❌ ثبت‌نام لغو شد. برای شروع دوباره، دکمه ثبت‌نام را بزنید.')
        except Exception:
            pass
    else:
        await query.answer()


class _RegTextFilter(filters.MessageFilter):
    """کاربری که در مرحله سؤالِ جلسه ثبت‌نام است"""

    def filter(self, message):
        if not message.text or message.text.startswith('/'):
            return False
        if message.text in KEYBOARD_TEXTS:
            return False
        session = SESSIONS.get(message.from_user.id)
        return bool(session and session['stage'] == 'q')


reg_text_filter = _RegTextFilter()


async def reg_text_handler(update, context):
    """ذخیره پاسخ کاربر به سؤال جاری و رفتن به سؤال بعدی یا خلاصه"""
    message = update.message
    user_id = message.from_user.id
    if is_banned(user_id):
        SESSIONS.pop(user_id, None)
        await message.reply_text('⛔️ دسترسی شما به ربات مسدود شده است.')
        return
    session = SESSIONS.get(user_id)
    if not session or session['stage'] != 'q':
        return
    if not user_limiter.check(user_id):
        await message.reply_text('⚠️ پیام‌های زیادی فرستاده‌اید؛ کمی بعد دوباره تلاش کنید.')
        return
    session['answers'][session['index']] = message.text.strip()
    session['ts'] = time.time()
    questions = _course_questions(session)
    if session['index'] < len(questions) - 1:
        session['index'] += 1
        await message.reply_text('✅ پاسخ ذخیره شد؛ سؤال بعدی:')
        await _show_screen(context.bot, user_id, session)
    else:
        session['stage'] = 'sum'
        await message.reply_text('✅ پاسخ ذخیره شد.')
        await _show_screen(context.bot, user_id, session)


def register(application: Application):
    application.add_handler(CallbackQueryHandler(reg_callback, pattern=r'^reg:'), group=1)
    application.add_handler(
        MessageHandler(filters.ChatType.PRIVATE & reg_text_filter, reg_text_handler),
        group=2,
    )
