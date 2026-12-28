from __future__ import annotations

import pytest

from pigeon.settings import (
    DEFAULT_DEV_CREDENTIAL_KEY,
    DEFAULT_DEV_TOKEN,
    DEFAULT_DEV_TOKEN_PEPPER,
    DEFAULT_MEDIA_MAX_BYTES,
    MIN_PRODUCTION_TOKEN_LENGTH,
    Settings,
)

_ENV_VARS = (
    "PIGEON_ENV",
    "PIGEON_TOKENS",
    "PIGEON_MASTER_TOKEN",
    "PIGEON_TOKEN_PEPPER",
    "PIGEON_CREDENTIAL_KEY",
    "PIGEON_PROVIDER",
    "PIGEON_MODELSPECS_DIR",
    "PIGEON_DB_PATH",
    "PIGEON_DB_BACKEND",
    "PIGEON_DATABASE_URL",
    "PIGEON_DB_POOL_MIN",
    "PIGEON_DB_POOL_MAX",
    "PIGEON_DB_POOL_TIMEOUT",
    "PIGEON_MEDIA_MAX_BYTES",
    "PIGEON_INFERENCE_TIMEOUT_S",
    "PIGEON_INFERENCE_MAX_RETRIES",
    "PIGEON_INFERENCE_MAX_CONCURRENCY",
)

FAKE_PROD_TOKEN = "test-token-" + "x" * MIN_PRODUCTION_TOKEN_LENGTH


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in _ENV_VARS:
        monkeypatch.delenv(name, raising=False)


def test_defaults_to_production_and_requires_master():
    with pytest.raises(ValueError, match="PIGEON_MASTER_TOKEN"):
        Settings.from_env()


def test_development_defaults_to_dev_token(monkeypatch):
    monkeypatch.setenv("PIGEON_ENV", "development")
    settings = Settings.from_env()
    assert settings.environment == "development"
    assert settings.bootstrap_tokens == {DEFAULT_DEV_TOKEN: "dev-org"}


def test_inference_settings_accept_zero_retries(monkeypatch):
    monkeypatch.setenv("PIGEON_ENV", "development")
    monkeypatch.setenv("PIGEON_INFERENCE_TIMEOUT_S", "4.5")
    monkeypatch.setenv("PIGEON_INFERENCE_MAX_RETRIES", "0")
    monkeypatch.setenv("PIGEON_INFERENCE_MAX_CONCURRENCY", "3")
    settings = Settings.from_env()
    assert settings.inference_timeout_s == 4.5
    assert settings.inference_max_retries == 0
    assert settings.inference_max_concurrency == 3


@pytest.mark.parametrize(("name", "value"), [
    ("PIGEON_INFERENCE_TIMEOUT_S", "nan"),
    ("PIGEON_INFERENCE_MAX_RETRIES", "4"),
    ("PIGEON_INFERENCE_MAX_CONCURRENCY", "0"),
])
def test_inference_settings_reject_invalid_limits(monkeypatch, name, value):
    monkeypatch.setenv("PIGEON_ENV", "development")
    monkeypatch.setenv(name, value)
    with pytest.raises(ValueError, match=name):
        Settings.from_env()


def test_production_rejects_dev_token(monkeypatch):
    monkeypatch.setenv("PIGEON_MASTER_TOKEN", "x" * 32)
    monkeypatch.setenv("PIGEON_TOKEN_PEPPER", "pepper")
    monkeypatch.setenv("PIGEON_TOKENS", '{"dev-token": "dev-org"}')
    with pytest.raises(ValueError, match="not allowed"):
        Settings.from_env()


def test_production_rejects_dev_token_pepper(monkeypatch):
    monkeypatch.setenv("PIGEON_MASTER_TOKEN", "m" * 32)
    monkeypatch.setenv("PIGEON_TOKEN_PEPPER", DEFAULT_DEV_TOKEN_PEPPER)
    monkeypatch.setenv("PIGEON_TOKENS", f'{{"{FAKE_PROD_TOKEN}": "test-org"}}')
    with pytest.raises(ValueError, match="PIGEON_TOKEN_PEPPER"):
        Settings.from_env()


def test_production_validates_credential_key(monkeypatch):
    monkeypatch.setenv("PIGEON_MASTER_TOKEN", "m" * 32)
    monkeypatch.setenv("PIGEON_TOKEN_PEPPER", "pepper")
    monkeypatch.setenv("PIGEON_TOKENS", f'{{"{FAKE_PROD_TOKEN}": "test-org"}}')
    monkeypatch.setenv("PIGEON_CREDENTIAL_KEY", DEFAULT_DEV_CREDENTIAL_KEY)
    with pytest.raises(ValueError, match="PIGEON_CREDENTIAL_KEY"):
        Settings.from_env()

    monkeypatch.setenv("PIGEON_CREDENTIAL_KEY", "too-short")
    with pytest.raises(ValueError, match="PIGEON_CREDENTIAL_KEY"):
        Settings.from_env()

    monkeypatch.setenv("PIGEON_CREDENTIAL_KEY", "k" * 32)
    assert Settings.from_env().credential_key == "k" * 32


def test_master_token_cannot_match_bootstrap_secret(monkeypatch):
    shared = "m" * 32
    monkeypatch.setenv("PIGEON_ENV", "development")
    monkeypatch.setenv("PIGEON_MASTER_TOKEN", shared)
    monkeypatch.setenv("PIGEON_TOKENS", f'{{"{shared}": "test-org"}}')
    with pytest.raises(ValueError, match="must not match"):
        Settings.from_env()


def test_production_rejects_short_token(monkeypatch):
    monkeypatch.setenv("PIGEON_MASTER_TOKEN", "x" * 32)
    monkeypatch.setenv("PIGEON_TOKEN_PEPPER", "pepper")
    monkeypatch.setenv("PIGEON_TOKENS", '{"short-test-token": "test-org"}')
    with pytest.raises(ValueError, match="shorter than"):
        Settings.from_env()


def test_production_accepts_strong_token(monkeypatch):
    monkeypatch.setenv("PIGEON_MASTER_TOKEN", "m" * 32)
    monkeypatch.setenv("PIGEON_TOKEN_PEPPER", "pepper")
    monkeypatch.setenv("PIGEON_TOKENS", f'{{"{FAKE_PROD_TOKEN}": "test-org"}}')
    settings = Settings.from_env()
    assert settings.environment == "production"
    assert settings.bootstrap_tokens == {FAKE_PROD_TOKEN: "test-org"}


def test_development_allows_short_token(monkeypatch):
    monkeypatch.setenv("PIGEON_ENV", "development")
    monkeypatch.setenv("PIGEON_TOKENS", '{"short": "test-org"}')
    assert Settings.from_env().bootstrap_tokens == {"short": "test-org"}


def test_unknown_environment_rejected(monkeypatch):
    monkeypatch.setenv("PIGEON_ENV", "prod")
    monkeypatch.setenv("PIGEON_TOKENS", f'{{"{FAKE_PROD_TOKEN}": "test-org"}}')
    monkeypatch.setenv("PIGEON_MASTER_TOKEN", "m" * 32)
    monkeypatch.setenv("PIGEON_TOKEN_PEPPER", "pepper")
    with pytest.raises(ValueError, match="PIGEON_ENV must be one of"):
        Settings.from_env()


def test_media_max_bytes_default_and_override(monkeypatch):
    monkeypatch.setenv("PIGEON_ENV", "development")
    assert Settings.from_env().media_max_bytes == DEFAULT_MEDIA_MAX_BYTES
    monkeypatch.setenv("PIGEON_MEDIA_MAX_BYTES", "2048")
    assert Settings.from_env().media_max_bytes == 2048


def test_media_max_bytes_rejected(monkeypatch):
    monkeypatch.setenv("PIGEON_ENV", "development")
    for raw in ("0", "-1", "nope"):
        monkeypatch.setenv("PIGEON_MEDIA_MAX_BYTES", raw)
        with pytest.raises(ValueError, match="PIGEON_MEDIA_MAX_BYTES"):
            Settings.from_env()


def test_database_url_auto_selects_postgres(monkeypatch):
    monkeypatch.setenv("PIGEON_ENV", "development")
    monkeypatch.setenv(
        "PIGEON_DATABASE_URL", "postgresql://pigeon:pigeon@127.0.0.1:5433/pigeon"
    )
    settings = Settings.from_env()
    assert settings.db_backend == "postgres"
    assert settings.database_url is not None


def test_database_url_bad_scheme_rejected(monkeypatch):
    monkeypatch.setenv("PIGEON_ENV", "development")
    monkeypatch.setenv("PIGEON_DATABASE_URL", "postgre://pigeon@127.0.0.1/pigeon")
    with pytest.raises(ValueError, match="PIGEON_DATABASE_URL must start with"):
        Settings.from_env()


def test_database_url_bad_scheme_rejected_with_explicit_backend(monkeypatch):
    monkeypatch.setenv("PIGEON_ENV", "development")
    monkeypatch.setenv("PIGEON_DB_BACKEND", "postgres")
    monkeypatch.setenv("PIGEON_DATABASE_URL", "mysql://pigeon@127.0.0.1/pigeon")
    with pytest.raises(ValueError, match="PIGEON_DATABASE_URL must start with"):
        Settings.from_env()


def test_db_pool_settings_defaults_and_validation(monkeypatch):
    monkeypatch.setenv("PIGEON_ENV", "development")
    defaults = Settings.from_env()
    assert defaults.db_pool_min == 1
    assert defaults.db_pool_max == 10
    assert defaults.db_pool_timeout == 30.0

    monkeypatch.setenv("PIGEON_DB_POOL_MIN", "2")
    monkeypatch.setenv("PIGEON_DB_POOL_MAX", "8")
    monkeypatch.setenv("PIGEON_DB_POOL_TIMEOUT", "12.5")
    custom = Settings.from_env()
    assert custom.db_pool_min == 2
    assert custom.db_pool_max == 8
    assert custom.db_pool_timeout == 12.5

    monkeypatch.setenv("PIGEON_DB_POOL_MIN", "5")
    monkeypatch.setenv("PIGEON_DB_POOL_MAX", "2")
    with pytest.raises(ValueError, match="PIGEON_DB_POOL_MAX"):
        Settings.from_env()

    monkeypatch.setenv("PIGEON_DB_POOL_MIN", "1")
    monkeypatch.setenv("PIGEON_DB_POOL_MAX", "5")
    for raw in ("0", "-1", "nan", "inf", "nope"):
        monkeypatch.setenv("PIGEON_DB_POOL_TIMEOUT", raw)
        with pytest.raises(ValueError, match="PIGEON_DB_POOL_TIMEOUT"):
            Settings.from_env()


@pytest.mark.parametrize("environment", ["development", "production"])
@pytest.mark.parametrize(
    "raw",
    [
        "not json",
        "[]",
        "{}",
        '{"": "org"}',
        '{"token": ""}',
        '{"token": 1}',
        f'{{" {FAKE_PROD_TOKEN}": "test-org"}}',
        f'{{"{FAKE_PROD_TOKEN} x": "test-org"}}',
    ],
)
def test_malformed_tokens_rejected(monkeypatch, environment, raw):
    monkeypatch.setenv("PIGEON_ENV", environment)
    monkeypatch.setenv("PIGEON_TOKENS", raw)
    with pytest.raises(ValueError):
        Settings.from_env()
