from functools import lru_cache

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file="../.env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "OpsPilot API"
    app_env: str = "development"
    api_v1_prefix: str = "/api/v1"
    secret_key: str = "development-only-change-this-secret-before-deploying"
    access_token_expire_minutes: int = 30
    database_url: str = "sqlite:///./opspilot.db"
    cors_origins: list[str] = ["http://localhost:3000"]
    ai_provider: str = "rules"
    ai_api_base_url: str | None = None
    ai_api_key: str | None = None
    ai_model: str = "gpt-4o-mini"
    rag_enabled: bool = True
    rag_top_k: int = Field(default=4, ge=1, le=10)
    vector_db_path: str = "./data/chroma"
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    alertmanager_webhook_token: str | None = None
    rate_limit_auth_per_minute: int = Field(default=20, ge=1, le=10000)
    rate_limit_api_per_minute: int = Field(default=600, ge=1, le=100000)

    @model_validator(mode="after")
    def validate_production_settings(self):
        if self.app_env.lower() == "production":
            if len(self.secret_key) < 32 or self.secret_key.startswith("development-only") or self.secret_key.startswith("replace-with"):
                raise ValueError("SECRET_KEY must be a unique random value of at least 32 characters in production")
            if not self.database_url.startswith("postgresql"):
                raise ValueError("Production deployments must use PostgreSQL")
            if not self.cors_origins or any(origin == "*" for origin in self.cors_origins):
                raise ValueError("Production CORS_ORIGINS must list explicit trusted origins")
        return self

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
