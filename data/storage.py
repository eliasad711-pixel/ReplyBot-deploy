import json
import os

DATA_DIR = os.path.dirname(os.path.abspath(__file__))

DEFAULT_SETTINGS = {
    'message_group_id': None,
    'registration_channel_id': None,
    'announce_channel_id': None,
    'announce': None,
    'courses': [],
    'message_button_enabled': True,
    'register_button_enabled': True,
    'banned_users': [],
}

LEGACY_KEYS = {'group_id': 'message_group_id'}


def _atomic_write(path, payload):
    tmp_path = f'{path}.tmp'
    with open(tmp_path, 'w', encoding='utf-8') as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
    if os.path.exists(path):
        try:
            with open(path, 'r', encoding='utf-8') as fh:
                old = fh.read()
            with open(f'{path}.bak', 'w', encoding='utf-8') as fh:
                fh.write(old)
        except OSError:
            pass
    os.replace(tmp_path, path)


class JsonStore:
    def __init__(self, filename, default):
        self.path = os.path.join(DATA_DIR, filename)
        self._default = default
        self.data = self._load()

    def _defaults_copy(self):
        return json.loads(json.dumps(self._default))

    def _migrate(self, data):
        merged = self._defaults_copy()
        if isinstance(data, dict):
            merged.update(data)
        for old_key, new_key in LEGACY_KEYS.items():
            if merged.get(new_key) is None and merged.get(old_key) is not None:
                merged[new_key] = merged[old_key]
            merged.pop(old_key, None)
        legacy_questions = merged.pop('questions', None)
        if legacy_questions and not merged.get('courses'):
            merged['courses'] = [{
                'id': '1', 'title': 'دورهٔ ۱',
                'questions': legacy_questions, 'enabled': True,
            }]
        return merged

    def _load(self):
        if not os.path.exists(self.path):
            return self._defaults_copy()
        try:
            with open(self.path, 'r', encoding='utf-8') as fh:
                return self._migrate(json.load(fh))
        except (OSError, ValueError):
            return self._defaults_copy()

    def save(self):
        _atomic_write(self.path, self.data)


settings = JsonStore('settings.json', DEFAULT_SETTINGS)


def get_course(course_id):
    for course in settings.data.get('courses', []):
        if str(course.get('id')) == str(course_id):
            return course
    return None


def enabled_courses():
    return [c for c in settings.data.get('courses', []) if c.get('enabled', True)]


def add_course(title):
    courses = settings.data.setdefault('courses', [])
    ids = [int(c['id']) for c in courses if str(c.get('id', '')).lstrip('-').isdigit()]
    course = {'id': str(max(ids, default=0) + 1), 'title': title, 'questions': [], 'enabled': True}
    courses.append(course)
    settings.save()
    return course


def q_text(question):
    """متن یک سؤال؛ سؤال یا رشتهٔ ساده است یا دیکشنری با گزینه‌ها"""
    if isinstance(question, dict):
        return question.get('text', '')
    return question


def q_options(question):
    """گزینه‌های سؤال؛ اگر گزینه‌دار نباشد None"""
    if isinstance(question, dict):
        return question.get('options', [])
    return None



STATE_DEFAULTS = {
    'recent': [],
    'sessions': {},
    'forwards': {},
    'group_msgs': {},
}

state = JsonStore('state.json', STATE_DEFAULTS)


def load_state_dict(key):
    """خواندن نگاشت ذخیره‌شده با کلیدهای عددی (شناسهٔ کاربر یا پیام)"""
    raw = state.data.get(key) or {}
    result = {}
    if not isinstance(raw, dict):
        return result
    for k, v in raw.items():
        try:
            result[int(k)] = v
        except (TypeError, ValueError):
            continue
    return result


def save_state_dict(key, value):
    state.data[key] = {str(k): v for k, v in value.items()}
    state.save()


def save_state_list(key, value):
    state.data[key] = list(value)
    state.save()
