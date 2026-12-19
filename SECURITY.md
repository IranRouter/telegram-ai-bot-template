# Security Policy

- Never commit `.env`, SQLite `*.db` files, real `ir-...` keys, or Telegram bot tokens.
- Keep `ALLOWED_USER_IDS` populated (fail-closed default) unless you intentionally want a public bot with strict daily token budgets.
- Create a dedicated IranRouter API key with a daily budget cap for every deployed bot.
- Report security vulnerabilities privately to `contact@iranrouter.com`.
