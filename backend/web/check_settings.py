"""Process-local settings for backend/check.ps1, including pre-test checks."""
import os
import secrets
from pathlib import Path
from tempfile import TemporaryDirectory

# Avoid reading the local key during the settings import.
os.environ["DJANGO_SECRET_KEY"] = secrets.token_urlsafe(64)
from .settings import *  # noqa: E402,F403

_sandbox = TemporaryDirectory(prefix="journal-check-")
_root = Path(_sandbox.name)
STATE_DIR = _root
DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}}
MEDIA_ROOT = _root / "media"
FILE_UPLOAD_TEMP_DIR = _root / "uploads"
FILE_UPLOAD_TEMP_DIR.mkdir()
JOURNAL_PASSWORD_FILE = _root / "password"
JOURNAL_BUILD = _root / "build"
