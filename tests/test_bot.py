"""Offline unit tests for LLM client, Telegram client, assistant flows, and repo integrity."""

from __future__ import annotations

import io
import json
import re
import sys
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from bot.assistant import PERSONAS, AssistantService
from bot.config import load_config
from bot.llm import IranRouterClient, LLMError, Usage
from bot.store import ConversationStore
from bot.telegram import TelegramClient, TelegramError, redact_token, split_message

REAL_IR_KEY_RE = re.compile(r"\bir-[A-Za-z0-9_-]{20,}\b")
REAL_TG_TOKEN_RE = re.compile(r"\b\d{8,11}:[A-Za-z0-9_-]{35}\b")
BAD_BRAND_RE = re.compile("ایران[\u200c\u200d\u200e\u200f]+روتر|ایرانروتر")


class FakeHTTPResponse(io.BytesIO):
    def __init__(self, body: bytes, status: int = 200):
        super().__init__(body)
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
        return False


class FakeLLM:
    def __init__(self, reply: str = "سلام!", tokens: tuple[int, int] = (10, 5), fail: Exception | None = None):
        self.reply = reply
        self.tokens = tokens
        self.fail = fail
        self.calls: list[dict] = []

    def chat(self, *, model: str, messages: list[dict[str, str]], max_tokens: int):
        self.calls.append({"model": model, "messages": messages, "max_tokens": max_tokens})
        if self.fail:
            raise self.fail
        return self.reply, Usage(prompt_tokens=self.tokens[0], completion_tokens=self.tokens[1])


class FakeTelegram:
    def __init__(self):
        self.sent: list[tuple[int, str, dict | None]] = []
        self.actions: list[tuple[int, str]] = []
        self.callbacks: list[tuple[str, str]] = []

    def send_chat_action(self, chat_id: int, action: str = "typing"):
        self.actions.append((chat_id, action))

    def send_message(self, chat_id: int, text: str, reply_markup: dict | None = None):
        self.sent.append((chat_id, text, reply_markup))

    def answer_callback_query(self, callback_id: str, text: str = ""):
        self.callbacks.append((callback_id, text))


class LLMClientTests(unittest.TestCase):
    def test_chat_sends_auth_header_and_parses_usage(self):
        payload = json.dumps(
            {
                "choices": [{"message": {"content": "Hello from IranRouter"}}],
                "usage": {"prompt_tokens": 12, "completion_tokens": 8},
            }
        ).encode()

        def opener(req: urllib.request.Request, timeout: float):
            self.assertEqual(req.full_url, "https://iranrouter.com/v1/chat/completions")
            self.assertEqual(req.get_header("Authorization"), "Bearer ir-unit-key")
            self.assertGreater(timeout, 0)
            return FakeHTTPResponse(payload)

        client = IranRouterClient(
            api_key="ir-unit-key",
            base_url="https://iranrouter.com/v1",
            opener=opener,
        )
        text, usage = client.chat(
            model="deepseek/deepseek-v4-flash:free",
            messages=[{"role": "user", "content": "Hi"}],
            max_tokens=128,
        )
        self.assertEqual(text, "Hello from IranRouter")
        self.assertEqual(usage.total_tokens, 20)

    def test_chat_translates_http_403_without_leaking_key(self):
        err_body = json.dumps(
            {"error": {"code": "model_plan_only", "message": "Drop :free on paid keys"}}
        ).encode()

        def opener(_req, _timeout):
            raise urllib.error.HTTPError(
                url="https://iranrouter.com/v1/chat/completions",
                code=403,
                msg="Forbidden",
                hdrs=None,  # type: ignore[arg-type]
                fp=io.BytesIO(err_body),
            )

        client = IranRouterClient(
            api_key="ir-super-secret-value-999",
            base_url="https://iranrouter.com/v1",
            opener=opener,
        )
        with self.assertRaises(LLMError) as ctx:
            client.chat(model="m", messages=[{"role": "user", "content": "Hi"}])
        self.assertEqual(ctx.exception.status_code, 403)
        self.assertEqual(ctx.exception.code, "model_plan_only")
        self.assertNotIn("ir-super-secret-value-999", str(ctx.exception))

    def test_chat_rejects_oversized_response(self):
        huge = b'{"choices":[{"message":{"content":"' + (b"x" * (11 << 20)) + b'"}}]}'

        def opener(_req, _timeout):
            return FakeHTTPResponse(huge)

        client = IranRouterClient(
            api_key="ir-unit-key",
            base_url="https://iranrouter.com/v1",
            opener=opener,
        )
        with self.assertRaises(LLMError):
            client.chat(model="m", messages=[{"role": "user", "content": "Hi"}])

    def test_chat_rejects_unexpected_json_schema(self):
        def opener(_req, _timeout):
            return FakeHTTPResponse(b'{"choices":"not-a-list"}')

        client = IranRouterClient(
            api_key="ir-unit-key",
            base_url="https://iranrouter.com/v1",
            opener=opener,
        )
        with self.assertRaises(LLMError):
            client.chat(model="m", messages=[{"role": "user", "content": "Hi"}])


class TelegramClientTests(unittest.TestCase):
    def test_split_message_respects_limit_and_preserves_text(self):
        text = "\n".join(f"line-{i}-" + ("a" * 30) for i in range(15))
        chunks = split_message(text, max_len=120)
        self.assertGreater(len(chunks), 1)
        for chunk in chunks:
            self.assertLessEqual(len(chunk), 120)
        self.assertEqual("".join(c.replace("\n", "") for c in chunks), text.replace("\n", ""))

    def test_redact_token_hides_bot_secret(self):
        token = "123456789:secret-token-value"
        msg = f"Failed POST https://api.telegram.org/bot{token}/sendMessage"
        self.assertNotIn(token, redact_token(msg, token))

    def test_telegram_error_never_leaks_token(self):
        token = "123456789:super-secret-bot-token"

        def opener(_req, _timeout):
            raise urllib.error.URLError(f"https://api.telegram.org/bot{token}/getMe failed")

        client = TelegramClient(token=token, opener=opener)
        with self.assertRaises(TelegramError) as ctx:
            client.send_message(1, "hi")
        self.assertNotIn(token, str(ctx.exception))


class AssistantFlowTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.config = load_config(
            {
                "TELEGRAM_BOT_TOKEN": "123456789:fake-token",
                "IRANROUTER_API_KEY": "ir-fake-key",
                "IRANROUTER_BASE_URL": "https://iranrouter.com/v1",
                "IRANROUTER_MODEL": "deepseek/deepseek-v4-flash:free",
                "AVAILABLE_MODELS": "deepseek/deepseek-v4-flash:free,deepseek/deepseek-v4-flash",
                "ALLOWED_USER_IDS": "100",
                "DAILY_USER_TOKEN_BUDGET": "40",
                "RATE_LIMIT_PER_MINUTE": "10",
                "SHOW_USAGE_FOOTER": "true",
                "SQLITE_PATH": str(Path(self._tmp.name) / "bot.db"),
            }
        )
        self.store = ConversationStore(self.config.sqlite_path, self.config.max_history_messages)
        self.llm = FakeLLM()
        self.tg = FakeTelegram()
        self.service = AssistantService(self.config, self.store, self.llm, self.tg)

    def tearDown(self):
        self.store.close()
        self._tmp.cleanup()

    def _msg_update(self, user_id: int, text: str) -> dict:
        return {"message": {"chat": {"id": user_id}, "from": {"id": user_id}, "text": text}}

    def test_blocks_unauthorized_user(self):
        self.service.handle_update(self._msg_update(999, "hello"))
        self.assertEqual(self.llm.calls, [])
        self.assertIn("مجاز", self.tg.sent[-1][1])

    def test_start_help_and_id_commands(self):
        self.service.handle_update(self._msg_update(100, "/start"))
        self.assertIn("ایران روتر", self.tg.sent[-1][1])

        self.service.handle_update(self._msg_update(100, "/id"))
        self.assertIn("100", self.tg.sent[-1][1])

        self.service.handle_update(self._msg_update(100, "/help"))
        self.assertIn("/reset", self.tg.sent[-1][1])

    def test_model_picker_callback_validates_allowlist(self):
        self.service.handle_update(self._msg_update(100, "/model"))
        markup = self.tg.sent[-1][2]
        self.assertIsNotNone(markup)
        self.assertIn("inline_keyboard", markup)

        # Valid model switch
        self.service.handle_update(
            {
                "callback_query": {
                    "id": "cb1",
                    "from": {"id": 100},
                    "message": {"chat": {"id": 100}},
                    "data": "model:deepseek/deepseek-v4-flash",
                }
            }
        )
        self.assertEqual(self.store.get_user_model(100), "deepseek/deepseek-v4-flash")

        # Unauthorized model injection attempt rejected
        self.service.handle_update(
            {
                "callback_query": {
                    "id": "cb2",
                    "from": {"id": 100},
                    "message": {"chat": {"id": 100}},
                    "data": "model:evil/expensive-model",
                }
            }
        )
        self.assertEqual(self.store.get_user_model(100), "deepseek/deepseek-v4-flash")

    def test_persona_command_and_chat_memory(self):
        self.assertIn("coder", PERSONAS)
        self.service.handle_update(self._msg_update(100, "/persona coder"))
        self.service.handle_update(self._msg_update(100, "Explain decorators"))

        self.assertEqual(self.llm.calls[0]["messages"][0]["role"], "system")
        self.assertIn("coder", self.tg.sent[0][1])
        self.assertEqual(self.llm.calls[0]["messages"][-1]["content"], "Explain decorators")
        self.assertIn("15", self.tg.sent[-1][1])  # usage footer

        self.service.handle_update(self._msg_update(100, "/reset"))
        self.assertEqual(self.store.get_history(100), [])

    def test_enforces_daily_token_budget(self):
        self.llm.tokens = (30, 15)  # 45 > budget 40
        self.service.handle_update(self._msg_update(100, "first"))
        self.assertEqual(len(self.llm.calls), 1)

        self.service.handle_update(self._msg_update(100, "second"))
        self.assertEqual(len(self.llm.calls), 1)  # blocked before calling LLM
        self.assertIn("سقف مصرف", self.tg.sent[-1][1])

    def test_handles_llm_error_gracefully(self):
        self.llm.fail = LLMError("model_plan_only", status_code=403, code="model_plan_only")
        self.service.handle_update(self._msg_update(100, "hi"))
        self.assertIn(":free", self.tg.sent[-1][1])

    def test_rejects_oversized_prompt(self):
        self.service.handle_update(self._msg_update(100, "x" * (self.config.max_input_chars + 1)))
        self.assertEqual(self.llm.calls, [])
        self.assertIn("طولانی", self.tg.sent[-1][1])

    def test_ignores_malformed_non_int_ids(self):
        self.service.handle_update({"message": {"chat": {"id": True}, "from": {"id": "not-int"}, "text": "hi"}})
        self.service.handle_update(
            {
                "callback_query": {
                    "id": "cb-bad",
                    "from": {"id": True},
                    "message": {"chat": {"id": "bad"}},
                    "data": "model:x",
                }
            }
        )
        self.assertEqual(self.llm.calls, [])


class RepoIntegrityTests(unittest.TestCase):
    def test_no_real_secrets_and_official_brand_spelling(self):
        for path in REPO_ROOT.rglob("*"):
            if (
                ".git" in path.parts
                or "__pycache__" in path.parts
                or path.is_dir()
                or path.suffix == ".pyc"
                or path.name in {"test_bot.py", "test_core.py", ".gitleaks.toml"}
            ):
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            self.assertIsNone(REAL_IR_KEY_RE.search(text), f"Potential real ir- key in {path}")
            self.assertIsNone(REAL_TG_TOKEN_RE.search(text), f"Potential real TG token in {path}")
            self.assertIsNone(BAD_BRAND_RE.search(text), f"Use 'ایران روتر' with plain space in {path}")

    def test_dockerfile_runs_as_non_root(self):
        dockerfile = (REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn("USER ", dockerfile)
        self.assertNotIn("USER root", dockerfile.splitlines()[-1])

    def test_docker_compose_hardened(self):
        compose = (REPO_ROOT / "docker-compose.yml").read_text(encoding="utf-8")
        self.assertIn("no-new-privileges:true", compose)
        self.assertIn("cap_drop", compose)


if __name__ == "__main__":
    unittest.main()
