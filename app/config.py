"""Application configuration classes for TaskFlow."""

import os
from datetime import timedelta

from dotenv import load_dotenv

# Load variables from .env before class attributes read os.getenv().
load_dotenv()


class Config:
    """Default configuration loaded from environment variables."""

    SECRET_KEY = os.getenv("SECRET_KEY", "dev-only-insecure-key-change-in-env")
    SQLALCHEMY_DATABASE_URI = os.getenv("DATABASE_URL", "sqlite:///taskflow.db")
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Session cookie security defaults
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    REMEMBER_COOKIE_DURATION = timedelta(days=7)
    REMEMBER_COOKIE_HTTPONLY = True
    WTF_CSRF_ENABLED = True


class TestConfig(Config):
    """Configuration used by automated tests (isolated in-memory database)."""

    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    WTF_CSRF_ENABLED = False
    SECRET_KEY = "test-secret-key"
