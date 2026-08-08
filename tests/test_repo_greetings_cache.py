"""Тесты GreetingsCacheRepo (требует локальный PostgreSQL)."""

from __future__ import annotations

from datetime import date

import asyncpg
import pytest

from bot.db.repo import ContactsRepo, GreetingsCacheRepo, UsersRepo

USER_ID = 888999000


@pytest.fixture
async def cache(db_pool: asyncpg.Pool) -> GreetingsCacheRepo:
    return GreetingsCacheRepo(db_pool)


async def _ensure_contact(db_pool: asyncpg.Pool) -> int:
    """Создаёт пользователя и контакт, возвращает contact_id."""
    users = UsersRepo(db_pool)
    contacts = ContactsRepo(db_pool)
    await users.upsert(USER_ID, "UTC")
    c = await contacts.add(USER_ID, "Тест", "06-15", birth_year=1990)
    return c.id


class TestGreetingsCacheRepo:
    async def test_save_and_get(
        self,
        db_pool: asyncpg.Pool,
        cache: GreetingsCacheRepo,
    ) -> None:
        contact_id = await _ensure_contact(db_pool)
        today = date(2024, 6, 15)

        await cache.save(contact_id, today, "llm", "С днём рождения!")
        result = await cache.get(contact_id, today)
        assert result is not None
        assert result.text == "С днём рождения!"
        assert result.source == "llm"
        assert result.regenerations == 0

    async def test_get_returns_none_if_missing(
        self,
        db_pool: asyncpg.Pool,
        cache: GreetingsCacheRepo,
    ) -> None:
        contact_id = await _ensure_contact(db_pool)
        assert await cache.get(contact_id, date(2024, 1, 1)) is None

    async def test_save_overwrites(
        self,
        db_pool: asyncpg.Pool,
        cache: GreetingsCacheRepo,
    ) -> None:
        contact_id = await _ensure_contact(db_pool)
        today = date(2024, 6, 15)

        await cache.save(contact_id, today, "template", "Старый текст")
        await cache.save(contact_id, today, "llm", "Новый текст")

        result = await cache.get(contact_id, today)
        assert result is not None
        assert result.text == "Новый текст"
        assert result.source == "llm"

    async def test_invalidate(
        self,
        db_pool: asyncpg.Pool,
        cache: GreetingsCacheRepo,
    ) -> None:
        contact_id = await _ensure_contact(db_pool)
        today = date(2024, 6, 15)

        await cache.save(contact_id, today, "llm", "Текст")
        await cache.invalidate(contact_id, today)
        assert await cache.get(contact_id, today) is None

    async def test_increment_regenerations(
        self,
        db_pool: asyncpg.Pool,
        cache: GreetingsCacheRepo,
    ) -> None:
        contact_id = await _ensure_contact(db_pool)
        today = date(2024, 6, 15)

        await cache.save(contact_id, today, "llm", "Текст")
        count1 = await cache.increment_regenerations(contact_id, today)
        assert count1 == 1
        count2 = await cache.increment_regenerations(contact_id, today)
        assert count2 == 2

        result = await cache.get(contact_id, today)
        assert result is not None
        assert result.regenerations == 2

    async def test_increment_on_missing_returns_zero(
        self,
        db_pool: asyncpg.Pool,
        cache: GreetingsCacheRepo,
    ) -> None:
        contact_id = await _ensure_contact(db_pool)
        count = await cache.increment_regenerations(contact_id, date(2024, 1, 1))
        assert count == 0
