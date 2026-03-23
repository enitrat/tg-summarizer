from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

SummarizerProvider = Literal["claude-code-cli", "gemini"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
    )

    telegram_api_id: int
    telegram_api_hash: str
    telegram_string_session: str | None = None

    summarizer_provider: SummarizerProvider = "claude-code-cli"
    claude_model: str | None = None
    claude_timeout_seconds: int = 1800

    google_api_key: str | None = None
    gemini_model: str = "gemini-3-flash-preview"
    max_tokens: int = 8192

    session_name: str = "telegram_summarizer"
    session_dir: Path = Path.home() / ".telegram_summarizer"

    message_fetch_limit: int = 10000
    debug: bool = False

    def get_session_path(self) -> Path:
        self.session_dir.mkdir(parents=True, exist_ok=True)
        return self.session_dir / self.session_name


settings = Settings()
