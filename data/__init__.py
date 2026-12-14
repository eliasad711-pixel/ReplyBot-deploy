"""بسته داده: ساخت فایل پیش‌فرض تنظیمات در اولین اجرا"""

import os

from data.storage import settings


def create_defaults():
    """فقط فایل تنظیمات ساخته می‌شود؛ ثبت‌نام‌ها در حافظه و کانال ثبت‌نام هستند"""
    if not os.path.exists(settings.path):
        settings.save()
