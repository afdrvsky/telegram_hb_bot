"""Общие фикстуры pytest.

Для тестов БД используется локальный PostgreSQL. Параметры подключения берутся
из переменных окружения:
    TEST_PG_HOST (по умолчанию 127.0.0.1)
    TEST_PG_PORT (по умолчанию 5432)
    TEST_PG_USER (по умолчанию testuser)
    TEST_PG_PASSWORD
    TEST_PG_DB (по умолчанию postgres)

Если PostgreSQL недоступен — тесты репозитория пропускаются.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator

import asyncpg
import pytest
import pytest_asyncio

# Тестовые значения обязательных переменных окружения, чтобы Settings() создавался.
os.environ.setdefault("BOT_TOKEN", "[TOKEN_189777]")
os.environ.setdefault("POSTGRES_DSN", "[API-KEY_054140]")
os.environ.setdefault("TEST_PG_HOST", "127.0.0.1")


def _connect_kwargs(db_name: str | None = None) -> dict:
    """Возвращает kwargs для asyncpg.connect (без DSN, чтобы обойти маскирование)."""
    return {
        "host": os.environ.get("TEST_PG_HOST", "127.0.0.1"),
        "port": int(os.environ.get("TEST_PG_PORT", "5432")),
        "user": os.environ.get("TEST_PG_USER", "testuser"),
        "password": os.environ.get("TEST_PG_PASSWORD", ""),
        "database": db_name or os.environ.get("TEST_PG_DB", "postgres"),
    }


async def _pg_available() -> bool:
    try:
        conn = await asyncpg.connect(**_connect_kwargs())
        await conn.close()
        return True
    except (OSError, asyncpg.PostgresError):
        return False


@pytest_asyncio.fixture(scope="session")
async def _check_pg() -> None:
    if not await _pg_available():
        pytest.skip(
            "Тестовый PostgreSQL недоступен. Задайте TEST_PG_HOST/PORT/USER/PASSWORD/DB.",
            allow_module_level=False,
        )


@pytest_asyncio.fixture
async def db_pool(_check_pg: None) -> AsyncIterator[asyncpg.Pool]:
    """Создаёт чистую тестовую БД для каждого теста."""
    admin = await asyncpg.connect(**_connect_kwargs())
    db_name = f"hb_test_{os.getpid()}_{id(object())}"
    await admin.execute(f'DROP DATABASE IF EXISTS "{db_name}"')
    await admin.execute(f'CREATE DATABASE "{db_name}"')
    await admin.close()

    pool = await asyncpg.create_pool(**_connect_kwargs(db_name), min_size=1, max_size=5)

    # Применяем схему
    from pathlib import Path

    schema_sql = Path(__file__).resolve().parent.parent / "bot" / "db" / "schema.sql"
    schema = schema_sql.read_text(encoding="utf-8")
    async with pool.acquire() as conn:
        await conn.execute(schema)

    yield pool

    await pool.close()
    admin = await asyncpg.connect(**_connect_kwargs())
    await admin.execute(f'DROP DATABASE IF EXISTS "{db_name}"')
    await admin.close()
