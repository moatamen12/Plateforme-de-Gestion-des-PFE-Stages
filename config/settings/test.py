"""
Paramètres des tests (pytest).

SQLite en mémoire par défaut pour des tests rapides sans serveur MySQL.
Pour tester contre MySQL : TEST_DB=mysql pytest
"""

import os

from .base import *  # noqa: F401,F403

SECRET_KEY = "test-secret-key-not-for-production"
DEBUG = False

if os.environ.get("TEST_DB") != "mysql":
    DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}}

PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"

# Fichiers téléversés pendant les tests : dossier temporaire, jamais le vrai media/
import tempfile  # noqa: E402

MEDIA_ROOT = tempfile.mkdtemp(prefix="pfe-tests-media-")

# Les tests n'appellent jamais Gemini, même si .env contient une clé
GEMINI_API_KEY = ""
