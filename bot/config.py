"""Конфигурация приложения, читаемая из переменных окружения (.env)."""

from __future__ import annotations

from enum import Enum
from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class PostgresSSLMode(str, Enum):
    """Режим SSL для подключения к PostgreSQL."""

    DISABLE = "disable"  # локальный PG внутри compose-сети
    REQUIRE = "require"  # Supabase / облачный PG без проверки сертификата
    VERIFY_FULL = "verify-full"  # строгая проверка сертификата (корневой CA)


class Settings(BaseSettings):
    """Настройки приложения.

    Загружаются из переменных окружения или файла .env.
    """

    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Telegram
    bot_token: str = Field(..., description="Токен бота от @BotFather")

    # PostgreSQL
    postgres_dsn: str = Field(..., description="Connection string PostgreSQL (Supabase)")
    postgres_ssl: PostgresSSLMode = Field(
        default=PostgresSSLMode.REQUIRE,
        description="Режим SSL для PostgreSQL",
    )
    auto_apply_schema: bool = Field(
        default=True,
        description="Применять schema.sql автоматически при старте",
    )

    # Scheduler
    timezone_default: str = Field(
        default="Europe/Moscow",
        description="Часовой пояс по умолчанию для новых пользователей",
    )

    # Монетизация
    stars_price_xtr: int = Field(default=799, description="Цена Premium в Telegram Stars")
    premium_period_days: int = Field(default=30, description="Длительность Premium-подписки, дней")
    free_tier_contacts_limit: int = Field(default=2, description="Лимит контактов на Free")

    # GigaChat (Сбер) — генерация поздравлений через LLM
    gigachat_authorization_key: str | None = Field(
        default=None,
        description="Ключ авторизации GigaChat (из developers.sber.ru)",
    )
    gigachat_model: str = Field(
        default="GigaChat-Pro",
        description="Модель GigaChat (GigaChat-Pro / GigaChat / GigaChat-Max)",
    )
    gigachat_timeout_sec: float = Field(default=20.0, description="Таймаут запроса к GigaChat, сек")
    gigachat_max_tokens: int = Field(default=500, description="Лимит токенов в ответе GigaChat")
    gigachat_scope: str = Field(
        default="GIGACHAT_API_PERS",
        description="OAuth scope (GIGACHAT_API_CORP для юрлиц / GIGACHAT_API_PERS для физлиц)",
    )
    gigachat_regenerations_limit: int = Field(
        default=3,
        description="Лимит нажатий «Ещё вариант» на контакт в день",
    )

    @field_validator("timezone_default")
    @classmethod
    def _validate_tz(cls, v: str) -> str:
        from zoneinfo import available_timezones

        if v not in available_timezones():
            raise ValueError(f"Неизвестный часовой пояс: {v}")
        return v


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Возвращает синглтон настроек."""
    return Settings()  # type: ignore[call-arg]
