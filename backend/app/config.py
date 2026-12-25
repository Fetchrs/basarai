from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    SUPABASE_URL: str
    SUPABASE_SECRET_KEY: str
    CLERK_ISSUER: str
    CLERK_AUTHORIZED_PARTIES: str
    # Clerk Backend API key; verifies opaque (`oat_...`) Agent tokens. Required in the container.
    CLERK_SECRET_KEY: str = ""
    STORAGE_BUCKET: str = "brand-assets"
    VIDEO_STORAGE_BUCKET: str = "brand-videos"
    ADMIN_EMAILS: str = ""
    # Public URL of the MCP endpoint. Agents' OAuth tokens must name it as their audience.
    MCP_RESOURCE_URL: str = "http://localhost:3001/mcp"
    # Every call to Google goes here. The e2e tests point it at a fake Google.
    GOOGLE_API_URL: str = "https://generativelanguage.googleapis.com"
    # Every call to OpenRouter goes here. The e2e tests point it at a fake OpenRouter.
    OPENROUTER_API_URL: str = "https://openrouter.ai"
    HOST: str = "127.0.0.1"
    PORT: int = 8000
    CORS_ORIGINS: str = "http://localhost:3001,http://127.0.0.1:3001,http://localhost,http://localhost:3000"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )


settings = Settings()
