import time

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import Application, CallbackQueryHandler, MessageHandler, filters

from data.storage import (
    button_text,
    enabled_courses,
    get_course,
    load_state_dict,
    q_options,
    q_text,
    save_state_dict,
    save_state_list,
    settings,
    state,
)
from handlers.utils import (
    ban_keyboard,
    esc,
    format_registration,
    is_banned,
    is_keyboard_text,
    now_str,
    send_to_admins,
    user_limiter,
)
from logs.logger_config import logger

SESSION_TTL = 15 * 60

SESSIONS = {}
SESSIONS.update(load_state_dict('sessions'))

RECENT_LIMIT = 500
RECENT = []
RECENT[:] = state.data.get('recent') or []


def _save_sessions():
    save_state_dict('sessions', SESSIONS)


def cleanup_expired():
    limit = time.time() - SESSION_TTL
    expired = [u for u, s in SESSIONS.items() if s['ts'] < limit]
    for uid in expired:
        del SESSIONS[uid]
    if expired:
        _save_sessions()


def clear_all_sessions():
    SESSIONS.clear()
    _save_sessions()


def remember(record):
    RECENT[:] = [r for r in RECENT if r.get('user_id') != record.get('user_id')]
    RECENT.append(record)
    if len(RECENT) > RECENT_LIMIT:
        del RECENT[:len(RECENT) - RECENT_LIMIT]
    save_state_list('recent', RECENT)


def recent_records():
    return list(RECENT)


def forget(user_id):
    RECENT[:] = [r for r in RECENT if r.get('user_id') != user_id]
    save_state_list('recent', RECENT)


def clear_recent():
    RECENT.clear()
    save_state_list('recent', RECENT)


def _course_questions(session):
    course = get_course(session.get('course_id'))
    return course.get('questions', []) if course else []


def _course_title(course_id):
    course = get_course(course_id)
    return (course or {}).get('title', '')


def _intro_screen(session):
    questions = _course_questions(session)
    title = _course_title(session.get('course_id'))
    lines = ['🎓 ثبت‌نام در دوره']
    if title:
        lines.append(f'🎓 دوره: {esc(title)}')
    lines.append('——————————')
    lines.append(f'تعداد سؤال‌ها: {len(questions)}')
    lines.append(f'برای شروع فرم ثبت‌نام، دکمهٔ «{esc(button_text("continue"))}» را بزنید.')
    rows = InlineKeyboardMarkup([
        [InlineKeyboardButton(button_text('continue'), callback_data='reg:go'),
         InlineKeyboardButton(button_text('course_info'), callback_data='reg:sinfo')],
        [InlineKeyboardButton(button_text('cancel'), callback_data='reg:cancel')],
    ])
    return '\n'.join(lines), rows


def _question_screen(session):
    questions = _course_questions(session)
    index = session['index']
    total = len(questions)
    title = _course_title(session.get('course_id'))
    head = f'📋 {esc(title)} — سؤال {index + 1} از {total}' if title else f'📋 ثبت‌نام — سؤال {index + 1} از {total}'
    question = questions[index]
    options = q_options(question)
    answer = session['answers'][index] if index < len(session['answers']) else None
    if options is not None:
        text = (
            f'{head}\n'
            '——————————\n'
            f'❓ {esc(q_text(question))}\n'
            '——————————\n'
            '✍️ پاسخ شما: '
        )
        text += f'\n{esc(answer)}\n' if answer else '\n— (انتخاب نشده)\n'
        text += '\nاز دکمه‌های زیر انتخاب کنید.'
        rows = []
        for oi, option in enumerate(options):
            rows.append([InlineKeyboardButton(f'🔘 {esc(option)}', callback_data=f'reg:ans:{index}:{oi}')])
        nav = []
        if index > 0:
            nav.append(InlineKeyboardButton(button_text('prev'), callback_data='reg:prev'))
        if index < total - 1:
            nav.append(InlineKeyboardButton(button_text('next'), callback_data='reg:next'))
        if nav:
            rows.append(nav)
        rows.append([InlineKeyboardButton(button_text('summary'), callback_data='reg:sum')])
        rows.append([InlineKeyboardButton(button_text('cancel'), callback_data='reg:cancel')])
        return text, InlineKeyboardMarkup(rows)
    text = (
        f'{head}\n'
        '——————————\n'
        f'❓ {esc(q_text(question))}\n'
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
        nav.append(InlineKeyboardButton(button_text('prev'), callback_data='reg:prev'))
    if index < total - 1:
        nav.append(InlineKeyboardButton(button_text('next'), callback_data='reg:next'))
    if nav:
        rows.append(nav)
    rows.append([InlineKeyboardButton(button_text('summary'), callback_data='reg:sum')])
    rows.append([InlineKeyboardButton(button_text('cancel'), callback_data='reg:cancel')])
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
        lines.append(f'{i + 1}) {esc(q_text(q))}')
        lines.append(f'   ✍️ {esc(answer) if answer else "— (بی‌پاسخ)"}')
    lines.append('——————————')
    lines.append('پس از تأیید، ثبت‌نام شما نهایی و به کانال ثبت‌نام ارسال می‌شود.')
    rows = InlineKeyboardMarkup([
        [InlineKeyboardButton(button_text('confirm'), callback_data='reg:ok'),
         InlineKeyboardButton(button_text('edit_answers'), callback_data='reg:edit')],
        [InlineKeyboardButton(button_text('cancel'), callback_data='reg:cancel')],
    ])
    return '\n'.join(lines), rows


async def _show_screen(bot, user_id, session):
    if session['stage'] == 'sum':
        text, rows = _summary_screen(session)
    elif session['stage'] == 'intro':
        text, rows = _intro_screen(session)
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
    _save_sessions()


def _new_session(course_id):
    return {
        'stage': 'intro',
        'course_id': str(course_id),
        'index': 0,
        'answers': [None] * len(_course_questions({'course_id': course_id})),
        'msg_id': None,
        'ts': time.time(),
    }


def _course_picker_rows():
    rows = []
    for course in enabled_courses():
        rows.append([InlineKeyboardButton(
            course.get('title', 'دوره'), callback_data=f"reg:course:{course.get('id')}")])
    return InlineKeyboardMarkup(rows) if rows else None


def _course_choice_screen(course):
    course_id = course.get('id')
    title = esc(course.get('title', 'دوره'))
    text = f'🎓 {title}\n——————————\nیکی از گزینه‌های زیر را انتخاب کنید:'
    rows = InlineKeyboardMarkup([
        [InlineKeyboardButton(button_text('register'), callback_data=f'reg:register:{course_id}')],
        [InlineKeyboardButton(button_text('course_info'), callback_data=f'reg:info:{course_id}')],
        [InlineKeyboardButton(button_text('course_list'), callback_data='reg:list')],
    ])
    return text, rows


def _course_info_screen(course, from_session=False):
    title = esc(course.get('title', 'دوره'))
    info = (course.get('info_text') or '').strip()
    text = f'ℹ️ اطلاعات دوره «{title}»\n——————————\n'
    text += esc(info) if info else 'اطلاعاتی برای این دوره ثبت نشده است.'
    course_id = course.get('id')
    if from_session:
        back_label = button_text('back_to_form')
        back_data = 'reg:back'
    else:
        back_label = button_text('back_to_course')
        back_data = f'reg:course:{course_id}'
    rows = InlineKeyboardMarkup([
        [InlineKeyboardButton(button_text('register_course'), callback_data=f'reg:register:{course_id}')],
        [InlineKeyboardButton(back_label, callback_data=back_data)],
        [InlineKeyboardButton(button_text('course_list_full'), callback_data='reg:list')],
    ])
    return text, rows


async def _begin_session(context, user_id, course_id):
    session = _new_session(course_id)
    SESSIONS[user_id] = session
    _save_sessions()
    try:
        await _show_screen(context.bot, user_id, session)
        return True
    except Exception:
        SESSIONS.pop(user_id, None)
        return False


async def _start_session(query, context):
    user_id = query.from_user.id
    if is_banned(user_id):
        await query.answer('⛔️ دسترسی شما به ربات مسدود شده است.', show_alert=True)
        return
    if not settings.data.get('register_button_enabled', True):
        await query.answer('⚠️ ثبت‌نام غیرفعال است.', show_alert=True)
        return
    enabled = enabled_courses()
    if not enabled:
        await query.answer('⚠️ فعلاً دوره‌ای برای ثبت‌نام باز نیست.', show_alert=True)
        return
    session = SESSIONS.get(user_id)
    if session:
        try:
            await _show_screen(context.bot, user_id, session)
            await query.answer('ادامه ثبت‌نام شما فعال است؛ به پیام خصوصی ربات مراجعه کنید.', show_alert=True)
        except Exception:
            await query.answer('⚠️ ابتدا ربات را استارت کنید.', show_alert=True)
        return
    try:
        await context.bot.send_message(
            user_id, '🎓 دورهٔ موردنظر را انتخاب کنید:', reply_markup=_course_picker_rows())
        await query.answer('📖 فهرست دوره‌ها در پیام خصوصی ارسال شد.', show_alert=True)
    except Exception:
        await query.answer('⚠️ ابتدا ربات را استارت کنید.', show_alert=True)


async def start_registration_private(update, context):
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
    await message.reply_text('🎓 دورهٔ موردنظر را انتخاب کنید:', reply_markup=_course_picker_rows())


async def _finalize(query, context, session):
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
    course = get_course(session.get('course_id'))
    completion_message = ((course or {}).get('completion_message') or '').strip()
    SESSIONS.pop(user.id, None)
    _save_sessions()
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
        try:
            await send_to_admins(
                context.bot,
                '⚠️ کانال ثبت‌نام تنظیم یا در دسترس نیست؛ این ثبت‌نام فقط به‌صورت خصوصی رسید.\n\n'
                + text,
                reply_markup=ban_keyboard(user.id),
            )
        except Exception as exc:
            logger.warning('ارسال ثبت‌نام به ادمین‌ها ناموفق بود: %s', exc)
    if completion_message:
        try:
            await context.bot.send_message(user.id, esc(completion_message))
        except Exception as exc:
            logger.warning('ارسال پیام پس از ثبت‌نام به کاربر ناموفق بود: %s', exc)


async def reg_callback(update: Update, context):
    query = update.callback_query
    data = query.data
    user_id = query.from_user.id

    if data == 'reg:start':
        await _start_session(query, context)
        return

    if is_banned(user_id):
        await query.answer('⛔️ دسترسی شما به ربات مسدود شده است.', show_alert=True)
        return

    if data == 'reg:list':
        rows = _course_picker_rows()
        if rows:
            await query.edit_message_text('🎓 دورهٔ موردنظر را انتخاب کنید:', reply_markup=rows)
        else:
            await query.edit_message_text('⚠️ فعلاً دوره‌ای برای ثبت‌نام باز نیست.')
        await query.answer()
        return

    if data.startswith('reg:course:'):
        course_id = data.split(':', 2)[2]
        course = get_course(course_id)
        if not course or not course.get('enabled', True):
            await query.answer('⚠️ این دوره دیگر فعال نیست.', show_alert=True)
            return
        text, rows = _course_choice_screen(course)
        await query.edit_message_text(text, reply_markup=rows)
        await query.answer()
        return

    if data.startswith('reg:info:'):
        course_id = data.split(':', 2)[2]
        course = get_course(course_id)
        if not course or not course.get('enabled', True):
            await query.answer('⚠️ این دوره دیگر فعال نیست.', show_alert=True)
            return
        text, rows = _course_info_screen(course)
        await query.edit_message_text(text, reply_markup=rows)
        await query.answer()
        return

    if data == 'reg:sinfo':
        session = SESSIONS.get(user_id)
        if not session:
            await query.answer('جلسه ثبت‌نامی فعال نیست؛ از دکمهٔ ثبت‌نام شروع کنید.', show_alert=True)
            return
        course = get_course(session.get('course_id'))
        if not course or not course.get('enabled', True):
            await query.answer('⚠️ این دوره دیگر فعال نیست.', show_alert=True)
            return
        text, rows = _course_info_screen(course, from_session=True)
        await query.edit_message_text(text, reply_markup=rows)
        await query.answer()
        return

    if data.startswith('reg:register:'):
        if not settings.data.get('register_button_enabled', True):
            await query.answer('⚠️ ثبت‌نام غیرفعال است.', show_alert=True)
            return
        course_id = data.split(':', 2)[2]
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

    session = SESSIONS.get(user_id)
    if not session:
        await query.answer('جلسه ثبت‌نامی فعال نیست؛ از دکمهٔ ثبت‌نام شروع کنید.', show_alert=True)
        return

    if not get_course(session.get('course_id')):
        SESSIONS.pop(user_id, None)
        _save_sessions()
        await query.answer('این دوره حذف شده است؛ دوباره ثبت‌نام را شروع کنید.', show_alert=True)
        return

    if data == 'reg:back':
        session['ts'] = time.time()
        await _show_screen(context.bot, user_id, session)
        await query.answer()
        return

    if data == 'reg:go':
        if session['stage'] == 'intro':
            session['stage'] = 'q'; session['index'] = 0
        session['ts'] = time.time()
        await _show_screen(context.bot, user_id, session)
        await query.answer()
        return

    if session['stage'] == 'intro' and data != 'reg:cancel':
        await query.answer(
            f'اول دکمهٔ «{button_text("continue")}» را بزنید.', show_alert=True)
        return

    if data.startswith('reg:ans:'):
        _, _, i_s, o_s = data.split(':')
        i, oi = int(i_s), int(o_s)
        questions = _course_questions(session)
        if session['stage'] != 'q' or i != session['index'] or i >= len(questions):
            await query.answer('این صفحه قدیمی است.', show_alert=True)
            return
        options = q_options(questions[i])
        if not options or oi >= len(options):
            await query.answer()
            return
        session['answers'][i] = options[oi]
        session['ts'] = time.time()
        if i < len(questions) - 1:
            session['index'] = i + 1
            await _show_screen(context.bot, user_id, session)
            await query.answer('✅ ذخیره شد؛ سؤال بعدی.')
        else:
            session['stage'] = 'sum'
            await _show_screen(context.bot, user_id, session)
            await query.answer('✅ ذخیره شد.')
        return

    session['ts'] = time.time()
    total = len(_course_questions(session))

    if data == 'reg:prev':
        if session['stage'] == 'sum':
            session['stage'] = 'q'; session['index'] = max(0, total - 1)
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
        session['stage'] = 'q'; session['index'] = 0
        await _show_screen(context.bot, user_id, session)
        await query.answer()
    elif data == 'reg:ok':
        if session['stage'] != 'sum':
            await query.answer('اول پاسخ‌ها را کامل کنید.', show_alert=True)
            return
        await _finalize(query, context, session)
    elif data == 'reg:cancel':
        SESSIONS.pop(user_id, None); _save_sessions()
        await query.answer('ثبت‌نام لغو شد.', show_alert=True)
        try:
            await query.edit_message_text('❌ ثبت‌نام لغو شد. برای شروع دوباره، دکمهٔ ثبت‌نام را بزنید.')
        except Exception:
            pass
    else:
        await query.answer()


class _RegTextFilter(filters.MessageFilter):
    def filter(self, message):
        if not message.text or message.text.startswith('/'):
            return False
        if is_keyboard_text(message.text):
            return False
        session = SESSIONS.get(message.from_user.id)
        return bool(session and session['stage'] in ('q', 'intro'))


reg_text_filter = _RegTextFilter()


async def reg_text_handler(update, context):
    message = update.message
    user_id = message.from_user.id
    if is_banned(user_id):
        SESSIONS.pop(user_id, None)
        _save_sessions()
        await message.reply_text('⛔️ دسترسی شما به ربات مسدود شده است.')
        return
    session = SESSIONS.get(user_id)
    if not session:
        return
    if session['stage'] == 'intro':
        await message.reply_text(
            f'برای شروع فرم ثبت‌نام، دکمهٔ «{esc(button_text("continue"))}» را در پیام قبلی بزنید.')
        return
    if session['stage'] != 'q':
        return
    if not user_limiter.check(user_id):
        await message.reply_text('⚠️ پیام‌های زیادی فرستاده‌اید؛ کمی بعد دوباره تلاش کنید.')
        return
    questions = _course_questions(session)
    if q_options(questions[session['index']]) is not None:
        await message.reply_text('این سؤال گزینه‌ای است؛ از دکمه‌های زیر فرم انتخاب کنید.')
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
