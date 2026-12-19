"""Validated environment configuration with secret redaction."""

from __future__ import annotations

import ipaddress
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from urllib.parse import urlparse

OFFICIAL_BASE_URL = "https://iranrouter.com/v1"
DEFAULT_MODEL = "deepseek/deepseek-v4-flash:free"
DEFAULT_SYSTEM_PROMPT = (
    "You are a helpful, accurate, and concise AI assistant powered by IranRouter. "
    "Reply in the same language as the user (Persian when asked in Persian)."
)
CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]")


class ConfigError(ValueError):
    """Raised when required environment configuration is missing or invalid."""


def _is_loopback(hostname: str | None) -> bool:
    if not hostname:
        return False
    if hostname.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(hostname).is_loopback
    except ValueError:
        return False


def _validate_base_url(raw: str) -> str:
    if CONTROL_CHAR_RE.search(raw):
        raise ConfigError("IRANROUTER_BASE_URL contains invalid control characters.")
    trimmed = raw.strip()
    if not trimmed or "\\" in trimmed:
        raise ConfigError("IRANROUTER_BASE_URL is invalid.")
    parsed = urlparse(trimmed)
    if not parsed.netloc:
        raise ConfigError("IRANROUTER_BASE_URL must include a host.")
    if parsed.username or parsed.password:
        raise ConfigError("IRANROUTER_BASE_URL must not contain embedded credentials.")
    if parsed.query or parsed.fragment:
        raise ConfigError("IRANROUTER_BASE_URL must not include query parameters or fragments.")
    scheme = parsed.scheme.lower()
    if scheme == "http" and not _is_loopback(parsed.hostname):
        raise ConfigError("IRANROUTER_BASE_URL must use HTTPS (HTTP is only allowed for loopback).")
    if scheme not in {"http", "https"}:
        raise ConfigError("IRANROUTER_BASE_URL must use HTTPS.")
    path = parsed.path.rstrip("/")
    if path.endswith(("/chat/completions", "/responses", "/models")):
        raise ConfigError("IRANROUTER_BASE_URL should stop at /v1.")
    return f"{scheme}://{parsed.netloc}{path}"


def _parse_bool(raw: str | None, default: bool = False) -> bool:
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _parse_positive_int(env: Mapping[str, str], name: str, default: int) -> int:
    raw = env.get(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be a positive integer.") from exc
    if value <= 0:
        raise ConfigError(f"{name} must be a positive integer.")
    return value


def _parse_user_ids(raw: str) -> frozenset[int]:
    ids: set[int] = set()
    for part in raw.split(","):
        token = part.strip()
        if not token:
            continue
        try:
            user_id = int(token)
        except ValueError as exc:
            raise ConfigError(f"ALLOWED_USER_IDS contains non-integer value: {token!r}") from exc
        if user_id <= 0:
            raise ConfigError("ALLOWED_USER_IDS entries must be positive integers.")
        ids.add(user_id)
    return frozenset(ids)


@dataclass(frozen=True)
class BotConfig:
    """Immutable bot configuration with secret fields hidden from repr()."""

    telegram_bot_token: str
    iranrouter_api_key: str
    base_url: str
    default_model: str
    available_models: tuple[str, ...]
    allowed_user_ids: frozenset[int]
    allow_public_bot: bool
    system_prompt: str
    max_history_messages: int
    max_input_chars: int
    max_output_tokens: int
    rate_limit_per_minute: int
    daily_user_token_budget: int
    sqlite_path: str
    show_usage_footer: bool
    request_timeout_seconds: float

    def __repr__(self) -> str:
        return (
            "BotConfig("
            f"telegram_bot_token='[REDACTED]', "
            f"iranrouter_api_key='[REDACTED]', "
            f"base_url={self.base_url!r}, "
            f"default_model={self.default_model!r}, "
            f"available_models={self.available_models!r}, "
            f"allowed_user_ids={self.allowed_user_ids!r}, "
            f"allow_public_bot={self.allow_public_bot!r})"
        )


def _require_secret(env: Mapping[str, str], name: str) -> str:
    raw = env.get(name, "")
    if CONTROL_CHAR_RE.search(raw):
        raise ConfigError(f"{name} contains invalid control characters.")
    value = raw.strip()
    if not value:
        raise ConfigError(f"{name} is required.")
    if any(ch.isspace() for ch in value):
        raise ConfigError(f"{name} must not contain whitespace.")
    return value


def load_config(environ: Mapping[str, str] | None = None) -> BotConfig:
    """Load and validate BotConfig from the given mapping or os.environ."""
    env = os.environ if environ is None else environ

    tg_token = _require_secret(env, "TELEGRAM_BOT_TOKEN")
    api_key = _require_secret(env, "IRANROUTER_API_KEY")
    base_url = _validate_base_url(env.get("IRANROUTER_BASE_URL") or OFFICIAL_BASE_URL)

    default_model = (env.get("IRANROUTER_MODEL") or DEFAULT_MODEL).strip() or DEFAULT_MODEL
    raw_models = env.get("AVAILABLE_MODELS", "")
    parsed_models = [m.strip() for m in raw_models.split(",") if m.strip()]
    if default_model not in parsed_models:
        parsed_models.insert(0, default_model)
    available_models = tuple(dict.fromkeys(parsed_models))

    allowed_user_ids = _parse_user_ids(env.get("ALLOWED_USER_IDS", ""))
    allow_public_bot = _parse_bool(env.get("ALLOW_PUBLIC_BOT"), default=False)
    if not allowed_user_ids and not allow_public_bot:
        raise ConfigError(
            "Set ALLOWED_USER_IDS (comma-separated Telegram IDs) or explicitly set ALLOW_PUBLIC_BOT=true."
        )

    system_prompt = (env.get("SYSTEM_PROMPT") or DEFAULT_SYSTEM_PROMPT).strip() or DEFAULT_SYSTEM_PROMPT
    sqlite_path = (env.get("SQLITE_PATH") or "/data/bot.db").strip() or "/data/bot.db"

    return BotConfig(
        telegram_bot_token=tg_token,
        iranrouter_api_key=api_key,
        base_url=base_url,
        default_model=default_model,
        available_models=available_models,
        allowed_user_ids=allowed_user_ids,
        allow_public_bot=allow_public_bot,
        system_prompt=system_prompt,
        max_history_messages=_parse_positive_int(env, "MAX_HISTORY_MESSAGES", 16),
        max_input_chars=_parse_positive_int(env, "MAX_INPUT_CHARS", 4000),
        max_output_tokens=_parse_positive_int(env, "MAX_OUTPUT_TOKENS", 1024),
        rate_limit_per_minute=_parse_positive_int(env, "RATE_LIMIT_PER_MINUTE", 10),
        daily_user_token_budget=_parse_positive_int(env, "DAILY_USER_TOKEN_BUDGET", 50_000),
        sqlite_path=sqlite_path,
        show_usage_footer=_parse_bool(env.get("SHOW_USAGE_FOOTER"), default=True),
        request_timeout_seconds=float(_parse_positive_int(env, "REQUEST_TIMEOUT_SECONDS", 45)),
    )
