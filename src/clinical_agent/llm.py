"""Factory function tạo LLM client."""

from langchain_openai import ChatOpenAI

from clinical_agent.config import get_settings


def create_llm() -> ChatOpenAI:
    """Tạo LLM client dựa trên LLM_PROVIDER trong .env.

    Hỗ trợ:
        - openai: Dùng OpenAI API trực tiếp.
        - openrouter: Dùng OpenRouter với base_url tuỳ chỉnh.

    Returns:
        ChatOpenAI instance đã cấu hình.

    Raises:
        ValueError: Nếu provider không hợp lệ hoặc thiếu API key.
    """
    settings = get_settings()

    if settings.provider == "openai":
        if not settings.openai_api_key:
            raise ValueError(
                "OPENAI_API_KEY chưa được đặt. "
                "Copy .env.example thành .env và điền API key."
            )
        return ChatOpenAI(
            model=settings.model,
            api_key=settings.openai_api_key,
            temperature=0,
        )

    if settings.provider == "openrouter":
        if not settings.openrouter_api_key:
            raise ValueError(
                "OPENROUTER_API_KEY chưa được đặt. "
                "Copy .env.example thành .env và điền API key."
            )
        return ChatOpenAI(
            model=settings.model,
            api_key=settings.openrouter_api_key,
            base_url=settings.openrouter_base_url,
            temperature=0,
        )

    raise ValueError(
        f"LLM_PROVIDER='{settings.provider}' không hợp lệ. "
        "Chỉ hỗ trợ 'openai' hoặc 'openrouter'."
    )
