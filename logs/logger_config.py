import logging
import os
import sys

log_file = os.path.join(os.path.dirname(__file__), 'Bot.log')

log_format = '%(asctime)s | %(levelname)s | %(name)s | %(filename)s:%(lineno)d | %(message)s'

logging.basicConfig(
    level=logging.INFO,
    format=log_format,
    encoding='utf-8',
    handlers=[
        logging.FileHandler(log_file),
        logging.StreamHandler(sys.stdout)
    ]
)

logger = logging.getLogger("REPLYBOT")
