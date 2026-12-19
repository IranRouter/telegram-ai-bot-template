# Deployment Guide (Docker & VPS)

## Docker Compose (recommended)

1. Copy `.env.example` to `.env` and fill in `TELEGRAM_BOT_TOKEN`, `IRANROUTER_API_KEY`, and `ALLOWED_USER_IDS`.
2. Start the bot:
   ```bash
   docker compose up -d --build
   docker compose logs -f
   ```

The container runs as a non-root user (`bot`) with a read-only root filesystem, dropped Linux capabilities (`cap_drop: [ALL]`), `no-new-privileges:true`, a `256m` memory limit, and a persistent `/data` volume for SQLite.

## Backing up SQLite history

```bash
docker compose cp bot:/data/bot.db ./bot-backup.db
```

## Free plan vs Pay-as-you-go

- Free plan keys work with `deepseek/deepseek-v4-flash:free`.
- Pay-as-you-go keys must omit `:free` (e.g. `deepseek/deepseek-v4-flash`). Update both `IRANROUTER_MODEL` and `AVAILABLE_MODELS` in `.env`.

---

<div dir="rtl">

## راهنمای استقرار روی سرور (Docker)

1. فایل `.env.example` را با نام `.env` کپی کنید و مقدارهای `TELEGRAM_BOT_TOKEN`، `IRANROUTER_API_KEY` و `ALLOWED_USER_IDS` را تنظیم کنید.
2. اجرا:
   ```bash
   docker compose up -d --build
   docker compose logs -f
   ```

کانتینر با کاربر غیر root، فایل‌سیستم فقط‌خواندنی، حذف تمام capabilityها، محدودیت حافظه `256m` و volume پایدار `/data` برای SQLite اجرا می‌شود.

- برای جلوگیری از مصرف ناخواسته، برای ربات یک کلید اختصاصی ایران روتر با سقف بودجه روزانه بسازید.

</div>
