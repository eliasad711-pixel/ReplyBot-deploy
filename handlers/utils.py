import html
import time
from collections import defaultdict, deque
from datetime import datetime

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton, ReplyKeyboardMarkup

from data.storage import q_text, settings

KEY_REG = '📝 ثبت‌نام'
KEY_MSG = '💬 پیام ناشناس'
KEY_HELP = 'ℹ️ راهنما'
KEY_ADMIN_PANEL = '🛠 پنل مدیریت'
KEYBOARD_TEXTS = (KEY_REG, KEY_MSG, KEY_HELP, KEY_ADMIN_PANEL)


def user_keyboard(show_admin=False):
    rows = [
        [KeyboardButton(KEY_REG), KeyboardButton(KEY_MSG)],
        [KeyboardButton(KEY_HELP)],
    ]
    if show_admin:
        rows.append([KeyboardButton(KEY_ADMIN_PANEL)])
    return ReplyKeyboardMarkup(rows, resize_keyboard=True)


def esc(text):
    return html.escape(str(text or ''), quote=False)


def now_str():
    return datetime.now().strftime('%Y-%m-%d %H:%M')


class RateLimiter:
    def __init__(self, max_events, per_seconds):
        self.max_events = max_events
        self.per_seconds = per_seconds
        self._hits = defaultdict(deque)

    def check(self, user_id):
        now = time.monotonic()
        hits = self._hits[user_id]
        while hits and now - hits[0] > self.per_seconds:
            hits.popleft()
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
    label = '♻️ رفع مسدودی' if is_banned(user_id) else '🚫 مسدود کردن کاربر'
    return InlineKeyboardMarkup([[InlineKeyboardButton(label, callback_data=f'ban:{user_id}')]])


def user_label(first_name, username, user_id):
    name = esc(first_name) or 'کاربر'
    if username:
        return f'{name} (@{esc(username)})'
    return f'<a href="tg://user?id={user_id}">{name}</a>'


async def send_to_admins(bot, text, reply_markup=None):
    from handlers.config import ADMIN_IDS

    sent = []
    for admin_id in sorted(ADMIN_IDS):
        try:
            msg = await bot.send_message(admin_id, text, reply_markup=reply_markup)
            sent.append((admin_id, msg.message_id))
        except Exception:
            continue
    return sent


def format_registration(record):
    lines = ['📋 اطلاعات ثبت‌نام', f'👤 نام: {esc(record.get("first_name", ""))}']
    if record.get('username'):
        lines.append(f'🔗 آیدی: @{esc(record["username"])}')
    if record.get('course'):
        lines.append(f'🎓 دوره: {esc(record["course"])}')
    lines.append(f'🆔 شناسه: <code>{record.get("user_id", "")}</code>')
    lines.append(f'🗓 زمان: {esc(record.get("submitted_at", ""))}')
    lines.append('')
    questions = record.get('questions', [])
    answers = record.get('answers', [])
    for i, (q, a) in enumerate(zip(questions, answers), 1):
        lines.append(f'{i}) {esc(q_text(q))}')
        lines.append(f'   ✍️ {esc(a)}')
    return '\n'.join(lines)
