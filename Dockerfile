FROM python:3.15-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    SQLITE_PATH=/data/bot.db

WORKDIR /app

RUN groupadd --system bot && useradd --system --gid bot --home-dir /app bot \
    && mkdir -p /data && chown bot:bot /data

COPY bot/ ./bot/
COPY main.py ./main.py

USER bot
STOPSIGNAL SIGTERM

CMD ["python3", "main.py"]
