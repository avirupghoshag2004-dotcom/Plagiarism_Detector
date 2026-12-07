
import os
from pathlib import Path
from dotenv import load_dotenv

# Project root directory
BASE_DIR = Path(__file__).resolve().parent

# Load environment variables from .env
load_dotenv(BASE_DIR / ".env")


def env_bool(name, default=False):
    value = os.getenv(name)

    if value is None:
        return default

    return value.strip().lower() in ("true", "1", "yes", "on")


class Config:
    # Flask
    SECRET_KEY = os.getenv("SECRET_KEY", "change-this-secret-key")
    DEBUG = env_bool("FLASK_DEBUG", False)

    # Database
    MYSQL_HOST = os.getenv("MYSQL_HOST", "localhost")
    MYSQL_PORT = int(os.getenv("MYSQL_PORT", "3306"))
    MYSQL_USER = os.getenv("MYSQL_USER", "root")
    MYSQL_PASSWORD = os.getenv("MYSQL_PASSWORD", "")
    MYSQL_DATABASE = os.getenv("MYSQL_DATABASE", "writeguard_db")

    # Copyleaks
    COPYLEAKS_EMAIL = os.getenv("COPYLEAKS_EMAIL", "")
    COPYLEAKS_API_KEY = os.getenv("COPYLEAKS_API_KEY", "")
    COPYLEAKS_WEBHOOK_BASE_URL = os.getenv(
        "COPYLEAKS_WEBHOOK_BASE_URL",
        os.getenv("WEBHOOK_BASE_URL", "")
    )
    COPYLEAKS_SANDBOX = env_bool("COPYLEAKS_SANDBOX", False)
    ENABLE_COPYLEAKS = env_bool("ENABLE_COPYLEAKS", False)
    ENABLE_COPYLEAKS_EXPORT = env_bool(
        "ENABLE_COPYLEAKS_EXPORT", False
    )

    # Free web search
    ENABLE_FREE_WEB_SEARCH = env_bool(
        "ENABLE_FREE_WEB_SEARCH", True
    )

    # Upload settings
    MAX_CONTENT_LENGTH = int(
        os.getenv("MAX_CONTENT_LENGTH", str(10 * 1024 * 1024))
    )

    UPLOAD_FOLDER = str(BASE_DIR / "documents")
    SCAN_RESULTS_FOLDER = str(BASE_DIR / "scan_results")

    ALLOWED_EXTENSIONS = {"pdf", "txt", "docx"}
