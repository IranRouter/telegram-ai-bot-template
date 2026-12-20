<p align="center">
  <a href="https://iranrouter.github.io/"><img src="./assets/icon.svg" alt="IranRouter Telegram AI Bot" width="64" height="64"></a>
</p>

# IranRouter Telegram AI Bot Template

A secure, production-ready, **zero-dependency** Telegram AI assistant template powered by [IranRouter](https://iranrouter.com/en?utm_source=github&utm_medium=referral&utm_campaign=evergreen-telegram-bot-template&utm_content=readme-intro-en) — the official Iranian AI API gateway (`iranrouter.com`). One `ir-` key, 570+ models (GPT, Claude, Gemini, DeepSeek, and more), and Rial billing with no foreign card required.

## Architecture

```mermaid
flowchart LR
    U[Telegram User] --> TG[Telegram Bot API]
    TG --> BOT["AssistantService (main.py)"]
    BOT --> G["AccessGuard + RateLimiter"]
    BOT --> DB["SQLite Store (history, prefs, daily budget)"]
    BOT --> IR["IranRouter API (/v1/chat/completions)"]
```

## Features

- **Zero external runtime dependencies** (Python 3.12 stdlib) — immune to proxy issues and minimal CVE surface
- **Persistent SQLite memory** (WAL mode, thread-safe, parameterized queries)
- **Inline model switcher (`/model`)** strictly checked against `AVAILABLE_MODELS`
- **Built-in personas (`/persona`)** (`default`, `coder`, `translator`, `concise`, `teacher`, or custom text up to 500 chars)
- **Cost & abuse guardrails:** fail-closed `ALLOWED_USER_IDS`, sliding-window rate limiter, daily per-user token budget, input length cap, and HTTPS enforcement
- **Secret redaction:** never logs `TELEGRAM_BOT_TOKEN` or `IRANROUTER_API_KEY`
- **Hardened Docker setup:** non-root user, `read_only: true`, `cap_drop: [ALL]`, `no-new-privileges:true`, `256m` memory limit

## Bot commands

| Command | Description |
|---|---|
| `/start` | Welcome message and active model |
| `/help` | Command list |
| `/model` | Inline keyboard to switch allowed models |
| `/persona [name\|text]` | View or change assistant persona |
| `/reset` / `/new` | Clear your conversation history |
| `/usage` | Today's token usage vs daily budget (UTC) |
| `/id` | Show your Telegram numeric ID (for `ALLOWED_USER_IDS`) |

## Quickstart (3 minutes)

1. Create a bot via `@BotFather` and get `TELEGRAM_BOT_TOKEN`.
2. Create an `ir-...` key at [iranrouter.com](https://iranrouter.com/en?utm_source=github&utm_medium=referral&utm_campaign=evergreen-telegram-bot-template&utm_content=readme-key-en) (set a daily budget cap).
3. Copy `.env.example` to `.env` and fill in your values:
   ```bash
   cp .env.example .env
   ```
4. Run locally or with Docker:
   ```bash
   # Local Python 3.12+
   set -a && source .env && set +a
   python3 main.py

   # Or Docker Compose
   docker compose up -d --build
   ```

## Tests & CI (100% offline, zero cost)

Default CI ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) runs `gitleaks` (catching both `ir-` keys and Telegram bot tokens), `py_compile`, offline `unittest`, YAML validation, `ruff`, and a `docker build` check without making any API calls.

```bash
python3 -m unittest discover -s tests -v
```

## Guides & Related Links

- [Deployment Guide (Docker & VPS)](docs/deployment.md)
- [Customization Guide](docs/customization.md)
- [IranRouter Quickstart](https://iranrouter.com/en/docs/quickstart?utm_source=github&utm_medium=referral&utm_campaign=evergreen-telegram-bot-template&utm_content=readme-quickstart-en)
- [IranRouter Models](https://iranrouter.com/en/models?utm_source=github&utm_medium=referral&utm_campaign=evergreen-telegram-bot-template&utm_content=readme-models-en)
- [API Examples (Python, Node, Go)](https://github.com/IranRouter/examples)
- [AI Coding Tools Setup](https://github.com/IranRouter/ai-coding-setup)

---

<div dir="rtl">

## قالب ربات دستیار هوش مصنوعی تلگرام (ربات اتوماتیک تلگرام با ایران روتر)

یک قالب امن، سبک و آماده استقرار برای **ساخت ربات تلگرام هوش مصنوعی** و **ربات دستیار اتوماتیک تلگرام** متصل به درگاه رسمی [ایران روتر](https://iranrouter.com/fa?utm_source=github&utm_medium=referral&utm_campaign=evergreen-telegram-bot-template&utm_content=readme-intro-fa) (`iranrouter.com`) — فقط با یک کلید `ir-`، دسترسی به مدل‌های GPT، Claude، Gemini و DeepSeek و پرداخت ریالی (بدون کارت ارزی).

### کاربردهای آماده این ربات دستیار

- **دستیار شخصی روزمره:** پاسخ‌گویی به سؤال‌ها با حافظه گفت‌وگو و تغییر سریع شخصیت (`/persona`)
- **ربات اتوماتیک پشتیبانی و پاسخ‌گویی:** تنظیم دستورالعمل اختصاصی برای پاسخ‌دهی به کاربران تیم یا فروشگاه با سقف مصرف کنترل‌شده
- **دستیار برنامه‌نویسی و ترجمه:** استفاده از حالت‌های آماده `coder` و `translator` در موبایل و دسکتاپ
- **ربات تیمی با کنترل هزینه:** تعیین لیست کاربران مجاز (`ALLOWED_USER_IDS`) و سقف مصرف روزانه توکن (`/usage`) برای مدیریت دقیق بودجه

### ویژگی‌های کلیدی

- **بدون وابستگی خارجی در زمان اجرا** (فقط کتابخانه استاندارد Python 3.12)
- **حافظه پایدار SQLite** با محدودیت پنجره گفت‌وگو و دستور `/reset`
- **تغییر مدل با دکمه شیشه‌ای (`/model`)** با اعتبارسنجی دقیق لیست مدل‌های مجاز
- **شخصیت‌های آماده (`/persona`):** `default`، `coder`، `translator`، `concise`، `teacher` یا دستورالعمل دلخواه
- **محافظت کامل از هزینه و امنیت:** لیست مجاز کاربران (`ALLOWED_USER_IDS`)، محدودیت نرخ درخواست (Rate Limit)، سقف مصرف توکن روزانه به ازای هر کاربر (`/usage`)، حذف خودکار توکن و کلید API از خطاها و لاگ‌ها
- **Dockerfile و Docker Compose امن‌شده:** کاربر غیر root، فایل‌سیستم فقط‌خواندنی و `cap_drop: [ALL]`

### شروع سریع (در ۳ دقیقه)

1. از `@BotFather` توکن ربات تلگرام را بگیرید.
2. از [iranrouter.com](https://iranrouter.com/fa?utm_source=github&utm_medium=referral&utm_campaign=evergreen-telegram-bot-template&utm_content=readme-key-fa) یک کلید `ir-...` با سقف بودجه روزانه بسازید.
3. فایل `.env.example` را با نام `.env` کپی و تکمیل کنید و با Docker بالا بیاورید:
   ```bash
   cp .env.example .env
   docker compose up -d --build
   ```

### سؤال‌های پرتکرار (FAQ)

- **آیا برای شروع نیاز به کارت ارزی یا اشتراک دلاری دارم؟**
  خیر؛ در **ایران روتر** کیف پول را ریالی شارژ می‌کنید و حتی برای تست اولیه می‌توانید از مدل رایگان `deepseek/deepseek-v4-flash:free` استفاده کنید.
- **چطور از مصرف ناخواسته یا استفاده افراد ناشناس جلوگیری کنم؟**
  به‌صورت پیش‌فرض ربات فقط به کاربران داخل `ALLOWED_USER_IDS` پاسخ می‌دهد و علاوه بر آن محدودیت تعداد پیام در دقیقه (`RATE_LIMIT_PER_MINUTE`) و سقف روزانه توکن (`DAILY_USER_TOKEN_BUDGET`) دارد.
- **آیا می‌توانم مدل ربات را بدون تغییر کد عوض کنم؟**
  بله؛ فهرست مدل‌های مجاز را در `AVAILABLE_MODELS` فایل `.env` بنویسید و داخل تلگرام با دستور `/model` مدل را تغییر دهید.

### مستندات و لینک‌های رسمی

- [راهنمای استقرار روی سرور (Docker)](docs/deployment.md)
- [راهنمای شخصی‌سازی مدل‌ها و شخصیت‌ها](docs/customization.md)
- [شروع سریع فارسی ایران روتر](https://iranrouter.com/fa/docs/quickstart?utm_source=github&utm_medium=referral&utm_campaign=evergreen-telegram-bot-template&utm_content=readme-quickstart-fa)
- [فهرست مدل‌های ایران روتر](https://iranrouter.com/fa/models?utm_source=github&utm_medium=referral&utm_campaign=evergreen-telegram-bot-template&utm_content=readme-models-fa)
- [نمونه‌کدهای API (Python، Node، Go)](https://github.com/IranRouter/examples)
- [تنظیم ابزارهای کدنویسی (Cursor، Claude Code، opencode)](https://github.com/IranRouter/ai-coding-setup)

تنها وب‌سایت رسمی برند ایران روتر **iranrouter.com** است.

</div>

## Contributing & Security

See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md).

## License

MIT. See [LICENSE](LICENSE).
