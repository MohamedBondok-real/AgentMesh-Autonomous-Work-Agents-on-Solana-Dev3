from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    # Vercel instances have ephemeral storage. Use PostgreSQL for persistent task data.
    database_url: str = "sqlite:////tmp/agentmesh.db"

    # LLM provider: auto | gemini | openai. Auto prefers Gemini when configured.
    llm_provider: str = "auto"
    google_api_key: str = ""
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    openai_api_key: str = ""
    openai_model: str = "gpt-4.1-mini"

    firecrawl_api_key: str = ""
    firecrawl_base_url: str = "https://api.firecrawl.dev"
    cors_origins: str = "http://localhost:5173"
    max_workflow_steps: int = 15
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

settings = Settings()


def active_llm_provider() -> str | None:
    """Resolve the configured provider without making a billable API request."""
    requested = settings.llm_provider.strip().lower()
    has_gemini = bool(settings.google_api_key or settings.gemini_api_key)
    has_openai = bool(settings.openai_api_key)

    if requested == "gemini":
        return "gemini" if has_gemini else None
    if requested == "openai":
        return "openai" if has_openai else None
    if requested != "auto":
        return None
    if has_gemini:
        return "gemini"
    if has_openai:
        return "openai"
    return None
