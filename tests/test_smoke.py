import asyncio
import json
import os
import sys
import time
import unittest
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

os.environ.setdefault('BOT_TOKEN', '123456:TEST-TOKEN')
os.environ.setdefault('ADMIN_IDS', '100000001')

from telegram import InlineKeyboardMarkup
from telegram.ext import Application

from data.storage import settings
from handlers import commands
from handlers.config import ADMIN_IDS
from handlers.utils import KEY_ADMIN_PANEL, ban_keyboard, format_registration, user_keyboard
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

    def test_admin_keyboard_button_is_not_in_user_keyboard(self):
        admin_labels = [button.text for row in user_keyboard(show_admin=True).keyboard for button in row]
        user_labels = [button.text for row in user_keyboard().keyboard for button in row]
        self.assertIn(KEY_ADMIN_PANEL, admin_labels)
        self.assertNotIn(KEY_ADMIN_PANEL, user_labels)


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
                                     'questions': [{'text': 'وضعیت شما؟', 'options': ['دانشجو هستم', 'دانشجو نیستم']}]}]
        session = registration._new_session('1')
        text, rows = registration._question_screen(session)
        self.assertIn('وضعیت شما؟', text)
        self.assertEqual(rows.inline_keyboard[0][0].text, '🔘 دانشجو هستم')
        self.assertEqual(rows.inline_keyboard[0][0].callback_data, 'reg:ans:0:0')
        self.assertEqual(rows.inline_keyboard[1][0].text, '🔘 دانشجو نیستم')


class CompletionMessageTest(unittest.TestCase):
    def test_finalization_sends_course_completion_message(self):
        saved_settings = json.loads(json.dumps(settings.data))
        user_id = 654321987
        session = {
            'stage': 'sum', 'course_id': '77', 'index': 0,
            'answers': ['علی'], 'msg_id': 123, 'ts': time.time(),
        }
        settings.data['courses'] = [{
            'id': '77', 'title': 'کارگاه آزمایشی', 'questions': ['نام؟'],
            'completion_message': 'از ثبت‌نام شما سپاسگزاریم',
        }]
        settings.data['registration_channel_id'] = None
        registration.SESSIONS[user_id] = session
        saved_save_sessions = registration._save_sessions
        saved_remember = registration.remember
        saved_send_to_admins = registration.send_to_admins
        registration._save_sessions = lambda: None
        registration.remember = lambda record: None
        calls = []

        async def _send_to_admins(*args, **kwargs):
            return []

        registration.send_to_admins = _send_to_admins

        class _Bot:
            async def send_message(self, chat_id, text, reply_markup=None):
                calls.append((chat_id, text))
                return SimpleNamespace(message_id=456)

        class _Query:
            from_user = SimpleNamespace(id=user_id, first_name='علی', username=None)

            async def edit_message_text(self, text):
                pass

        try:
            asyncio.run(registration._finalize(_Query(), SimpleNamespace(bot=_Bot()), session))
            self.assertIn((user_id, 'از ثبت‌نام شما سپاسگزاریم'), calls)
        finally:
            registration.SESSIONS.pop(user_id, None)
            registration._save_sessions = saved_save_sessions
            registration.remember = saved_remember
            registration.send_to_admins = saved_send_to_admins
            settings.data.clear()
            settings.data.update(saved_settings)


class PanelTest(unittest.TestCase):
    def test_menu_text(self):
        settings.data['message_group_id'] = -1001234567890
        settings.data['registration_channel_id'] = -1009876543210
        text = admin_panel._menu_text()
        self.assertIn('گروه پیام', text)
        self.assertIn('کانال ثبت‌نام', text)
        self.assertIn('<code>-1001234567890</code>', text)

    def test_course_info_and_completion_message_can_be_configured(self):
        saved_settings = json.loads(json.dumps(settings.data))
        admin_id = 100000001
        previous_pending = admin_panel.PENDING.pop(admin_id, None)
        settings.data['courses'] = [{
            'id': '31', 'title': 'کارگاه آزمایشی', 'questions': ['نام؟'], 'enabled': True,
        }]
        calls = []

        class _Bot:
            async def send_message(self, chat_id, text, reply_markup=None):
                calls.append((chat_id, text, reply_markup))
                return SimpleNamespace(message_id=1)

        class _Query:
            def __init__(self, data):
                self.data = data
                self.from_user = SimpleNamespace(id=admin_id)

            async def answer(self, *args, **kwargs):
                pass

        context = SimpleNamespace(bot=_Bot())
        try:
            _, rows = admin_panel._course_view(settings.data['courses'][0])
            callbacks = [button.callback_data for row in rows.inline_keyboard for button in row]
            self.assertIn('adm:c:info:31', callbacks)
            self.assertIn('adm:c:after:31', callbacks)

            for callback, action, text in (
                ('adm:c:info:31', 'c_info', 'جزئیات کارگاه'),
                ('adm:c:after:31', 'c_after', 'پیام پس از نهایی شدن'),
            ):
                query = _Query(callback)
                asyncio.run(admin_panel.admin_callback(SimpleNamespace(callback_query=query), context))
                self.assertEqual(admin_panel.PENDING[admin_id]['action'], action)
                message = SimpleNamespace(from_user=SimpleNamespace(id=admin_id), text=text)
                asyncio.run(admin_panel.admin_text_handler(SimpleNamespace(message=message), context))

            course = settings.data['courses'][0]
            self.assertEqual(course['info_text'], 'جزئیات کارگاه')
            self.assertEqual(course['completion_message'], 'پیام پس از نهایی شدن')
        finally:
            admin_panel.PENDING.pop(admin_id, None)
            if previous_pending is not None:
                admin_panel.PENDING[admin_id] = previous_pending
            settings.data.clear()
            settings.data.update(saved_settings)
            settings.save()

    def test_button_texts_can_be_edited_from_panel(self):
        saved_settings = json.loads(json.dumps(settings.data))
        admin_id = 100000001
        previous_pending = admin_panel.PENDING.pop(admin_id, None)
        calls = []

        class _Bot:
            async def send_message(self, chat_id, text, reply_markup=None):
                calls.append((chat_id, text, reply_markup))
                return SimpleNamespace(message_id=1)

        class _Query:
            def __init__(self, data='adm:btn:continue'):
                self.data = data
                self.from_user = SimpleNamespace(id=admin_id)

            async def answer(self, *args, **kwargs):
                pass

            async def edit_message_text(self, *args, **kwargs):
                pass

        context = SimpleNamespace(bot=_Bot())
        try:
            asyncio.run(admin_panel.admin_callback(
                SimpleNamespace(callback_query=_Query()), context))
            self.assertEqual(admin_panel.PENDING[admin_id]['action'], 'btn_text')
            message = SimpleNamespace(from_user=SimpleNamespace(id=admin_id), text='شروع فرم')
            asyncio.run(admin_panel.admin_text_handler(
                SimpleNamespace(message=message), context))
            self.assertEqual(settings.data['button_texts']['continue'], 'شروع فرم')
            settings.data['courses'] = [{
                'id': '1', 'title': 'الف', 'enabled': True, 'questions': ['نام؟'],
            }]
            session = registration._new_session('1')
            _, rows = registration._intro_screen(session)
            self.assertEqual(rows.inline_keyboard[0][0].text, 'شروع فرم')
            self.assertEqual(rows.inline_keyboard[0][1].text, 'ℹ️ اطلاعات دوره')

            asyncio.run(admin_panel.admin_callback(
                SimpleNamespace(callback_query=_Query('adm:btn:key_register')), context))
            message = SimpleNamespace(from_user=SimpleNamespace(id=admin_id), text='ثبت‌نام فرم')
            asyncio.run(admin_panel.admin_text_handler(
                SimpleNamespace(message=message), context))
            self.assertEqual(settings.data['button_texts']['key_register'], 'ثبت‌نام فرم')
            labels = [b.text for row in user_keyboard().keyboard for b in row]
            self.assertIn('ثبت‌نام فرم', labels)
        finally:
            admin_panel.PENDING.pop(admin_id, None)
            if previous_pending is not None:
                admin_panel.PENDING[admin_id] = previous_pending
            settings.data.clear()
            settings.data.update(saved_settings)
            settings.save()

    def test_forwarded_chat_id(self):
        class _Chat:
            id = -1001234567890

        class _Origin:
            chat = _Chat()

        class _Message:
            forward_origin = _Origin()

        self.assertEqual(admin_panel._forwarded_chat_id(_Message()), -1001234567890)


class _FakeChat:
    def __init__(self, chat_type):
        self.type = chat_type


class _FakeMember:
    def __init__(self, status):
        self.status = status


class _FakeBot:
    id = 777

    def __init__(self, chat_type='supergroup', status='administrator'):
        self.chat_type = chat_type
        self.status = status

    async def get_chat(self, chat_id):
        return _FakeChat(self.chat_type)

    async def get_chat_member(self, chat_id, user_id):
        return _FakeMember(self.status)


class TargetsTest(unittest.TestCase):
    def setUp(self):
        self._saved = json.loads(json.dumps(settings.data))
        for key in ('message_group_id', 'registration_channel_id', 'announce_channel_id'):
            settings.data[key] = None

    def tearDown(self):
        settings.data.clear()
        settings.data.update(self._saved)
        settings.save()

    def test_set_all_targets(self):
        loop = asyncio.new_event_loop()
        try:
            bot = _FakeBot()
            loop.run_until_complete(admin_panel._apply_target(bot, -1001, False, key='message_group_id'))
            loop.run_until_complete(admin_panel._apply_target(bot, -1002, True, key='registration_channel_id'))
            loop.run_until_complete(admin_panel._apply_target(bot, -1003, True, key='announce_channel_id'))
        finally:
            loop.close()
        self.assertEqual(settings.data['message_group_id'], -1001)
        self.assertEqual(settings.data['registration_channel_id'], -1002)
        self.assertEqual(settings.data['announce_channel_id'], -1003)

    def test_duplicate_target_rejected(self):
        loop = asyncio.new_event_loop()
        try:
            bot = _FakeBot()
            loop.run_until_complete(admin_panel._apply_target(bot, -1001, False, key='message_group_id'))
            with self.assertRaises(ValueError):
                loop.run_until_complete(
                    admin_panel._apply_target(bot, -1001, True, key='registration_channel_id'))
        finally:
            loop.close()

    def test_channel_needs_bot_admin(self):
        loop = asyncio.new_event_loop()
        try:
            bot = _FakeBot(chat_type='channel', status='member')
            with self.assertRaises(ValueError):
                loop.run_until_complete(
                    admin_panel._apply_target(bot, -1002, True, key='registration_channel_id'))
        finally:
            loop.close()


class IntroTest(unittest.TestCase):
    def test_new_session_starts_with_intro(self):
        settings.data['courses'] = [{'id': '1', 'title': 'الف', 'enabled': True,
                                     'questions': [{'text': 'وضعیت؟', 'options': ['الف', 'ب']}]}]
        session = registration._new_session('1')
        self.assertEqual(session['stage'], 'intro')
        text, rows = registration._intro_screen(session)
        self.assertEqual(rows.inline_keyboard[0][0].text, '✅ ادامه ثبت‌نام')
        self.assertEqual(rows.inline_keyboard[0][0].callback_data, 'reg:go')
        self.assertEqual(rows.inline_keyboard[0][1].text, 'ℹ️ اطلاعات دوره')
        self.assertEqual(rows.inline_keyboard[0][1].callback_data, 'reg:sinfo')
        self.assertEqual(rows.inline_keyboard[1][0].callback_data, 'reg:cancel')
        self.assertIn('الف', text)

    def test_course_picker_uses_exact_titles_for_active_courses(self):
        settings.data['courses'] = [
            {'id': '1', 'title': 'کارگاه الف', 'questions': ['نام؟'], 'enabled': True},
            {'id': '2', 'title': 'دورهٔ خاموش', 'questions': ['نام؟'], 'enabled': False},
            {'id': '3', 'title': 'کارگاه ب', 'questions': ['نام؟'], 'enabled': True},
        ]
        rows = registration._course_picker_rows()
        self.assertIsInstance(rows, InlineKeyboardMarkup)
        self.assertEqual([row[0].text for row in rows.inline_keyboard], ['کارگاه الف', 'کارگاه ب'])
        self.assertEqual([row[0].callback_data for row in rows.inline_keyboard],
                         ['reg:course:1', 'reg:course:3'])

    def test_selecting_course_starts_its_registration_intro(self):
        user_id = 543219876
        settings.data['courses'] = [
            {'id': '1', 'title': 'کارگاه الف', 'questions': ['نام؟'], 'enabled': True},
            {'id': '2', 'title': 'کارگاه ب', 'questions': ['نام؟'], 'enabled': True},
        ]
        registration.SESSIONS.pop(user_id, None)
        saved_sessions = registration._save_sessions
        registration._save_sessions = lambda: None
        calls = []

        class _Bot:
            async def send_message(self, chat_id, text, reply_markup=None):
                calls.append((chat_id, text, reply_markup))
                return SimpleNamespace(message_id=900)

        class _Query:
            def __init__(self):
                self.data = 'reg:course:2'
                self.from_user = SimpleNamespace(id=user_id)
                self.edits = []

            async def answer(self, *args, **kwargs):
                pass

            async def edit_message_text(self, text, reply_markup=None):
                self.edits.append((text, reply_markup))

        query = _Query()
        context = SimpleNamespace(bot=_Bot())

        async def _run_flow():
            await registration.reg_callback(SimpleNamespace(callback_query=query), context)
            self.assertIn('کارگاه ب', query.edits[0][0])
            self.assertEqual(query.edits[0][1].inline_keyboard[0][0].callback_data, 'reg:register:2')
            query.data = 'reg:register:2'
            await registration.reg_callback(SimpleNamespace(callback_query=query), context)

        try:
            asyncio.run(_run_flow())
            session = registration.SESSIONS[user_id]
            self.assertEqual(session['course_id'], '2')
            self.assertEqual(session['stage'], 'intro')
            self.assertIn('کارگاه ب', calls[0][1])
            self.assertEqual(calls[0][2].inline_keyboard[0][0].callback_data, 'reg:go')
        finally:
            registration.SESSIONS.pop(user_id, None)
            registration._save_sessions = saved_sessions

    def test_course_choice_and_info_screens(self):
        settings.data['courses'] = [{
            'id': '7', 'title': 'کارگاه زبان رابطه', 'enabled': True,
            'questions': ['نام؟'], 'info_text': 'زمان: <۱۰ صبح>',
        }]
        course = settings.data['courses'][0]
        choice_text, choice_rows = registration._course_choice_screen(course)
        self.assertIn('کارگاه زبان رابطه', choice_text)
        self.assertEqual(choice_rows.inline_keyboard[0][0].callback_data, 'reg:register:7')
        self.assertEqual(choice_rows.inline_keyboard[1][0].callback_data, 'reg:info:7')

        info_text, info_rows = registration._course_info_screen(course)
        self.assertIn('زمان: &lt;۱۰ صبح&gt;', info_text)
        self.assertEqual(info_rows.inline_keyboard[0][0].callback_data, 'reg:register:7')

    def test_course_info_button_in_form_and_back(self):
        saved_settings = json.loads(json.dumps(settings.data))
        settings.data['courses'] = [{
            'id': '9', 'title': 'کارگاه', 'enabled': True,
            'questions': ['نام؟'], 'info_text': 'متن اطلاعات',
        }]
        user_id = 543219999
        session = {'stage': 'intro', 'course_id': '9', 'index': 0,
                   'answers': [None], 'msg_id': 5, 'ts': 0}
        registration.SESSIONS[user_id] = session
        saved_sessions = registration._save_sessions
        registration._save_sessions = lambda: None
        edits = []

        class _Bot:
            async def send_message(self, chat_id, text, reply_markup=None):
                return SimpleNamespace(message_id=900)

            async def edit_message_text(self, text, chat_id=None, message_id=None, reply_markup=None):
                edits.append((text, reply_markup))

        class _Query:
            def __init__(self, data):
                self.data = data
                self.from_user = SimpleNamespace(id=user_id)

            async def answer(self, *args, **kwargs):
                pass

            async def edit_message_text(self, text, reply_markup=None):
                edits.append((text, reply_markup))

        context = SimpleNamespace(bot=_Bot())
        try:
            asyncio.run(registration.reg_callback(
                SimpleNamespace(callback_query=_Query('reg:sinfo')), context))
            self.assertIn('متن اطلاعات', edits[0][0])
            self.assertEqual(edits[0][1].inline_keyboard[1][0].callback_data, 'reg:back')
            asyncio.run(registration.reg_callback(
                SimpleNamespace(callback_query=_Query('reg:back')), context))
            self.assertEqual(edits[1][1].inline_keyboard[0][0].callback_data, 'reg:go')
        finally:
            registration.SESSIONS.pop(user_id, None)
            registration._save_sessions = saved_sessions
            settings.data.clear()
            settings.data.update(saved_settings)
            settings.save()

    def test_option_question_text_in_summary(self):
        settings.data['courses'] = [{'id': '1', 'title': 'د', 'enabled': True,
                                     'questions': [{'text': 'وضعیت شما؟', 'options': ['دانشجو', 'غیر']}]}]
        session = {'stage': 'sum', 'course_id': '1', 'index': 0, 'answers': ['دانشجو'], 'msg_id': None, 'ts': 0}
        text, _ = registration._summary_screen(session)
        self.assertIn('وضعیت شما؟', text)
        self.assertNotIn("'options'", text)

    def test_option_question_text_in_channel_post(self):
        record = {
            'user_id': 1, 'first_name': 'کاربر', 'course': 'د',
            'questions': [{'text': 'وضعیت شما؟', 'options': ['دانشجو', 'غیر']}],
            'answers': ['دانشجو'], 'submitted_at': '2025-01-01 10:00',
        }
        text = format_registration(record)
        self.assertIn('وضعیت شما؟', text)
        self.assertNotIn("'options'", text)


class ReplyFilterTest(unittest.TestCase):
    class _User:
        def __init__(self, uid, is_bot=False):
            self.id = uid
            self.is_bot = is_bot

    class _Msg:
        def __init__(self, text=None, reply_to=None, from_user=None):
            self.message_id = 0
            self.text = text
            self.caption = None
            self.reply_to_message = reply_to
            self.from_user = from_user

    def test_admin_group_reply_filter(self):
        _User, _Msg = self._User, self._Msg
        target = _Msg(from_user=_User(12345))
        admin_reply = _Msg(text='پاسخ', reply_to=target, from_user=_User(100000001))
        self.assertTrue(group_reply.admin_group_reply_filter.filter(admin_reply))
        user_reply = _Msg(text='عادی', reply_to=target, from_user=_User(12345))
        self.assertFalse(group_reply.admin_group_reply_filter.filter(user_reply))
        media_reply = _Msg(text=None, reply_to=target, from_user=_User(100000001))
        self.assertTrue(group_reply.admin_group_reply_filter.filter(media_reply))
        bot_reply = _Msg(text='ربات', reply_to=target, from_user=_User(999, True))
        self.assertFalse(group_reply.admin_group_reply_filter.filter(bot_reply))

    def test_admin_private_reply_filter(self):
        key = 999001
        group_reply.FORWARD_MAP[key] = {'chat_id': 1, 'user_id': 2, 'user_msg_id': 3, 'ts': time.time()}
        try:
            msg = self._Msg(text='جواب', reply_to=SimpleNamespace(message_id=key),
                            from_user=self._User(100000001))
            self.assertTrue(group_reply.admin_reply_filter.filter(msg))
            media = self._Msg(text=None, reply_to=SimpleNamespace(message_id=key),
                              from_user=self._User(100000001))
            self.assertTrue(group_reply.admin_reply_filter.filter(media))
        finally:
            group_reply.FORWARD_MAP.pop(key, None)

    def test_group_message_map_keeps_user_msg_id(self):
        group_reply.remember_group_message(888001, 12345, 777001)
        try:
            item = group_reply.GROUP_MSG_MAP.get(888001)
            self.assertIsNotNone(item)
            self.assertEqual(item.get('user_msg_id'), 777001)
        finally:
            group_reply.GROUP_MSG_MAP.pop(888001, None)


class SendMessageTest(unittest.TestCase):
    def test_anonymous_message_is_copied(self):
        calls = []

        class _Bot:
            async def copy_message(self, **kwargs):
                calls.append(kwargs)
                return SimpleNamespace(message_id=4242)

        async def _reply(text, **kwargs):
            return SimpleNamespace(message_id=1)

        user = SimpleNamespace(id=555111, first_name='علی', username=None)
        message = SimpleNamespace(
            message_id=33, text=None, caption=None, from_user=user, reply_text=_reply)
        update = SimpleNamespace(message=message, effective_message=message, effective_user=user)
        context = SimpleNamespace(bot=_Bot())

        prev = settings.data.get('message_group_id')
        settings.data['message_group_id'] = -100999
        try:
            asyncio.run(send_message.msg_text_handler(update, context))
        finally:
            settings.data['message_group_id'] = prev
            group_reply.GROUP_MSG_MAP.pop(4242, None)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]['chat_id'], -100999)
        self.assertEqual(calls[0]['from_chat_id'], 555111)
        self.assertEqual(calls[0]['message_id'], 33)
        self.assertIn('reply_markup', calls[0])


if __name__ == '__main__':
    unittest.main()
