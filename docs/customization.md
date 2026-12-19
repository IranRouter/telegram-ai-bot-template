# Customization Guide

## Adding models to `/model`

Edit `AVAILABLE_MODELS` in `.env` (comma-separated exact IDs from [iranrouter.com/en/models](https://iranrouter.com/en/models?utm_source=github&utm_medium=referral&utm_campaign=evergreen-telegram-bot-template&utm_content=custom-models-en)). Telegram limits `callback_data` to 64 bytes, so model IDs longer than 58 bytes are skipped automatically in the inline keyboard.

## Adding or editing personas

Update the `PERSONAS` dictionary in [`bot/assistant.py`](../bot/assistant.py) and add a test in `tests/test_bot.py`. Users can also set a temporary custom persona with:

```text
/persona Answer only in Persian with bullet points.
```

## Switching to the official OpenAI SDK

`bot/llm.py` uses Python's standard library for zero external dependencies and minimal CVE surface. To use the official `openai` SDK instead, implement a class with `.chat(model=..., messages=..., max_tokens=...) -> (str, Usage)` and pass it to `AssistantService`.

---

<div dir="rtl">

## راهنمای شخصی‌سازی ربات

- **افزودن مدل‌های جدید:** شناسه‌های دقیق را از [فهرست مدل‌های ایران روتر](https://iranrouter.com/fa/models?utm_source=github&utm_medium=referral&utm_campaign=evergreen-telegram-bot-template&utm_content=custom-models-fa) در متغیر `AVAILABLE_MODELS` فایل `.env` قرار دهید.
- **افزودن شخصیت (Persona) جدید:** دیکشنری `PERSONAS` در `bot/assistant.py` را ویرایش کنید. کاربران با `/persona coder` یا متن دلخواه می‌توانند حالت دستیار را تغییر دهند.

</div>
