import logging
import os
import sys

log_file = os.path.join(os.path.dirname(__file__), 'Bot.log')

# تعریف فرمت یکسان برای فایل و کنسول
log_format = '%(asctime)s | %(levelname)s | %(name)s | %(filename)s:%(lineno)d | %(message)s'

logging.basicConfig(
    level=logging.INFO,
    format=log_format,
    encoding='utf-8',
    handlers=[
        logging.FileHandler(log_file),  # ذخیره در فایل
        logging.StreamHandler(sys.stdout)  # نمایش همزمان در ترمینال
    ]
)

logger = logging.getLogger("REPLYBOT")
