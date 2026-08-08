"""Диагностика зависания asyncpg на Supabase Supavisor.

Проверяет три варианта:
  1) Прямое подключение (db.<ref>.supabase.co:5432)
  2) Session pooler (pooler.supabase.com:5432)
  3) Transaction pooler (pooler.supabase.com:6543)

Для каждого: connect → SELECT 1 → INSERT test → тайминги.
Если запрос зависает — обрываем через asyncio.wait_for и помечаем HANG.

Запуск:
  python scripts/diag_supabase.py
"""

from __future__ import annotations

import asyncio
import os
import sys
import time
from pathlib import Path

import asyncpg

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from bot.config import get_settings  # noqa: E402

QUERY_TIMEOUT = 10  # секунд на каждый запрос


def _variants(base_dsn: str) -> list[tuple[str, str]]:
    """Возвращает [(название, dsn), ...] для трёх вариантов."""
    # Парсим DSN вида postgresql://postgres.REF:PASS@HOST:PORT/DB
    # Прямое: db.REF.supabase.co:5432
    # Pooler session: aws-X-region.pooler.supabase.com:5432  (как в .env)
    # Pooler tx: aws-X-region.pooler.supabase.com:6543
    variants: list[tuple[str, str]] = []

    # Оригинальный DSN из .env (как есть)
    variants.append(("as_is_env", base_dsn))

    # Меняем порт на 6543 (transaction pooler)
    if ":5432/" in base_dsn and "pooler.supabase.com" in base_dsn:
        tx_dsn = base_dsn.replace(":5432/", ":6543/")
        variants.append(("tx_pooler_6543", tx_dsn))

    # Прямое подключение: db.REF.supabase.co:5432 (обход Supavisor)
    # REF извлекаем из пользователя postgres.REF
    if "@aws-" in base_dsn and "postgres." in base_dsn:
        try:
            user_part = base_dsn.split("://", 1)[1].split("@", 1)[0]
            ref = user_part.split("postgres.", 1)[1]
            creds = base_dsn.split("@", 1)[1]
            db_part = creds.split("/", 1)[1] if "/" in creds else "postgres"
            direct = (
                f"postgresql://postgres.{ref}:{_pw(base_dsn)}"
                f"@db.{ref}.supabase.co:5432/{db_part}"
            )
            variants.append(("direct_db_5432", direct))
        except Exception:
            pass

    return variants


def _pw(dsn: str) -> str:
    """Достаёт пароль из DSN."""
    after_user = dsn.split("postgres.", 1)[1] if "postgres." in dsn else dsn
    return after_user.split(":", 1)[1].split("@", 1)[0]


async def _test_variant(name: str, dsn: str, ssl: str) -> None:
    print(f"\n{'='*60}")
    print(f"VARIANT: {name}")
    print(f"  DSN host:port = {_hostport(dsn)}")
    print(f"  SSL = {ssl}")
    print(f"{'='*60}")

    kwargs = {
        "dsn": dsn,
        "min_size": 1,
        "max_size": 1,
        "command_timeout": QUERY_TIMEOUT,
        "timeout": 10,
        "statement_cache_size": 0,
    }
    if ssl == "verify-full":
        kwargs["ssl"] = "verify-full"
        kwargs["sslrootcert"] = str(ROOT / "data" / "prod-ca-2021.crt")
    elif ssl == "require":
        kwargs["ssl"] = "require"
    else:
        kwargs["ssl"] = "disable"

    pool = None
    try:
        t0 = time.monotonic()
        pool = await asyncio.wait_for(asyncpg.create_pool(**kwargs), timeout=15)
        print(f"  [OK]  pool created in {time.monotonic()-t0:.2f}s")

        async with pool.acquire() as conn:
            t0 = time.monotonic()
            try:
                v = await asyncio.wait_for(conn.fetchval("SELECT 1"), timeout=QUERY_TIMEOUT)
                print(f"  [OK]  SELECT 1 = {v} in {time.monotonic()-t0:.2f}s")
            except asyncio.TimeoutError:
                print(f"  [HANG] SELECT 1 timed out after {QUERY_TIMEOUT}s")
                return

            t0 = time.monotonic()
            test_id = 999999999
            try:
                await asyncio.wait_for(
                    conn.execute(
                        "INSERT INTO users(telegram_id, timezone) VALUES($1,$2) "
                        "ON CONFLICT (telegram_id) DO UPDATE SET timezone=EXCLUDED.timezone",
                        test_id, "Europe/Moscow",
                    ),
                    timeout=QUERY_TIMEOUT,
                )
                print(f"  [OK]  INSERT upsert in {time.monotonic()-t0:.2f}s")
            except asyncio.TimeoutError:
                print(f"  [HANG] INSERT timed out after {QUERY_TIMEOUT}s — ЭТО ПРОБЛЕМА")
            except Exception as e:
                print(f"  [ERR] INSERT failed: {type(e).__name__}: {e}")

            t0 = time.monotonic()
            try:
                await asyncio.wait_for(
                    conn.fetchrow(
                        "SELECT telegram_id, timezone FROM users WHERE telegram_id=$1",
                        test_id,
                    ),
                    timeout=QUERY_TIMEOUT,
                )
                print(f"  [OK]  SELECT row in {time.monotonic()-t0:.2f}s")
            except asyncio.TimeoutError:
                print(f"  [HANG] SELECT row timed out after {QUERY_TIMEOUT}s")
    except asyncio.TimeoutError:
        print(f"  [HANG/ERR] create_pool timed out after 15s")
    except Exception as e:
        print(f"  [ERR] {type(e).__name__}: {str(e)[:200]}")
    finally:
        if pool:
            try:
                await asyncio.wait_for(pool.close(), timeout=5)
            except Exception:
                pass


def _hostport(dsn: str) -> str:
    try:
        creds = dsn.split("@", 1)[1].split("/", 1)[0]
        return creds
    except Exception:
        return "?"


async def main() -> None:
    s = get_settings()
    print(f"POSTGRES_SSL from settings = {s.postgres_ssl.value}")
    print(f"AUTO_APPLY_SCHEMA = {s.auto_apply_schema}")
    print(f"DSN host:port = {_hostport(s.postgres_dsn)}")

    for name, dsn in _variants(s.postgres_dsn):
        await _test_variant(name, dsn, s.postgres_ssl.value)

    print("\n" + "=" * 60)
    print("Диагностика завершена. Сравните тайминги и HANG-сообщения.")
    print("=" * 60)


if __name__ == "__main__":
    asyncio.run(main())
