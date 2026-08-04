"""Đọc cấu hình từ environment variables."""

import os
from dataclasses import dataclass
from dotenv import load_dotenv

@dataclass
class Settings:
    """Cấu hình LLM provider và credentials."""

    provider: str
    model: str
    openai_api_key: str
    openrouter_api_key: str
    openrouter_base_url: str


def get_settings() -> Settings:
    """Đọc và trả về settings từ environment.

    load_dotenv() được gọi tại đây để tránh side-effect
    khi module bị import trong môi trường test.

    Returns:
        Settings object với các giá trị từ .env.
    """
    load_dotenv()
    return Settings(
        provider=os.environ.get("LLM_PROVIDER", "openai").lower(),
        model=os.environ.get("LLM_MODEL", "gpt-4.1-mini"),
        openai_api_key=os.environ.get("OPENAI_API_KEY", ""),
        openrouter_api_key=os.environ.get("OPENROUTER_API_KEY", ""),
        openrouter_base_url=os.environ.get(
            "OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1"
        ),
    )
