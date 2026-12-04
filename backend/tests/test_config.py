import pytest
from pydantic import ValidationError

from app.core.config import DEFAULT_SECRET_KEY, Settings


def test_settings_defaults_are_safe() -> None:
    s = Settings(_env_file=None)
    assert s.DEBUG is False
    assert s.SQL_ECHO is False


@pytest.mark.parametrize("environment", ["production", "staging", "Production"])
def test_non_development_rejects_default_secret(environment: str) -> None:
    with pytest.raises(ValidationError, match="SECRET_KEY"):
        Settings(
            _env_file=None,
            ENVIRONMENT=environment,
            SECRET_KEY=DEFAULT_SECRET_KEY,
            DEBUG=False,
        )


def test_non_development_rejects_short_secret() -> None:
    with pytest.raises(ValidationError, match="32"):
        Settings(
            _env_file=None,
            ENVIRONMENT="production",
            SECRET_KEY="short-secret-key",
            DEBUG=False,
        )


def test_non_development_rejects_debug_true() -> None:
    with pytest.raises(ValidationError, match="DEBUG"):
        Settings(
            _env_file=None,
            ENVIRONMENT="production",
            SECRET_KEY="a" * 32,
            DEBUG=True,
        )


def test_non_development_accepts_valid_config() -> None:
    s = Settings(
        _env_file=None,
        ENVIRONMENT="production",
        SECRET_KEY="a" * 32,
        DEBUG=False,
    )
    assert s.ENVIRONMENT == "production"
    assert s.DEBUG is False


def test_cors_origins_parses_json_and_csv() -> None:
    s_json = Settings(
        _env_file=None,
        BACKEND_CORS_ORIGINS='["http://localhost:3000", "https://app.eventdesk.dev"]',
    )
    assert s_json.BACKEND_CORS_ORIGINS == [
        "http://localhost:3000",
        "https://app.eventdesk.dev",
    ]

    s_csv = Settings(
        _env_file=None,
        BACKEND_CORS_ORIGINS="http://localhost:3000, https://app.eventdesk.dev",
    )
    assert s_csv.BACKEND_CORS_ORIGINS == [
        "http://localhost:3000",
        "https://app.eventdesk.dev",
    ]


def test_redis_and_celery_urls_derived_with_password() -> None:
    s = Settings(
        _env_file=None,
        REDIS_HOST="redis.internal",
        REDIS_PORT=6380,
        REDIS_PASSWORD="p@ss:word%",
    )
    assert s.REDIS_URL == "redis://:p%40ss%3Aword%25@redis.internal:6380/0"
    assert s.CELERY_BROKER_URL == "redis://:p%40ss%3Aword%25@redis.internal:6380/0"
    assert s.CELERY_RESULT_BACKEND == "redis://:p%40ss%3Aword%25@redis.internal:6380/1"
