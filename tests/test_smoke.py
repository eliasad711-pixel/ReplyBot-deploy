"""تست دودی: ایمپورت ماژول‌ها، ثبت هندلرها و منطق پایه (بدون شبکه و بدون تلگرام واقعی)"""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

# مقادیر آزمایشی تا خواندن .env لازم نباشد
os.environ.setdefault('BOT_TOKEN', '123456:TEST-TOKEN')
os.environ.setdefault('ADMIN_IDS', '100000001')

from telegram.ext import Application  # noqa: E402

from data.storage import settings  # noqa: E402
from handlers import commands  # noqa: E402
from handlers.config import ADMIN_IDS  # noqa: E402
from handlers.utils import ban_keyboard, format_registration  # noqa: E402
from modules import admin_panel, group_reply, registration, send_message  # noqa: E402


class HandlersTest(unittest.TestCase):
    """همهٔ ماژول‌ها بدون خطا هندلرهایشان را ثبت می‌کنند"""

    def test_register_all_modules(self):
        application = Application.builder().token('123456:TEST-TOKEN').build()
        group_reply.register(application)
        registration.register(application)
        send_message.register(application)
        admin_panel.register(application)
        commands.register(application)
        self.assertGreater(len(application.handlers), 0)

    def test_admin_ids_loaded(self):
        self.assertIn(100000001, ADMIN_IDS)


class SettingsTest(unittest.TestCase):
    """تنظیمات روی دیسک ذخیره و بازخوانی می‌شود و کلیدهای لازم را دارد"""

    def test_roundtrip(self):
        settings.data['courses'] = [{'id': '1', 'title': 'دوره ۱', 'questions': ['نام؟'], 'enabled': True}]
        settings.save()
        self.assertEqual(settings._load()['courses'][0]['questions'], ['نام؟'])
        self.assertIn('message_group_id', settings.data)
        self.assertIn('registration_channel_id', settings.data)
        self.assertIn('announce_channel_id', settings.data)
        self.assertIn('banned_users', settings.data)
        self.assertNotIn('group_id', settings.data)

    def test_legacy_questions_migrate_to_course(self):
        """سؤال‌های نسخهٔ قبل از دوره‌ها خودکار به اولین دوره منتقل می‌شوند"""
        migrated = settings._migrate({'questions': ['نام؟']})
        self.assertEqual(migrated['courses'][0]['questions'], ['نام؟'])
        self.assertNotIn('questions', migrated)


class BanTest(unittest.TestCase):
    """دکمهٔ مسدودسازی زیر پیام کاربر می‌آید و برچسبش با وضعیت عوض می‌شود"""

    def test_ban_keyboard_label(self):
        user_id = 987654321
        keyboard = ban_keyboard(user_id)
        self.assertIn('مسدود کردن', keyboard.inline_keyboard[0][0].text)
        self.assertEqual(keyboard.inline_keyboard[0][0].callback_data, 'ban:987654321')

        from handlers.utils import set_banned
        set_banned(user_id, True)
        try:
            keyboard = ban_keyboard(user_id)
            self.assertIn('رفع مسدودی', keyboard.inline_keyboard[0][0].text)
        finally:
            set_banned(user_id, False)
        self.assertIn('مسدود کردن', ban_keyboard(user_id).inline_keyboard[0][0].text)


class FormattingTest(unittest.TestCase):
    """قالب ثبت‌نام همهٔ پاسخ‌ها را با HTML امن نشان می‌دهد"""

    def test_format_registration(self):
        record = {
            'user_id': 100000001,
            'first_name': '<کاربر>',
            'username': 'user_name',
            'questions': ['نام؟', 'شماره؟'],
            'answers': ['علی', '0912'],
            'submitted_at': '2025-01-01 10:00',
        }
        text = format_registration(record)
        self.assertIn('&lt;کاربر&gt;', text)
        self.assertIn('@user_name', text)
        self.assertIn('0912', text)


class RegistrationMemoryTest(unittest.TestCase):
    """ثبت‌نام‌ها فقط در حافظه می‌مانند و با forget حذف می‌شوند"""

    def test_remember_and_forget(self):
        record = {'user_id': 100000001, 'first_name': 'کاربر', 'answers': ['علی']}
        registration.remember(record)
        self.assertEqual(registration.recent_records()[-1]['user_id'], 100000001)
        registration.forget(100000001)
        self.assertNotIn(100000001, [r['user_id'] for r in registration.recent_records()])

    def test_summary_screen(self):
        settings.data['courses'] = [{'id': '1', 'title': 'دوره ۱', 'questions': ['نام؟'], 'enabled': True}]
        session = {'stage': 'sum', 'course_id': '1', 'index': 0, 'answers': ['علی'], 'msg_id': None, 'ts': 0}
        text, rows = registration._summary_screen(session)
        self.assertIn('خلاصه پاسخ‌های شما', text)
        self.assertIn('دوره ۱', text)
        self.assertIn('تأیید و ثبت نهایی', rows.inline_keyboard[0][0].text)

    def test_new_session_uses_course_questions(self):
        """جلسهٔ جدید به‌ازای دوره، تعداد پاسخ‌ها را از سؤال‌های همان دوره می‌سازد"""
        settings.data['courses'] = [
            {'id': '1', 'title': 'الف', 'questions': ['نام؟', 'شماره؟'], 'enabled': True},
            {'id': '2', 'title': 'ب', 'questions': [], 'enabled': True},
        ]
        session = registration._new_session('1')
        self.assertEqual(len(session['answers']), 2)
        self.assertEqual(session['course_id'], '1')
        self.assertEqual(registration._course_title('1'), 'الف')


class PanelTest(unittest.TestCase):
    """پنل ادمین گروه پیام و مقصد ثبت‌نام را جدا نشان می‌دهد"""

    def test_menu_text(self):
        settings.data['message_group_id'] = -1001234567890
        settings.data['registration_channel_id'] = -1009876543210
        text = admin_panel._menu_text()
        self.assertIn('گروه پیام', text)
        self.assertIn('کانال ثبت‌نام', text)
        self.assertIn('<code>-1001234567890</code>', text)

    def test_forwarded_chat_id(self):
        class _Chat:
            id = -1001234567890

        class _Origin:
            chat = _Chat()

        class _Message:
            forward_origin = _Origin()

        self.assertEqual(admin_panel._forwarded_chat_id(_Message()), -1001234567890)


if __name__ == '__main__':
    unittest.main()
