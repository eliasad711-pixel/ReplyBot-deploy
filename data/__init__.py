import os

from data.storage import settings


def create_defaults():
    if not os.path.exists(settings.path):
        settings.save()
