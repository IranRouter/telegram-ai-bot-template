"""Offline unit tests for config, guardrails, and persistent SQLite store."""

from __future__ import annotations

import os
import sqlite3
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from bot.config import ConfigError, load_config
from bot.guard import AccessGuard, RateLimiter, sanitize_user_text
from bot.store import ConversationStore


def _base_env(**overrides: str) -> dict[str, str]:
    env = {
        "TELEGRAM_BOT_TOKEN": "123456789:test-token-placeholder-value",
        "IRANROUTER_API_KEY": "ir-unit-test-key",
        "IRANROUTER_BASE_URL": "https://iranrouter.com/v1",
        "IRANROUTER_MODEL": "deepseek/deepseek-v4-flash:free",
        "ALLOWED_USER_IDS": "101, 202",
        "ALLOW_PUBLIC_BOT": "false",
    }
    env.update(overrides)
    return env


class ConfigTests(unittest.TestCase):
    def test_loads_valid_config_and_redacts_secrets(self):
        cfg = load_config(_base_env())
        self.assertEqual(cfg.allowed_user_ids, frozenset({101, 202}))
        self.assertEqual(cfg.base_url, "https://iranrouter.com/v1")
        self.assertIn(cfg.default_model, cfg.available_models)
        rendered = repr(cfg)
        self.assertNotIn("test-token-placeholder-value", rendered)
        self.assertNotIn("ir-unit-test-key", rendered)

    def test_rejects_missing_secrets(self):
        with self.assertRaises(ConfigError):
            load_config(_base_env(TELEGRAM_BOT_TOKEN=""))
        with self.assertRaises(ConfigError):
            load_config(_base_env(IRANROUTER_API_KEY=""))

    def test_rejects_insecure_http_base_url(self):
        with self.assertRaises(ConfigError):
            load_config(_base_env(IRANROUTER_BASE_URL="http://iranrouter.com/v1"))

    def test_allows_loopback_http_base_url(self):
        cfg = load_config(_base_env(IRANROUTER_BASE_URL="http://127.0.0.1:8080/v1"))
        self.assertEqual(cfg.base_url, "http://127.0.0.1:8080/v1")

    def test_rejects_empty_allowlist_unless_public_enabled(self):
        with self.assertRaises(ConfigError):
            load_config(_base_env(ALLOWED_USER_IDS="", ALLOW_PUBLIC_BOT="false"))
        cfg = load_config(_base_env(ALLOWED_USER_IDS="", ALLOW_PUBLIC_BOT="true"))
        self.assertTrue(cfg.allow_public_bot)

    def test_rejects_bad_numeric_settings(self):
        with self.assertRaises(ConfigError):
            load_config(_base_env(MAX_HISTORY_MESSAGES="0"))
        with self.assertRaises(ConfigError):
            load_config(_base_env(RATE_LIMIT_PER_MINUTE="-1"))
        with self.assertRaises(ConfigError):
            load_config(_base_env(ALLOWED_USER_IDS="not-a-number"))

    def test_rejects_invalid_model_base_url_suffix(self):
        with self.assertRaises(ConfigError):
            load_config(_base_env(IRANROUTER_BASE_URL="https://iranrouter.com/v1/chat/completions"))

    def test_rejects_crlf_in_secrets(self):
        with self.assertRaises(ConfigError):
            load_config(_base_env(IRANROUTER_API_KEY="ir-abc\r\nX-Evil: 1"))

    def test_load_config_reads_os_environ_when_omitted(self):
        with mock.patch.dict(os.environ, _base_env(), clear=True):
            cfg = load_config()
        self.assertEqual(cfg.default_model, "deepseek/deepseek-v4-flash:free")


class GuardTests(unittest.TestCase):
    def test_access_guard_allowlist_and_public_mode(self):
        guard = AccessGuard(allowed_user_ids=frozenset({42}), allow_public=False)
        self.assertTrue(guard.is_allowed(42))
        self.assertFalse(guard.is_allowed(99))

        public_guard = AccessGuard(allowed_user_ids=frozenset(), allow_public=True)
        self.assertTrue(public_guard.is_allowed(99))

    def test_rate_limiter_enforces_limit_and_resets(self):
        now = {"t": 100.0}
        limiter = RateLimiter(max_requests=2, window_seconds=60.0, clock=lambda: now["t"])
        self.assertTrue(limiter.allow(1))
        self.assertTrue(limiter.allow(1))
        self.assertFalse(limiter.allow(1))
        # Different user is unaffected
        self.assertTrue(limiter.allow(2))
        # After window passes, user 1 is allowed again
        now["t"] = 161.0
        self.assertTrue(limiter.allow(1))

    def test_rate_limiter_evicts_stale_users(self):
        now = {"t": 0.0}
        limiter = RateLimiter(max_requests=1, window_seconds=10.0, clock=lambda: now["t"], max_users=2)
        self.assertTrue(limiter.allow(1))
        now["t"] = 20.0
        self.assertTrue(limiter.allow(2))
        self.assertTrue(limiter.allow(3))
        self.assertEqual(limiter.tracked_users, 2)

    def test_sanitize_user_text_strips_null_bytes_and_enforces_limit(self):
        self.assertEqual(sanitize_user_text("hi\x00there", max_chars=20), "hithere")
        with self.assertRaises(ValueError):
            sanitize_user_text("   ", max_chars=20)
        with self.assertRaises(ValueError):
            sanitize_user_text("a" * 21, max_chars=20)


class StoreTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "bot.db"
        self.store = ConversationStore(self.db_path, max_history_messages=4)

    def tearDown(self):
        self.store.close()
        self._tmp.cleanup()

    def test_history_persists_and_trims_to_max(self):
        for i in range(6):
            role = "user" if i % 2 == 0 else "assistant"
            self.store.append_message(1, role, f"msg-{i}")
        history = self.store.get_history(1)
        self.assertEqual([m["content"] for m in history], ["msg-2", "msg-3", "msg-4", "msg-5"])

        # Re-open from disk to prove persistence
        reopened = ConversationStore(self.db_path, max_history_messages=4)
        try:
            self.assertEqual(len(reopened.get_history(1)), 4)
        finally:
            reopened.close()

    def test_clear_history_is_scoped_to_user(self):
        self.store.append_message(1, "user", "u1")
        self.store.append_message(2, "user", "u2")
        self.store.clear_history(1)
        self.assertEqual(self.store.get_history(1), [])
        self.assertEqual(len(self.store.get_history(2)), 1)

    def test_model_and_persona_preferences(self):
        self.assertIsNone(self.store.get_user_model(1))
        self.store.set_user_model(1, "deepseek/deepseek-v4-flash")
        self.assertEqual(self.store.get_user_model(1), "deepseek/deepseek-v4-flash")

        self.store.set_user_persona(1, "coder", "You are a concise Python engineer.")
        name, prompt = self.store.get_user_persona(1)
        self.assertEqual(name, "coder")
        self.assertIn("Python", prompt)

    def test_daily_usage_accumulates_per_day_and_user(self):
        self.store.record_usage(1, prompt_tokens=10, completion_tokens=5, day="2026-12-19")
        self.store.record_usage(1, prompt_tokens=20, completion_tokens=15, day="2026-12-19")
        self.store.record_usage(1, prompt_tokens=100, completion_tokens=50, day="2026-12-20")
        self.store.record_usage(2, prompt_tokens=7, completion_tokens=3, day="2026-12-19")

        u1 = self.store.get_daily_usage(1, day="2026-12-19")
        self.assertEqual(u1.requests, 2)
        self.assertEqual(u1.total_tokens, 50)
        self.assertEqual(self.store.get_daily_usage(2, day="2026-12-19").total_tokens, 10)

    def test_concurrent_writes_are_thread_safe(self):
        errors: list[Exception] = []

        def worker(worker_id: int):
            try:
                for i in range(10):
                    self.store.append_message(worker_id, "user", f"m-{i}")
                    self.store.record_usage(worker_id, 2, 3, day="2026-12-19")
            except sqlite3.Error as exc:  # pragma: no cover
                errors.append(exc)

        threads = [threading.Thread(target=worker, args=(idx,)) for idx in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertEqual(errors, [])
        for idx in range(5):
            self.assertEqual(self.store.get_daily_usage(idx, day="2026-12-19").requests, 10)


if __name__ == "__main__":
    unittest.main()
