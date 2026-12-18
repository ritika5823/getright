"""Environment-backed settings for GetRight."""

import os
from datetime import timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


def load_environment():
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    load_dotenv(BASE_DIR / ".env")


def default_settings():
    load_environment()
    database = Path(os.environ.get("DATABASE_PATH", BASE_DIR / "database" / "getright.db"))
    uploads = Path(os.environ.get("UPLOAD_FOLDER", BASE_DIR / "uploads"))
    secret = os.environ.get("SECRET_KEY", "dev-only-getright-change-me")
    return {
        "SECRET_KEY": secret,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///" + database.resolve().as_posix(),
        "SQLALCHEMY_TRACK_MODIFICATIONS": False,
        "UPLOAD_FOLDER": str(uploads.resolve()),
        "MAX_CONTENT_LENGTH": 8 * 1024 * 1024,
        "SESSION_COOKIE_HTTPONLY": True,
        "SESSION_COOKIE_SAMESITE": "Lax",
        "PERMANENT_SESSION_LIFETIME": timedelta(hours=12),
        "WTF_CSRF_TIME_LIMIT": None,
        "JSON_SORT_KEYS": False,
        "ALLOWED_IMAGE_EXTENSIONS": {".jpg", ".jpeg", ".png", ".webp", ".gif"},
        "ALLOWED_SHEET_EXTENSIONS": {".csv", ".xlsx"},
        "ALLOWED_DOCUMENT_EXTENSIONS": {".pdf", ".jpg", ".jpeg", ".png", ".webp"},
        "USING_DEFAULT_SECRET": secret == "dev-only-getright-change-me",
    }
