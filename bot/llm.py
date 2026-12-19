"""Zero-dependency OpenAI-compatible client for IranRouter."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from urllib.parse import urlparse

MAX_RESPONSE_BYTES = 10 << 20  # 10 MiB


@dataclass(frozen=True)
class Usage:
    """Token usage reported by the API."""

    prompt_tokens: int = 0
    completion_tokens: int = 0

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens


class LLMError(RuntimeError):
    """Sanitized error raised on IranRouter API or transport failures."""

    def __init__(self, message: str, status_code: int | None = None, code: str = ""):
        super().__init__(message)
        self.status_code = status_code
        self.code = code


class SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Block HTTPS->HTTP downgrades and strip Authorization across origins."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        old_parsed = urlparse(req.full_url)
        new_parsed = urlparse(newurl)
        if old_parsed.scheme.lower() == "https" and new_parsed.scheme.lower() != "https":
            raise LLMError("Refusing insecure HTTPS-to-HTTP redirect.")
        redirected = super().redirect_request(req, fp, code, msg, headers, newurl)
        if redirected is None:
            return None
        if old_parsed.netloc.lower() != new_parsed.netloc.lower():
            for key in [k for k in redirected.headers if k.lower() == "authorization"]:
                redirected.headers.pop(key, None)
            for key in [k for k in redirected.unredirected_hdrs if k.lower() == "authorization"]:
                redirected.unredirected_hdrs.pop(key, None)
        return redirected


def _redact(text: str, secret: str) -> str:
    return text.replace(secret, "[REDACTED]") if secret else text


class IranRouterClient:
    """Minimal, safe IranRouter Chat Completions client."""

    def __init__(
        self,
        api_key: str,
        base_url: str,
        timeout: float = 45.0,
        opener=None,
    ):
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout
        if opener is None:
            safe_opener = urllib.request.build_opener(SafeRedirectHandler())

            def _default_open(request, req_timeout):
                return safe_opener.open(request, timeout=req_timeout)

            self._opener = _default_open
        else:
            self._opener = opener

    def chat(
        self,
        *,
        model: str,
        messages: list[dict[str, str]],
        max_tokens: int = 1024,
    ) -> tuple[str, Usage]:
        payload = json.dumps(
            {
                "model": model,
                "messages": messages,
                "max_tokens": max_tokens,
            }
        ).encode("utf-8")

        req = urllib.request.Request(
            f"{self._base_url}/chat/completions",
            data=payload,
            headers={
                "Authorization": f"Bearer {self._api_key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            method="POST",
        )

        try:
            with self._opener(req, self._timeout) as resp:
                body = resp.read(MAX_RESPONSE_BYTES + 1)
        except urllib.error.HTTPError as exc:
            err_body = exc.read(8192) if exc.fp else b""
            code = ""
            message = f"HTTP {exc.code}"
            try:
                parsed = json.loads(err_body.decode("utf-8", errors="replace"))
                if isinstance(parsed, dict) and isinstance(parsed.get("error"), dict):
                    code = str(parsed["error"].get("code") or "")
                    message = str(parsed["error"].get("message") or message)
            except json.JSONDecodeError:
                pass
            raise LLMError(
                _redact(message, self._api_key),
                status_code=exc.code,
                code=code,
            ) from exc
        except (OSError, urllib.error.URLError) as exc:
            raise LLMError(_redact(str(exc), self._api_key)) from exc

        if len(body) > MAX_RESPONSE_BYTES:
            raise LLMError("API response exceeded maximum allowed size.")

        try:
            data = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise LLMError("Invalid JSON response from IranRouter.") from exc

        if not isinstance(data, dict) or not isinstance(data.get("choices"), list):
            raise LLMError("Unexpected response format from IranRouter.")

        choices = data["choices"]
        if not choices or not isinstance(choices[0], dict):
            return "", Usage()

        message_obj = choices[0].get("message")
        content = ""
        if isinstance(message_obj, dict) and isinstance(message_obj.get("content"), str):
            content = message_obj["content"]

        usage_obj = data.get("usage")
        prompt_tokens = 0
        completion_tokens = 0
        if isinstance(usage_obj, dict):
            try:
                prompt_tokens = max(0, int(usage_obj.get("prompt_tokens") or 0))
                completion_tokens = max(0, int(usage_obj.get("completion_tokens") or 0))
            except (TypeError, ValueError):
                prompt_tokens = 0
                completion_tokens = 0

        return content, Usage(prompt_tokens=prompt_tokens, completion_tokens=completion_tokens)
