"""
parameters of tests (pytest).

SQLite en mémoire by default for of tests rapides without serveur MySQL.
for tester contre MySQL : TEST_DB=mysql pytest
"""

import os

from .base import *  # noqa: F401,F403

SECRET_KEY = "test-secret-key-not-for-production"
DEBUG = False

if os.environ.get("TEST_DB") != "mysql":
    DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}}

PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"

# files téléversés pendant the tests : folder temporary, never the true media/
import tempfile  # noqa: E402

MEDIA_ROOT = tempfile.mkdtemp(prefix="pfe-tests-media-")

# the tests n'appellent never Gemini, same if .env contient a key
GEMINI_API_KEY = ""
