import os

from dotenv import load_dotenv

load_dotenv()

bot_token = os.getenv('BOT_TOKEN', '')

proxy_url = os.getenv('PROXY_URL', '').strip() or None

ADMIN_IDS = set()
for _part in os.getenv('ADMIN_IDS', '').replace(';', ',').split(','):
    _part = _part.strip()
    if _part and _part.lstrip('-').isdigit():
        ADMIN_IDS.add(int(_part))


def is_admin(user_id):
    return user_id in ADMIN_IDS
