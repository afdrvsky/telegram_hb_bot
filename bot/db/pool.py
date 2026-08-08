"""Управление пулом соединений PostgreSQL (asyncpg).

Для локального PostgreSQL prepared statements работают корректно.
Для Supabase Supavisor нужно statement_cache_size=0, но мы больше
его не используем — мигрируем на локальный PG в docker-compose.
"""

from __future__ import annotations

import asyncio
import ssl
from pathlib import Path
from typing import Any

import asyncpg
import structlog

from bot.config import PROJECT_ROOT, PostgresSSLMode, Settings, get_settings

_log = structlog.get_logger(__name__)

_pool: asyncpg.Pool | None = None


def _build_pool_kwargs(settings: Settings) -> dict[str, Any]:
    """Формирует kwargs для asyncpg.create_pool на основе настроек."""
    kwargs: dict[str, Any] = {
        "dsn": settings.postgres_dsn,
        "min_size": 1,
        "max_size": 5,
        "command_timeout": 30,
        "timeout": 15,
    }

    if settings.postgres_ssl == PostgresSSLMode.VERIFY_FULL:
        ca_path = PROJECT_ROOT / "data" / "prod-ca-2021.crt"
        if not ca_path.is_file():
            raise RuntimeError(
                f"POSTGRES_SSL=verify-full, но CA-сертификат не найден: {ca_path}. "
                "Положите prod-ca-2021.crt в data/ или используйте POSTGRES_SSL=require."
            )
        ctx = ssl.create_default_context(cafile=str(ca_path))
        ctx.check_hostname = True
        ctx.verify_mode = ssl.CERT_REQUIRED
        kwargs["ssl"] = ctx
    elif settings.postgres_ssl == PostgresSSLMode.REQUIRE:
        kwargs["ssl"] = "require"
    else:
        kwargs["ssl"] = "disable"

    return kwargs


async def create_pool(settings: Settings | None = None) -> asyncpg.Pool:
    """Создаёт глобальный пул соединений.

    Args:
        settings: Настройки приложения. Если None — берутся из get_settings().

    Returns:
        Пул соединений asyncpg.

    Raises:
        RuntimeError: Если пул уже создан.
        asyncpg.PostgresError: При ошибке подключения.
    """
    global _pool
    if _pool is not None:
        raise RuntimeError("Пул соединений уже создан")

    settings = settings or get_settings()

    _log.info(
        "postgres_connecting",
        ssl_mode=settings.postgres_ssl.value,
        auto_apply_schema=settings.auto_apply_schema,
    )

    pool_kwargs = _build_pool_kwargs(settings)
    _pool = await asyncpg.create_pool(**pool_kwargs)
    assert _pool is not None, "asyncpg.create_pool вернул None"
    _log.info("postgres_pool_created")

    if settings.auto_apply_schema:
        await _apply_schema(_pool)

    return _pool


async def get_pool() -> asyncpg.Pool:
    """Возвращает текущий пул соединений.

    Raises:
        RuntimeError: Если пул не создан.
    """
    if _pool is None:
        raise RuntimeError("Пул соединений не создан. Вызовите create_pool() сначала.")
    return _pool


async def close_pool() -> None:
    """Закрывает пул соединений."""
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None
        _log.info("postgres_closed")


async def _apply_schema(pool: asyncpg.Pool) -> None:
    """Применяет schema.sql при старте (идемпотентно — все объекты IF NOT EXISTS)."""
    schema_path = Path(__file__).parent / "schema.sql"
    schema_sql = schema_path.read_text(encoding="utf-8")
    try:

        async def _do_apply() -> None:
            async with pool.acquire() as conn:
                await conn.execute(schema_sql)

        await asyncio.wait_for(_do_apply(), timeout=15)
        _log.info("schema_applied")
    except TimeoutError:
        _log.warning(
            "schema_apply_timeout",
            hint="Примените schema.sql вручную через psql.",
        )
    except Exception as e:
        _log.warning("schema_apply_failed", error=str(e)[:200])
