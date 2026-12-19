"""Entrypoint for the IranRouter Telegram AI Assistant Template."""

from __future__ import annotations

import logging
import signal
import sys
import time

from bot.assistant import AssistantService
from bot.config import ConfigError, load_config
from bot.llm import IranRouterClient
from bot.store import ConversationStore
from bot.telegram import TelegramClient, TelegramError

LOGGER = logging.getLogger("iranrouter-telegram-bot")


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    try:
        config = load_config()
    except ConfigError as exc:
        LOGGER.error("Configuration error: %s", exc)
        return 1

    running = True

    def _stop_handler(_signum, _frame):
        nonlocal running
        LOGGER.info("Shutdown signal received, stopping polling...")
        running = False

    signal.signal(signal.SIGINT, _stop_handler)
    signal.signal(signal.SIGTERM, _stop_handler)

    store = ConversationStore(config.sqlite_path, config.max_history_messages)
    llm = IranRouterClient(
        api_key=config.iranrouter_api_key,
        base_url=config.base_url,
        timeout=config.request_timeout_seconds,
    )
    tg = TelegramClient(token=config.telegram_bot_token)
    service = AssistantService(config=config, store=store, llm=llm, telegram=tg)

    LOGGER.info(
        "Bot started (model=%s, allow_public=%s, allowed_users=%d)",
        config.default_model,
        config.allow_public_bot,
        len(config.allowed_user_ids),
    )

    offset: int | None = None
    try:
        while running:
            try:
                updates = tg.get_updates(offset=offset, poll_timeout=25)
                for update in updates:
                    update_id = update.get("update_id")
                    if isinstance(update_id, int):
                        offset = update_id + 1
                    try:
                        service.handle_update(update)
                    except TelegramError as exc:
                        LOGGER.warning("Failed handling update: %s", exc)
                        if exc.retry_after:
                            time.sleep(min(exc.retry_after, 30))
                    except Exception:
                        LOGGER.exception("Unexpected error while handling update")
            except TelegramError as exc:
                LOGGER.warning("Polling error: %s", exc)
                time.sleep(min(exc.retry_after or 3, 30))
    finally:
        store.close()
        LOGGER.info("Shutdown complete.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
