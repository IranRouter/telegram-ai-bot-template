"""Zero-dependency Telegram Bot API client with token redaction."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

MAX_TELEGRAM_MESSAGE_LEN = 4096
MAX_RESPONSE_BYTES = 4 << 20  # 4 MiB


def redact_token(text: str, token: str) -> str:
    """Remove bot token from any error message or log string."""
    return text.replace(token, "[REDACTED]") if token else text


def split_message(text: str, max_len: int = MAX_TELEGRAM_MESSAGE_LEN) -> list[str]:
    """Split long replies cleanly on line boundaries without exceeding Telegram limits."""
    if len(text) <= max_len:
        return [text]
    chunks: list[str] = []
    remaining = text
    while len(remaining) > max_len:
        cut = remaining.rfind("\n", 0, max_len)
        if cut <= 0:
            cut = max_len
        chunks.append(remaining[:cut])
        remaining = remaining[cut:].lstrip("\n")
    if remaining:
        chunks.append(remaining)
    return chunks


class TelegramError(RuntimeError):
    """Sanitized Telegram API error (never contains the bot token)."""

    def __init__(self, message: str, retry_after: int | None = None):
        super().__init__(message)
        self.retry_after = retry_after


class TelegramClient:
    """Minimal Telegram Bot API HTTP client using long polling."""

    def __init__(
        self,
        token: str,
        timeout: float = 35.0,
        opener=None,
    ):
        self._token = token
        self._base_url = f"https://api.telegram.org/bot{token}"
        self._timeout = timeout
        if opener is None:
            def _default_open(request, req_timeout):
                return urllib.request.urlopen(request, timeout=req_timeout)

            self._opener = _default_open
        else:
            self._opener = opener

    def _call(self, method: str, params: dict[str, Any], timeout: float | None = None) -> Any:
        data = json.dumps(params).encode("utf-8")
        req = urllib.request.Request(
            f"{self._base_url}/{method}",
            data=data,
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            method="POST",
        )
        try:
            with self._opener(req, timeout or self._timeout) as resp:
                body = resp.read(MAX_RESPONSE_BYTES + 1)
        except urllib.error.HTTPError as exc:
            retry_after = None
            raw = exc.read(4096) if exc.fp else b""
            try:
                err_json = json.loads(raw.decode("utf-8", errors="replace"))
                if isinstance(err_json, dict) and isinstance(err_json.get("parameters"), dict):
                    val = err_json["parameters"].get("retry_after")
                    if isinstance(val, int):
                        retry_after = val
            except json.JSONDecodeError:
                pass
            raise TelegramError(
                redact_token(f"Telegram API {method} failed with HTTP {exc.code}", self._token),
                retry_after=retry_after,
            ) from exc
        except (OSError, urllib.error.URLError) as exc:
            raise TelegramError(redact_token(str(exc), self._token)) from exc

        if len(body) > MAX_RESPONSE_BYTES:
            raise TelegramError("Telegram API response exceeded maximum allowed size.")

        try:
            payload = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise TelegramError(redact_token("Invalid JSON response from Telegram API.", self._token)) from exc
        if not isinstance(payload, dict) or not payload.get("ok"):
            desc = str(payload.get("description", "unknown error")) if isinstance(payload, dict) else "invalid response"
            raise TelegramError(redact_token(f"Telegram API error: {desc}", self._token))
        return payload.get("result")

    def get_updates(self, offset: int | None = None, poll_timeout: int = 25) -> list[dict[str, Any]]:
        params: dict[str, Any] = {
            "timeout": poll_timeout,
            "allowed_updates": ["message", "callback_query"],
        }
        if offset is not None:
            params["offset"] = offset
        result = self._call("getUpdates", params, timeout=poll_timeout + 10)
        return result if isinstance(result, list) else []

    def send_chat_action(self, chat_id: int, action: str = "typing") -> None:
        self._call("sendChatAction", {"chat_id": chat_id, "action": action}, timeout=10)

    def send_message(self, chat_id: int, text: str, reply_markup: dict[str, Any] | None = None) -> None:
        chunks = split_message(text)
        for idx, chunk in enumerate(chunks):
            params: dict[str, Any] = {"chat_id": chat_id, "text": chunk}
            if idx == len(chunks) - 1 and reply_markup is not None:
                params["reply_markup"] = reply_markup
            self._call("sendMessage", params)

    def answer_callback_query(self, callback_id: str, text: str = "") -> None:
        params: dict[str, Any] = {"callback_query_id": callback_id}
        if text:
            params["text"] = text
        self._call("answerCallbackQuery", params, timeout=10)
