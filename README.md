# Telegram Summarizer

Summarize Telegram chats with Gemini from your own account.

## Getting Started

1. `uv sync`
2. `cp .env.example .env`
3. Fill in `TELEGRAM_API_ID` and `TELEGRAM_API_HASH`.
4. Default processing uses local `claude` CLI; set `SUMMARIZER_PROVIDER=gemini` and `GOOGLE_API_KEY` only if you want Gemini.
5. Run `uv run telegram-summarizer run` and complete Telegram login on first use.
6. In Telegram, send `/summarize`, `/summarize 3D`, or `/summarize 3D focus on tools`.
7. Use `uv run telegram-summarizer summarize` to pick a chat and save a local summary.
8. Use `--provider gemini` or `--model ...` to override the default backend for a run.
9. Use `uv run telegram-summarizer generate-session` to print `TELEGRAM_STRING_SESSION` for headless use.
