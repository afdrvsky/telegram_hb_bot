"""Тесты сервиса контроля доступа AccessService."""

from __future__ import annotations

import asyncpg
import pytest

from bot.db.repo import ContactsRepo, SubscriptionsRepo, UsersRepo
from bot.services.access import AccessService

USER_ID = 555666777


@pytest.fixture
async def access(db_pool: asyncpg.Pool) -> AccessService:
    return AccessService(db_pool)


async def _setup_user(pool: asyncpg.Pool) -> None:
    users = UsersRepo(pool)
    subs = SubscriptionsRepo(pool)
    await users.upsert(USER_ID, "UTC")
    await subs.ensure(USER_ID)


class TestAccessService:
    async def test_free_within_limit_allows(
        self,
        db_pool: asyncpg.Pool,
        access: AccessService,
    ) -> None:
        await _setup_user(db_pool)
        decision = await access.can_add_contact(USER_ID)
        assert decision.allowed is True
        assert decision.tier == "free"
        assert decision.reason == "free_within_limit"

    async def test_free_limit_blocks_third_contact(
        self,
        db_pool: asyncpg.Pool,
        access: AccessService,
    ) -> None:
        await _setup_user(db_pool)
        contacts = ContactsRepo(db_pool)
        await contacts.add(USER_ID, "А", "01-01")
        await contacts.add(USER_ID, "Б", "02-02")

        decision = await access.can_add_contact(USER_ID)
        assert decision.allowed is False
        assert decision.reason == "free_limit_exceeded"
        assert decision.contacts_count == 2
        assert decision.limit == 2

    async def test_premium_allows_over_limit(
        self,
        db_pool: asyncpg.Pool,
        access: AccessService,
    ) -> None:
        await _setup_user(db_pool)
        contacts = ContactsRepo(db_pool)
        subs = SubscriptionsRepo(db_pool)
        await contacts.add(USER_ID, "А", "01-01")
        await contacts.add(USER_ID, "Б", "02-02")
        await contacts.add(USER_ID, "В", "03-03")  # прямой INSERT сверх лимита
        await subs.activate_premium(USER_ID, "stars", "pay_test", 30)

        decision = await access.can_add_contact(USER_ID)
        assert decision.allowed is True
        assert decision.tier == "premium"

    async def test_is_premium_false_by_default(
        self,
        db_pool: asyncpg.Pool,
        access: AccessService,
    ) -> None:
        await _setup_user(db_pool)
        assert await access.is_premium(USER_ID) is False

    async def test_is_premium_true_after_activation(
        self,
        db_pool: asyncpg.Pool,
        access: AccessService,
    ) -> None:
        await _setup_user(db_pool)
        subs = SubscriptionsRepo(db_pool)
        await subs.activate_premium(USER_ID, "stars", "p1", 30)
        assert await access.is_premium(USER_ID) is True

    async def test_expired_premium_treated_as_free(
        self,
        db_pool: asyncpg.Pool,
        access: AccessService,
    ) -> None:
        await _setup_user(db_pool)
        # Активируем и сразу «истекаем» через deactivate_expired: сделаем через SQL
        subs = SubscriptionsRepo(db_pool)
        await subs.activate_premium(USER_ID, "stars", "p1", 30)
        await db_pool.execute(
            "UPDATE subscriptions SET premium_until = now() - interval '1 day' WHERE user_id = $1",
            USER_ID,
        )
        # Теперь подписка формально premium, но premium_until < now
        decision = await access.can_add_contact(USER_ID)
        assert decision.tier == "free"
        assert decision.allowed is True  # 0 контактов, лимит 2

    async def test_free_limit_property(self, access: AccessService) -> None:
        assert access.free_limit == 2
