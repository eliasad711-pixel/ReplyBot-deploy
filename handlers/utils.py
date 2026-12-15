"""ابزارهای مشترک: محدودسازی نرخ، مسدودی کاربر و قالب‌بندی متن‌ها"""

import html
import time
from collections import defaultdict, deque
from datetime import datetime

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton, ReplyKeyboardMarkup

from data.storage import settings

# دکمه‌های شیشه‌ای کاربر عادی در چت خصوصی
KEY_REG = '📝 ثبت‌نام'
KEY_MSG = '💬 پیام به مدیریت'
KEY_HELP = 'ℹ️ راهنما'
KEYBOARD_TEXTS = (KEY_REG, KEY_MSG, KEY_HELP)


def user_keyboard():
    """کیبورد شیشه‌ای پایین چت خصوصی برای کاربر عادی"""
    return ReplyKeyboardMarkup(
        [
            [KeyboardButton(KEY_REG), KeyboardButton(KEY_MSG)],
            [KeyboardButton(KEY_HELP)],
        ],
        resize_keyboard=True,
    )


def esc(text):
    """امن‌سازی محتوای کاربر برای ارسال با حالت HTML"""
    return html.escape(str(text or ''), quote=False)


def now_str():
    return datetime.now().strftime('%Y-%m-%d %H:%M')


class RateLimiter:
    """محدودسازی نرخ ساده پنجره‌ای برای هر کاربر"""

    def __init__(self, max_events, per_seconds):
        self.max_events = max_events
        self.per_seconds = per_seconds
        self._hits = defaultdict(deque)

    def check(self, user_id):
        """اگر کاربر در بازه جا داشته باشد True برمی‌گرداند و رکورد ثبت می‌شود"""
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
    """آیا این کاربر مسدود شده است؟"""
    return user_id in settings.data.get('banned_users', [])


def set_banned(user_id, banned=True):
    """افزودن یا حذف کاربر از فهرست مسدودها"""
    banned_users = [uid for uid in settings.data.get('banned_users', []) if uid != user_id]
    if banned:
        banned_users.append(user_id)
    settings.data['banned_users'] = banned_users
    settings.save()


def toggle_banned(user_id):
    """وضعیت مسدودی را برمی‌گرداند؛ True یعنی الان مسدود است"""
    banned = not is_banned(user_id)
    set_banned(user_id, banned)
    return banned


def ban_keyboard(user_id):
    """دکمهٔ اینلاین مسدودسازی که زیر پیام‌های کاربر گذاشته می‌شود"""
    label = '♻️ رفع مسدودی' if is_banned(user_id) else '🚫 مسدود کردن کاربر'
    return InlineKeyboardMarkup([[InlineKeyboardButton(label, callback_data=f'ban:{user_id}')]])


def user_label(first_name, username, user_id):
    """نمایش قابل کلیک نام کاربر"""
    name = esc(first_name) or 'کاربر'
    if username:
        return f'{name} (@{esc(username)})'
    return f'<a href="tg://user?id={user_id}">{name}</a>'


async def send_to_admins(bot, text, reply_markup=None):
    """ارسال متن به همه ادمین‌ها؛ لیست (chat_id, message_id)های موفق برمی‌گرداند"""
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
    """خروجی متنی یک ثبت‌نام برای کانال ثبت‌نام، کپی و ویرایش"""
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
        lines.append(f'{i}) {esc(q)}')
        lines.append(f'   ✍️ {esc(a)}')
    return '\n'.join(lines)
