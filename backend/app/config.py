import os
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parent.parent / ".env",
        env_file_encoding="utf-8",
    )

    APP_NAME: str = "Report Generator"
    DEBUG: bool = True

    # Database
    DATABASE_URL: str = "sqlite:///./report_generator.db"

    # File storage
    BASE_DIR: Path = Path(__file__).resolve().parent.parent
    UPLOAD_DIR: Path = BASE_DIR / "uploads"
    OUTPUT_DIR: Path = BASE_DIR / "outputs"
    TEMPLATE_DIR: Path = BASE_DIR / "templates"

    # Celery (optional, falls back to sync if not configured)
    CELERY_BROKER_URL: str = "redis://localhost:6379/0"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/0"
    USE_CELERY: bool = False  # Set True when Redis is available

    # Default user (before auth is implemented)
    DEFAULT_USER_ID: int = 1

    # LLM Provider: "bedrock" or "vertex"
    LLM_PROVIDER: str = "bedrock"

    # AWS Bedrock
    AWS_REGION: str = "us-ast-1"
    AWS_ACCESS_KEY_ID: str = ""
    AWS_SECRET_ACCESS_KEY: str = ""
    BEDROCK_MODEL_ID: str = "anthropic.claude-sonnet-4-20250514-v1:0"

    # Google Vertex AI
    GCP_PROJECT_ID: str = ""
    GCP_LOCATION: str = "us-central1"
    VERTEX_MODEL_ID: str = "gemini-2.0-flash"
    GOOGLE_APPLICATION_CREDENTIALS: str = ""

    # Per-Agent LLM overrides (provider and model per agent)
    DATA_AGENT_PROVIDER: str = ""
    DATA_AGENT_MODEL: str = ""
    CONTENT_AGENT_PROVIDER: str = ""
    CONTENT_AGENT_MODEL: str = ""
    TEMPLATE_AGENT_PROVIDER: str = ""
    TEMPLATE_AGENT_MODEL: str = ""

    # Design Agent
    DESIGN_AGENT_ENABLED: bool = True
    DESIGN_AGENT_LEVEL: str = ""  # off, minimal, standard, full
    DESIGN_AGENT_PROVIDER: str = ""       # full level only
    DESIGN_AGENT_MODEL: str = ""

    # Crawl4AI sidecar (optional: JS rendering for web scraping)
    CRAWL4AI_URL: str = ""  # e.g., "http://crawl4ai:11235"

    # LLM Common
    LLM_MAX_TOKENS: int = 8192
    LLM_TEMPERATURE: float = 0.3


settings = Settings()

# Ensure directories exist
settings.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
settings.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
settings.TEMPLATE_DIR.mkdir(parents=True, exist_ok=True)
