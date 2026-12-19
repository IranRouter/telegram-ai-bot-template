"""Thread-safe SQLite store for conversation history, preferences, and daily usage."""

from __future__ import annotations

import sqlite3
import threading
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path


@dataclass(frozen=True)
class DailyUsage:
    """Aggregated token usage for a user on a given UTC day."""

    requests: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens


def _utc_today() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%d")


class ConversationStore:
    """SQLite-backed store using parameterized queries and WAL mode."""

    def __init__(self, path: str | Path, max_history_messages: int = 16):
        self._path = Path(path)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._max_history = max_history_messages
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(self._path), check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA busy_timeout=5000")
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    role TEXT NOT NULL CHECK(role IN ('user', 'assistant')),
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_messages_user_id ON messages (user_id, id)"
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS user_prefs (
                    user_id INTEGER PRIMARY KEY,
                    model TEXT,
                    persona_name TEXT,
                    persona_prompt TEXT
                )
                """
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS daily_usage (
                    user_id INTEGER NOT NULL,
                    day TEXT NOT NULL,
                    requests INTEGER NOT NULL DEFAULT 0,
                    prompt_tokens INTEGER NOT NULL DEFAULT 0,
                    completion_tokens INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY (user_id, day)
                )
                """
            )

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def append_message(self, user_id: int, role: str, content: str) -> None:
        if role not in {"user", "assistant"}:
            raise ValueError(f"Invalid role: {role!r}")
        now = datetime.now(UTC).isoformat()
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO messages (user_id, role, content, created_at) VALUES (?, ?, ?, ?)",
                (user_id, role, content, now),
            )
            self._conn.execute(
                """
                DELETE FROM messages
                WHERE user_id = ? AND id NOT IN (
                    SELECT id FROM messages WHERE user_id = ? ORDER BY id DESC LIMIT ?
                )
                """,
                (user_id, user_id, self._max_history),
            )

    def get_history(self, user_id: int) -> list[dict[str, str]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT role, content FROM (
                    SELECT id, role, content FROM messages
                    WHERE user_id = ? ORDER BY id DESC LIMIT ?
                ) ORDER BY id ASC
                """,
                (user_id, self._max_history),
            ).fetchall()
        return [{"role": role, "content": content} for role, content in rows]

    def clear_history(self, user_id: int) -> None:
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM messages WHERE user_id = ?", (user_id,))

    def get_user_model(self, user_id: int) -> str | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT model FROM user_prefs WHERE user_id = ?",
                (user_id,),
            ).fetchone()
        return row[0] if row and row[0] else None

    def set_user_model(self, user_id: int, model: str) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT INTO user_prefs (user_id, model) VALUES (?, ?)
                ON CONFLICT(user_id) DO UPDATE SET model = excluded.model
                """,
                (user_id, model),
            )

    def get_user_persona(self, user_id: int) -> tuple[str | None, str | None]:
        with self._lock:
            row = self._conn.execute(
                "SELECT persona_name, persona_prompt FROM user_prefs WHERE user_id = ?",
                (user_id,),
            ).fetchone()
        if not row:
            return None, None
        return row[0], row[1]

    def set_user_persona(self, user_id: int, name: str | None, prompt: str | None) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT INTO user_prefs (user_id, persona_name, persona_prompt) VALUES (?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    persona_name = excluded.persona_name,
                    persona_prompt = excluded.persona_prompt
                """,
                (user_id, name, prompt),
            )

    def record_usage(
        self,
        user_id: int,
        prompt_tokens: int,
        completion_tokens: int,
        day: str | None = None,
    ) -> None:
        bucket = day or _utc_today()
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT INTO daily_usage (user_id, day, requests, prompt_tokens, completion_tokens)
                VALUES (?, ?, 1, ?, ?)
                ON CONFLICT(user_id, day) DO UPDATE SET
                    requests = requests + 1,
                    prompt_tokens = prompt_tokens + excluded.prompt_tokens,
                    completion_tokens = completion_tokens + excluded.completion_tokens
                """,
                (user_id, bucket, max(0, prompt_tokens), max(0, completion_tokens)),
            )

    def get_daily_usage(self, user_id: int, day: str | None = None) -> DailyUsage:
        bucket = day or _utc_today()
        with self._lock:
            row = self._conn.execute(
                """
                SELECT requests, prompt_tokens, completion_tokens
                FROM daily_usage WHERE user_id = ? AND day = ?
                """,
                (user_id, bucket),
            ).fetchone()
        if not row:
            return DailyUsage()
        return DailyUsage(requests=row[0], prompt_tokens=row[1], completion_tokens=row[2])
