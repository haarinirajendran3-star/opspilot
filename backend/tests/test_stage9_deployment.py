import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_production_settings_accept_strong_secret_postgres_and_explicit_cors():
    settings = Settings(
        app_env="production",
        secret_key="s" * 48,
        database_url="postgresql+psycopg://user:pass@db:5432/opspilot",
        cors_origins=["https://opspilot.example.com"],
    )
    assert settings.app_env == "production"


@pytest.mark.parametrize(
    "overrides",
    [
        {"secret_key": "development-only-change-this-secret-before-deploying"},
        {"database_url": "sqlite:///./opspilot.db"},
        {"cors_origins": ["*"]},
    ],
)
def test_production_settings_reject_unsafe_configuration(overrides):
    values = {
        "app_env": "production",
        "secret_key": "s" * 48,
        "database_url": "postgresql+psycopg://user:pass@db:5432/opspilot",
        "cors_origins": ["https://opspilot.example.com"],
    }
    values.update(overrides)
    with pytest.raises(ValidationError):
        Settings(**values)
