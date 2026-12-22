import os
import secrets
from pathlib import Path
from typing import List

# Path to the backend root directory (where energy.db resides)
BACKEND_DIR = Path(__file__).resolve().parent.parent.parent


def _load_or_create_secret_key(secret_file: Path) -> str:
    """Loads the signing secret from env or a local key file (created on first run)."""
    env_key = os.getenv("VOLTGUARD_SECRET_KEY")
    if env_key:
        return env_key
    if secret_file.exists():
        stored = secret_file.read_text(encoding="utf-8").strip()
        if stored:
            return stored
    generated = secrets.token_hex(32)
    secret_file.write_text(generated, encoding="utf-8")
    return generated


class Settings:
    """Application configuration and environment settings."""

    PROJECT_NAME: str = os.getenv("PROJECT_NAME", "VoltGuard IoT — Smart Multi-House Energy Monitoring")
    PROJECT_DESCRIPTION: str = os.getenv(
        "PROJECT_DESCRIPTION",
        "Role-based IoT Smart Energy Monitoring and Billing System for 3 Houses (ESP32 + PZEM-004T)"
    )
    VERSION: str = "2.0.0"

    # API Configuration
    API_PREFIX: str = "/api"

    # Database & Static Paths
    DATABASE_PATH: Path = Path(os.getenv("DATABASE_PATH", str(BACKEND_DIR / "energy.db")))
    STATIC_DIR: Path = Path(os.getenv("STATIC_DIR", str(BACKEND_DIR / "static")))
    SECRET_KEY_FILE: Path = Path(os.getenv("SECRET_KEY_FILE", str(BACKEND_DIR / ".secret_key")))

    # Authentication & Session Settings
    SECRET_KEY: str = _load_or_create_secret_key(SECRET_KEY_FILE)
    SESSION_COOKIE_NAME: str = "vg_session"
    SESSION_TTL_SECONDS: int = 86400  # 24 hours

    # CORS settings
    CORS_ORIGINS: List[str] = ["*"]
    CORS_ALLOW_CREDENTIALS: bool = True
    CORS_ALLOW_METHODS: List[str] = ["*"]
    CORS_ALLOW_HEADERS: List[str] = ["*"]

    # System Defaults (configurable at runtime via system_settings table)
    VALID_HOUSE_IDS: List[int] = [1, 2, 3]
    DEFAULT_TARIFF: float = 8.50
    DEFAULT_HIGH_POWER_THRESHOLD_W: float = 2000.0
    DEFAULT_ALERT_VOLTAGE_MIN: float = 210.0
    DEFAULT_ALERT_VOLTAGE_MAX: float = 250.0
    DEFAULT_ALERT_PF_MIN: float = 0.85
    DEFAULT_ESP32_API_KEY: str = os.getenv("ESP32_API_KEY", "voltguard-esp32-key")
    DEFAULT_RECIPIENT_EMAIL: str = "manager@voltguard.local"
    DEFAULT_TIMEZONE: str = "Asia/Kolkata"
    CONNECTION_ONLINE_MINUTES: int = 15


settings = Settings()
