"""Application settings. Everything can be overridden with environment variables (see .env.example)."""
import os

BASE_DIR = os.path.abspath(os.path.dirname(__file__))


class Config:
    DATABASE = os.environ.get("DATABASE_PATH", os.path.join(BASE_DIR, "data", "expenses.db"))
    CURRENCY = os.environ.get("CURRENCY_SYMBOL", "₹")

    # Optional: enables the "Ask the AI coach" chat to use a Claude model.
    # Without a key the app still works and falls back to the built-in rule-based advisor.
    ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
    ANTHROPIC_MODEL = os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-5-5")

    MAX_CONTENT_LENGTH = 2 * 1024 * 1024  # 2 MB upload limit (CSV import)
    JSON_SORT_KEYS = False
