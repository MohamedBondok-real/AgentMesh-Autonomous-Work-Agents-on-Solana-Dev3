from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    # Vercel instances have ephemeral storage. Use PostgreSQL for persistent task data.
    # /tmp is only a temporary fallback so the API can start before DATABASE_URL is configured.
    database_url: str = "sqlite:////tmp/agentmesh.db"
    openai_api_key: str = ""
    openai_model: str = "gpt-4.1-mini"
    firecrawl_api_key: str = ""
    firecrawl_base_url: str = "https://api.firecrawl.dev"
    cors_origins: str = "http://localhost:5173"
    max_workflow_steps: int = 15
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

settings = Settings()
