"""ذخیره‌سازی تنظیمات در فایل JSON (ثبت‌نام‌ها روی دیسک ذخیره نمی‌شوند)"""

import json
import os

DATA_DIR = os.path.dirname(os.path.abspath(__file__))

DEFAULT_SETTINGS = {
    'message_group_id': None,         # گروه پیام: پیام کاربران و پاسخ ادمین (فقط دکمهٔ مسدودی)
    'registration_channel_id': None,  # کانال ثبت‌نام: ارسال فرم‌های نهایی‌شده (فقط دکمهٔ مسدودی)
    'announce_channel_id': None,      # کانال اطلاعیه: تنها جای دکمه‌های اینلاین ثبت‌نام/پیام
    'announce_message_id': None,      # آیدی پیام اطلاعیه در کانال اطلاعیه
    'questions': [],                  # سؤال‌های ثبت‌نام به ترتیب
    'message_button_enabled': True,
    'register_button_enabled': True,
    'banned_users': [],               # شناسهٔ کاربران مسدود
}

# کلیدهای نسخهٔ قبلی که به کلیدهای جدید منتقل می‌شوند
LEGACY_KEYS = {'group_id': 'message_group_id'}


def _atomic_write(path, payload):
    tmp_path = f'{path}.tmp'
    with open(tmp_path, 'w', encoding='utf-8') as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
    os.replace(tmp_path, path)


class JsonStore:
    """فروشگاه JSON با نوشتن اتمیک (بدون خراب‌شدن فایل در قطع ناگهانی)"""

    def __init__(self, filename, default):
        self.path = os.path.join(DATA_DIR, filename)
        self._default = default
        self.data = self._load()

    def _defaults_copy(self):
        return json.loads(json.dumps(self._default))

    def _migrate(self, data):
        """کلیدهای قدیمی را به کلیدهای جدید تبدیل و کلیدهای تازه را اضافه می‌کند"""
        merged = self._defaults_copy()
        if isinstance(data, dict):
            merged.update(data)
        for old_key, new_key in LEGACY_KEYS.items():
            if merged.get(new_key) is None and merged.get(old_key) is not None:
                merged[new_key] = merged[old_key]
            merged.pop(old_key, None)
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
