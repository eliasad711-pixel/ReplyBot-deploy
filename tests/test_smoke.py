import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

os.environ.setdefault('BOT_TOKEN', '123456:TEST-TOKEN')
os.environ.setdefault('ADMIN_IDS', '100000001')

from telegram.ext import Application

from data.storage import settings
from handlers import commands
from handlers.config import ADMIN_IDS
from handlers.utils import ban_keyboard, format_registration
from modules import admin_panel, group_reply, registration, send_message


class HandlersTest(unittest.TestCase):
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
        migrated = settings._migrate({'questions': ['نام؟']})
        self.assertEqual(migrated['courses'][0]['questions'], ['نام؟'])
        self.assertNotIn('questions', migrated)


class BanTest(unittest.TestCase):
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
    def test_format_registration(self):
        record = {
            'user_id': 100000001,
            'first_name': '<کاربر>',
            'username': 'user_name',
            'course': 'دوره ۱',
            'questions': ['نام؟', 'شماره؟'],
            'answers': ['علی', '0912'],
            'submitted_at': '2025-01-01 10:00',
        }
        text = format_registration(record)
        self.assertIn('&lt;کاربر&gt;', text)
        self.assertIn('@user_name', text)
        self.assertIn('0912', text)


class RegistrationMemoryTest(unittest.TestCase):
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
        settings.data['courses'] = [
            {'id': '1', 'title': 'الف', 'questions': ['نام؟', 'شماره؟'], 'enabled': True},
            {'id': '2', 'title': 'ب', 'questions': [], 'enabled': True},
        ]
        session = registration._new_session('1')
        self.assertEqual(len(session['answers']), 2)
        self.assertEqual(session['course_id'], '1')
        self.assertEqual(registration._course_title('1'), 'الف')

    def test_options_question_screen(self):
        settings.data['courses'] = [{'id': '1', 'title': 'د', 'enabled': True,
                                     'questions': [{'text': 'وضعیت شما؟', 'options': ['دانشجو هستم', 'از عموم مردم هستم']}]}]
        session = registration._new_session('1')
        text, rows = registration._question_screen(session)
        self.assertIn('وضعیت شما؟', text)
        self.assertEqual(rows.inline_keyboard[0][0].text, '🔘 دانشجو هستم')
        self.assertEqual(rows.inline_keyboard[0][0].callback_data, 'reg:ans:0:0')
        self.assertEqual(rows.inline_keyboard[1][0].text, '🔘 از عموم مردم هستم')


class PanelTest(unittest.TestCase):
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
