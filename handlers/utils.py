import html
import time
from collections import defaultdict
from datetime import datetime

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton, ReplyKeyboardMarkup

from data.storage import button_text, q_text, settings

KEY_REG = '📝 ثبت‌نام'
KEY_MSG = '💬 پیام ناشناس'
KEY_HELP = 'ℹ️ راهنما'
KEY_ADMIN_PANEL = '🛠 پنل مدیریت'
KEYBOARD_TEXTS = (KEY_REG, KEY_MSG, KEY_HELP, KEY_ADMIN_PANEL)


def keyboard_texts():
    return (
        button_text('key_register'),
        button_text('key_message'),
        button_text('key_help'),
        button_text('key_admin_panel'),
    )


def is_keyboard_text(text):
    return text in keyboard_texts() or text in KEYBOARD_TEXTS


def user_keyboard(show_admin=False):
    rows = []
    rows.append([KeyboardButton(button_text('key_register')), KeyboardButton(button_text('key_message'))])
    rows.append([KeyboardButton(button_text('key_help'))])
    if show_admin == True:
        rows.append([KeyboardButton(button_text('key_admin_panel'))])
    return ReplyKeyboardMarkup(rows, resize_keyboard=True)


def esc(text):
    return html.escape(str(text or ''), quote=False)


def now_str():
    return datetime.now().strftime('%Y-%m-%d %H:%M')


class RateLimiter:
    def __init__(self, max_events, per_seconds):
        self.max_events = max_events
        self.per_seconds = per_seconds
        self._hits = defaultdict(list)

    def check(self, user_id):
        now = time.monotonic()
        hits = self._hits[user_id]
        while hits and now - hits[0] > self.per_seconds:
            hits.pop(0)
        if len(hits) >= self.max_events:
            return False
        hits.append(now)
        return True


user_limiter = RateLimiter(max_events=10, per_seconds=60)


def is_banned(user_id):
    return user_id in settings.data.get('banned_users', [])


def set_banned(user_id, banned=True):
    banned_users = [uid for uid in settings.data.get('banned_users', []) if uid != user_id]
    if banned:
        banned_users.append(user_id)
    settings.data['banned_users'] = banned_users
    settings.save()


def toggle_banned(user_id):
    banned = not is_banned(user_id)
    set_banned(user_id, banned)
    return banned


def ban_keyboard(user_id):
    label = button_text('unban_user') if is_banned(user_id) else button_text('ban_user')
    return InlineKeyboardMarkup([[InlineKeyboardButton(label, callback_data=f'ban:{user_id}')]])


def user_label(first_name, username, user_id):
    name = esc(first_name) or 'کاربر'
    if username:
        return f'{name} (@{esc(username)})'
    return f'<a href="tg://user?id={user_id}">{name}</a>'


async def send_to_admins(bot, text, reply_markup=None):
    from handlers.config import ADMIN_IDS

    sent = []
    for admin_id in sorted(list(ADMIN_IDS)):
        try:
            msg = await bot.send_message(admin_id, text, reply_markup=reply_markup)
            sent.append((admin_id, msg.message_id))
        except Exception:
            continue
    return sent


def format_registration(record):
    text = '📋 اطلاعات ثبت‌نام\n'
    text += f'👤 نام: {esc(record.get("first_name", ""))}\n'
    if record.get('username'):
        text += f'🔗 آیدی: @{esc(record["username"])}\n'
    if record.get('course'):
        text += f'🎓 دوره: {esc(record["course"])}\n'
    text += f'🆔 شناسه: <code>{record.get("user_id", "")}</code>\n'
    text += f'🗓 زمان: {esc(record.get("submitted_at", ""))}\n'
    text += '\n'
    questions = record.get('questions', [])
    answers = record.get('answers', [])
    for i, (q, a) in enumerate(zip(questions, answers), 1):
        text += f'{i}) {esc(q_text(q))}\n'
        text += f'   ✍️ {esc(a)}\n'
    return text.rstrip('\n')
