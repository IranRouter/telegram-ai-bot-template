"""Assistant orchestration: commands, personas, model switching, and guarded chat."""

from __future__ import annotations

import logging
from typing import Any

from bot.config import BotConfig
from bot.guard import AccessGuard, RateLimiter, sanitize_user_text
from bot.llm import LLMError
from bot.store import ConversationStore
from bot.telegram import TelegramError

LOGGER = logging.getLogger(__name__)

MAX_PERSONA_CHARS = 500

PERSONAS: dict[str, str] = {
    "default": (
        "You are a helpful, accurate, and concise AI assistant powered by IranRouter. "
        "Reply in the same language as the user."
    ),
    "coder": (
        "You are a senior software engineer. Give clear, secure, minimal code examples "
        "and explain trade-offs concisely."
    ),
    "translator": (
        "You are a professional Persian-English translator. Translate accurately with "
        "natural tone and preserve technical terms."
    ),
    "concise": (
        "Answer in at most 3 short bullet points or 2 sentences unless asked for detail."
    ),
    "teacher": (
        "Explain concepts step by step with simple analogies and one short example."
    ),
}


def _format_llm_error(err: LLMError) -> str:
    if err.code == "model_plan_only":
        return (
            "این مدل با پسوند :free فقط روی پلن رایگان فعال است. "
            "برای کلید اعتباری با دستور /model مدل بدون :free را انتخاب کنید."
        )
    if err.code == "model_not_in_free_tier":
        return "این مدل در پلن رایگان شما نیست. با /model یک مدل رایگان انتخاب کنید."
    if err.status_code == 401:
        return "کلید API ایران روتر نامعتبر یا منقضی است."
    if err.status_code == 429:
        return "محدودیت نرخ درخواست یا سقف بودجه فعال شده است. کمی بعد دوباره تلاش کنید."
    return "در ارتباط با سرویس هوش مصنوعی خطایی رخ داد. لطفاً لحظاتی دیگر تلاش کنید."


class AssistantService:
    """Handles Telegram updates safely with memory, personas, and budget controls."""

    def __init__(
        self,
        config: BotConfig,
        store: ConversationStore,
        llm: Any,
        telegram: Any,
        rate_limiter: RateLimiter | None = None,
    ):
        self._config = config
        self._store = store
        self._llm = llm
        self._tg = telegram
        self._guard = AccessGuard(config.allowed_user_ids, allow_public=config.allow_public_bot)
        self._limiter = rate_limiter or RateLimiter(max_requests=config.rate_limit_per_minute)

    def handle_update(self, update: dict[str, Any]) -> None:
        if "callback_query" in update and isinstance(update["callback_query"], dict):
            self._handle_callback(update["callback_query"])
            return
        message = update.get("message")
        if isinstance(message, dict):
            self._handle_message(message)

    def _active_model(self, user_id: int) -> str:
        chosen = self._store.get_user_model(user_id)
        if chosen and chosen in self._config.available_models:
            return chosen
        return self._config.default_model

    def _active_system_prompt(self, user_id: int) -> tuple[str, str]:
        name, prompt = self._store.get_user_persona(user_id)
        if prompt:
            return name or "custom", prompt
        return "default", self._config.system_prompt

    def _handle_callback(self, callback: dict[str, Any]) -> None:
        callback_id = str(callback.get("id") or "")
        user = callback.get("from") or {}
        raw_uid = user.get("id")
        user_id = raw_uid if isinstance(raw_uid, int) and not isinstance(raw_uid, bool) else 0
        message = callback.get("message") or {}
        raw_cid = (message.get("chat") or {}).get("id")
        chat_id = raw_cid if isinstance(raw_cid, int) and not isinstance(raw_cid, bool) else 0
        data = str(callback.get("data") or "")

        if not self._guard.is_allowed(user_id):
            if callback_id:
                self._tg.answer_callback_query(callback_id, "دسترسی غیرمجاز")
            return

        if data.startswith("model:"):
            model_id = data.removeprefix("model:").strip()
            if model_id not in self._config.available_models:
                if callback_id:
                    self._tg.answer_callback_query(callback_id, "مدل مجاز نیست.")
                return
            self._store.set_user_model(user_id, model_id)
            if callback_id:
                self._tg.answer_callback_query(callback_id, f"مدل فعال: {model_id}")
            if chat_id:
                self._tg.send_message(chat_id, f"مدل شما روی `{model_id}` تنظیم شد.")
            return

        if callback_id:
            self._tg.answer_callback_query(callback_id, "")

    def _handle_message(self, message: dict[str, Any]) -> None:
        user = message.get("from") or {}
        raw_uid = user.get("id")
        user_id = raw_uid if isinstance(raw_uid, int) and not isinstance(raw_uid, bool) else 0
        raw_cid = (message.get("chat") or {}).get("id")
        chat_id = raw_cid if isinstance(raw_cid, int) and not isinstance(raw_cid, bool) else 0
        raw_text = message.get("text")

        if not chat_id or not user_id or not isinstance(raw_text, str):
            return

        command = raw_text.strip().split()[0].split("@")[0].lower() if raw_text.strip() else ""
        if command == "/id":
            self._tg.send_message(chat_id, f"شناسه عددی تلگرام شما: {user_id}")
            return

        if not self._guard.is_allowed(user_id):
            self._tg.send_message(
                chat_id,
                "شما مجاز به استفاده از این ربات نیستید. برای دسترسی، شناسه خود را با /id ببینید.",
            )
            return

        if command == "/start":
            self._send_welcome(chat_id, user_id)
            return
        if command == "/help":
            self._send_help(chat_id)
            return
        if command in {"/reset", "/new"}:
            self._store.clear_history(user_id)
            self._tg.send_message(chat_id, "حافظه گفت‌وگو پاک شد. گفت‌وگوی جدیدی شروع کنید!")
            return
        if command == "/model":
            self._send_model_picker(chat_id, user_id)
            return
        if command == "/persona":
            self._handle_persona(chat_id, user_id, raw_text)
            return
        if command == "/usage":
            self._send_usage(chat_id, user_id)
            return

        self._handle_chat_message(chat_id, user_id, raw_text)

    def _send_welcome(self, chat_id: int, user_id: int) -> None:
        model = self._active_model(user_id)
        text = (
            "سلام! من دستیار هوش مصنوعی متصل به درگاه رسمی ایران روتر (iranrouter.com) هستم.\n\n"
            f"مدل فعال فعلی: {model}\n"
            "برای دیدن دستورها /help، برای انتخاب مدل /model و برای شروع گفت‌وگوی تازه /reset را بزنید."
        )
        self._tg.send_message(chat_id, text)

    def _send_help(self, chat_id: int) -> None:
        self._tg.send_message(
            chat_id,
            "دستورهای دستیار:\n"
            "/model — انتخاب مدل هوش مصنوعی\n"
            "/persona <name|text> — تغییر حالت دستیار (default, coder, translator, concise, teacher)\n"
            "/reset — پاک کردن حافظه گفت‌وگو\n"
            "/usage — نمایش مصرف امروز و سقف روزانه\n"
            "/id — نمایش شناسه تلگرام شما\n\n"
            "قدرت گرفته از ایران روتر (iranrouter.com)",
        )

    def _send_model_picker(self, chat_id: int, user_id: int) -> None:
        active = self._active_model(user_id)
        buttons = []
        for model_id in self._config.available_models:
            label = f"✓ {model_id}" if model_id == active else model_id
            callback_data = f"model:{model_id}"
            if len(callback_data.encode("utf-8")) <= 64:
                buttons.append([{"text": label, "callback_data": callback_data}])
        self._tg.send_message(
            chat_id,
            "مدل مورد نظر خود را انتخاب کنید:",
            reply_markup={"inline_keyboard": buttons},
        )

    def _handle_persona(self, chat_id: int, user_id: int, raw_text: str) -> None:
        parts = raw_text.strip().split(maxsplit=1)
        if len(parts) == 1:
            name, _ = self._active_system_prompt(user_id)
            names = ", ".join(PERSONAS)
            self._tg.send_message(
                chat_id,
                f"حالت فعال: {name}\nحالت‌های آماده: {names}\n"
                "مثال: /persona coder یا /persona فقط به فارسی جواب بده.",
            )
            return

        arg = parts[1].strip()
        lower = arg.lower()
        if lower == "default":
            self._store.set_user_persona(user_id, "default", None)
            self._tg.send_message(chat_id, "حالت دستیار به پیش‌فرض برگشت.")
            return
        if lower in PERSONAS:
            self._store.set_user_persona(user_id, lower, PERSONAS[lower])
            self._tg.send_message(chat_id, f"حالت دستیار روی '{lower}' تنظیم شد.")
            return
        if len(arg) > MAX_PERSONA_CHARS:
            self._tg.send_message(chat_id, f"متن persona نباید بیشتر از {MAX_PERSONA_CHARS} کاراکتر باشد.")
            return
        self._store.set_user_persona(user_id, "custom", arg)
        self._tg.send_message(chat_id, "دستورالعمل اختصاصی دستیار ذخیره شد.")

    def _send_usage(self, chat_id: int, user_id: int) -> None:
        usage = self._store.get_daily_usage(user_id)
        budget = self._config.daily_user_token_budget
        self._tg.send_message(
            chat_id,
            f"مصرف امروز (UTC):\n"
            f"درخواست‌ها: {usage.requests}\n"
            f"توکن مصرفی: {usage.total_tokens} از {budget}",
        )

    def _handle_chat_message(self, chat_id: int, user_id: int, raw_text: str) -> None:
        try:
            clean_text = sanitize_user_text(raw_text, self._config.max_input_chars)
        except ValueError as exc:
            if "exceeds" in str(exc):
                self._tg.send_message(
                    chat_id,
                    f"پیام شما بیش از حد طولانی است (حداکثر {self._config.max_input_chars} کاراکتر).",
                )
            return

        if not self._limiter.allow(user_id):
            self._tg.send_message(chat_id, "تعداد پیام‌های شما زیاد است. لطفاً یک دقیقه صبر کنید.")
            return

        usage_today = self._store.get_daily_usage(user_id)
        if usage_today.total_tokens >= self._config.daily_user_token_budget:
            self._tg.send_message(
                chat_id,
                "سقف مصرف روزانه توکن شما به پایان رسیده است. فردا دوباره تلاش کنید.",
            )
            return

        _, system_prompt = self._active_system_prompt(user_id)
        model = self._active_model(user_id)
        history = self._store.get_history(user_id)
        messages = [
            {"role": "system", "content": system_prompt},
            *history,
            {"role": "user", "content": clean_text},
        ]

        try:
            self._tg.send_chat_action(chat_id, "typing")
        except TelegramError:
            LOGGER.debug("send_chat_action failed for chat_id=%s", chat_id)

        try:
            reply, usage = self._llm.chat(
                model=model,
                messages=messages,
                max_tokens=self._config.max_output_tokens,
            )
        except LLMError as exc:
            LOGGER.warning("LLM request failed (status=%s code=%s)", exc.status_code, exc.code)
            self._tg.send_message(chat_id, _format_llm_error(exc))
            return

        final_reply = reply.strip() or "(پاسخ خالی دریافت شد.)"
        self._store.append_message(user_id, "user", clean_text)
        self._store.append_message(user_id, "assistant", final_reply)
        self._store.record_usage(user_id, usage.prompt_tokens, usage.completion_tokens)

        if self._config.show_usage_footer and usage.total_tokens > 0:
            final_reply = f"{final_reply}\n\n— {model} | {usage.total_tokens} tokens"

        self._tg.send_message(chat_id, final_reply)
