# Contributing

Thanks for helping improve the IranRouter Telegram AI Bot Template!

1. Keep the core runtime zero-dependency (Python 3.12 stdlib) unless a dependency brings clear value.
2. Add or update offline unit tests in `tests/` for every new feature or bug fix.
3. Never commit secrets, `.env`, or real tokens.
4. Use **«ایران روتر»** with a regular space (no zero-width non-joiner) in Persian docs.
5. Run checks locally before opening a PR:
   ```bash
   python3 -m py_compile main.py bot/*.py tests/*.py
   python3 -m unittest discover -s tests -v
   ```
