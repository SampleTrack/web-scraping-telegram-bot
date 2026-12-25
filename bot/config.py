import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()


def _require_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


def _require_int_env(name: str) -> int:
    raw = _require_env(name)
    try:
        return int(raw)
    except ValueError as exc:
        raise RuntimeError(f"Environment variable {name} must be an integer, got: {raw!r}") from exc


def _parse_admin_ids(raw: str) -> tuple[int, ...]:
    ids: list[int] = []
    for part in raw.split(","):
        cleaned = part.strip()
        if cleaned:
            ids.append(int(cleaned))
    return tuple(ids)


def _parse_optional_int(raw: str) -> int | None:
    cleaned = raw.strip()
    if not cleaned:
        return None
    try:
        return int(cleaned)
    except ValueError as exc:
        raise RuntimeError(f"LOG_CHANNEL_ID must be an integer, got: {raw!r}") from exc


@dataclass(frozen=True)
class Config:
    """Application configuration loaded from environment variables."""

    api_id: int
    api_hash: str
    bot_token: str
    mongo_uri: str
    mongo_db_name: str
    base_url: str
    admin_ids: tuple[int, ...]
    log_channel_id: int | None
    free_daily_limit: int
    port: int
    log_level: str

    @classmethod
    def from_env(cls) -> "Config":
        """Load and validate configuration from environment variables."""
        return cls(
            api_id=_require_int_env("API_ID"),
            api_hash=_require_env("API_HASH"),
            bot_token=_require_env("BOT_TOKEN"),
            mongo_uri=_require_env("MONGO_URI"),
            mongo_db_name=os.getenv("MONGO_DB_NAME", "web_scraper_bot").strip() or "web_scraper_bot",
            base_url=os.getenv("BASE_URL", "https://new7.skymovieshd.clinic").strip().rstrip("/"),
            admin_ids=_parse_admin_ids(os.getenv("ADMIN_IDS", "")),
            log_channel_id=_parse_optional_int(os.getenv("LOG_CHANNEL_ID", "")),
            free_daily_limit=max(1, int(os.getenv("FREE_DAILY_LIMIT", "50").strip() or "50")),
            port=int(os.getenv("PORT", "8080").strip() or "8080"),
            log_level=os.getenv("LOG_LEVEL", "INFO").strip().upper() or "INFO",
        )
