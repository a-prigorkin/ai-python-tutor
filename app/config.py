"""Application configuration."""

from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.validation import normalize_ollama_url


class Settings(BaseSettings):
    """Runtime settings loaded from environment variables."""

    app_env: str = Field(default="development", alias="APP_ENV")
    app_host: str = Field(default="127.0.0.1", alias="APP_HOST")
    app_port: int = Field(default=8000, alias="APP_PORT")
    database_url: str = Field(default="sqlite:///./python_teacher.db", alias="DATABASE_URL")
    ollama_base_url: str = Field(default="http://localhost:11434", alias="OLLAMA_BASE_URL")
    ollama_model: str = Field(default="qwen3-coder:30b", alias="OLLAMA_MODEL")
    ollama_timeout: int = Field(default=120, ge=1, alias="OLLAMA_TIMEOUT")
    ollama_num_ctx: int = Field(default=8192, ge=1024, alias="OLLAMA_NUM_CTX")
    ollama_keep_alive: str = Field(default="30m", pattern=r"^(?:0|-1|[1-9]\d*(?:ms|s|m|h))$", alias="OLLAMA_KEEP_ALIVE")
    ollama_think: bool = Field(default=False, alias="OLLAMA_THINK")
    python_runner_timeout_seconds: int = Field(default=4, ge=1, le=30, alias="PYTHON_RUNNER_TIMEOUT_SECONDS")
    python_runner_output_limit: int = Field(default=12000, ge=200, le=64000, alias="PYTHON_RUNNER_OUTPUT_LIMIT")
    python_runner_image: str = Field(default="python-teacher-runner:1", alias="PYTHON_RUNNER_IMAGE")

    @field_validator("ollama_base_url")
    @classmethod
    def validate_ollama_url(cls, value: str) -> str:
        return normalize_ollama_url(value)
    default_temperature: float = Field(default=0.2, alias="DEFAULT_TEMPERATURE")
    default_max_tokens: int = Field(default=700, alias="DEFAULT_MAX_TOKENS")
    very_simple_mode: bool = Field(default=True, alias="VERY_SIMPLE_MODE")

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings."""

    return Settings()
