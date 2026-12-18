"""Application settings, read from environment variables.

Nothing secret is hardcoded. Locally, values come from backend/.env (never
committed). On Render they come from the service's environment settings.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

DEV_ORIGINS = ("http://localhost:5173", "http://127.0.0.1:5173")


class ConfigError(RuntimeError):
    """Raised when the environment is unsafe or incomplete."""


def _int(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be an integer, got {raw!r}") from exc


@dataclass(frozen=True)
class Settings:
    app_env: str = "development"
    groq_api_key: str = ""
    groq_model: str = "llama-3.3-70b-versatile"
    allowed_origins: tuple[str, ...] = DEV_ORIGINS
    data_dir: Path = BASE_DIR / "data"
    kb_dir: Path = BASE_DIR / "knowledge_base"
    max_message_chars: int = 2000
    max_history_items: int = 20
    max_history_item_chars: int = 4000
    max_body_bytes: int = 64 * 1024
    chat_rate_limit_per_minute: int = 15
    trust_proxy: bool = False
    llm_timeout_seconds: int = 45
    llm_max_tokens: int = 1800
    top_k: int = 5
    extra: dict = field(default_factory=dict)

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @classmethod
    def from_env(cls) -> "Settings":
        app_env = os.getenv("APP_ENV", "development").strip().lower()
        raw_origins = os.getenv("FRONTEND_ORIGINS") or os.getenv("FRONTEND_ORIGIN") or ""
        origins = tuple(o.strip().rstrip("/") for o in raw_origins.split(",") if o.strip())
        if "*" in origins:
            raise ConfigError("FRONTEND_ORIGINS must list explicit origins; '*' is not allowed.")
        if not origins:
            if app_env == "production":
                raise ConfigError(
                    "FRONTEND_ORIGINS is required when APP_ENV=production "
                    "(e.g. https://your-app.vercel.app)."
                )
            origins = DEV_ORIGINS
        return cls(
            app_env=app_env,
            groq_api_key=os.getenv("GROQ_API_KEY", "").strip(),
            groq_model=os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile").strip(),
            allowed_origins=origins,
            chat_rate_limit_per_minute=_int("CHAT_RATE_LIMIT_PER_MINUTE", 15),
            trust_proxy=os.getenv("TRUST_PROXY", "").strip().lower() in {"1", "true", "yes"},
            llm_timeout_seconds=_int("LLM_TIMEOUT_SECONDS", 45),
            llm_max_tokens=_int("LLM_MAX_TOKENS", 1800),
        )
