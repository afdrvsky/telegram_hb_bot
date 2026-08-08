"""Тесты репозиториев (UsersRepo, ContactsRepo, SubscriptionsRepo, PaymentsRepo).

Запуск с локальным PostgreSQL:
    docker run --rm -d --name pg-test -e POSTGRES_HOST_AUTH_METHOD=trust -p 5433:5432 [PASSWORD_461204]:16
    pytest tests/test_repo.py -v

Если PostgreSQL недоступен — тесты автоматически пропускаются.
"""

from __future__ import annotations

from datetime import time

import asyncpg
import pytest

from bot.db.repo import ContactsRepo, PaymentsRepo, SubscriptionsRepo, UsersRepo

USER_ID = 111222333


@pytest.fixture
async def users(db_pool: asyncpg.Pool) -> UsersRepo:
    return UsersRepo(db_pool)


@pytest.fixture
async def contacts(db_pool: asyncpg.Pool) -> ContactsRepo:
    return ContactsRepo(db_pool)


@pytest.fixture
async def subs(db_pool: asyncpg.Pool) -> SubscriptionsRepo:
    return SubscriptionsRepo(db_pool)


@pytest.fixture
async def payments(db_pool: asyncpg.Pool) -> PaymentsRepo:
    return PaymentsRepo(db_pool)


# ============================================================================
# UsersRepo
# ============================================================================


class TestUsersRepo:
    async def test_upsert_creates_user(self, users: UsersRepo) -> None:
        u = await users.upsert(USER_ID, "Europe/Moscow")
        assert u.telegram_id == USER_ID
        assert u.timezone == "Europe/Moscow"
        assert u.reminder_days == [7, 0]
        assert u.reminder_time == time(9, 0)

    async def test_upsert_updates_timezone(self, users: UsersRepo) -> None:
        await users.upsert(USER_ID, "Europe/Moscow")
        u = await users.upsert(USER_ID, "Asia/Yekaterinburg")
        assert u.timezone == "Asia/Yekaterinburg"

    async def test_get_returns_none_if_missing(self, users: UsersRepo) -> None:
        assert await users.get(999999) is None

    async def test_update_reminder_days(self, users: UsersRepo) -> None:
        await users.upsert(USER_ID, "UTC")
        await users.update_reminder_days(USER_ID, [1, 0])
        u = await users.get(USER_ID)
        assert u is not None
        assert u.reminder_days == [1, 0]

    async def test_update_reminder_time(self, users: UsersRepo) -> None:
        await users.upsert(USER_ID, "UTC")
        await users.update_reminder_time(USER_ID, time(10, 30))
        u = await users.get(USER_ID)
        assert u is not None
        assert u.reminder_time == time(10, 30)

    async def test_get_all_for_dispatch(self, users: UsersRepo) -> None:
        await users.upsert(USER_ID, "UTC")
        await users.upsert(222222, "UTC")
        all_users = await users.get_all_for_dispatch()
        assert len(all_users) >= 2


# ============================================================================
# ContactsRepo
# ============================================================================


class TestContactsRepo:
    async def test_add_and_get(self, users: UsersRepo, contacts: ContactsRepo) -> None:
        await users.upsert(USER_ID, "UTC")
        c = await contacts.add(
            user_id=USER_ID,
            name="Иван",
            birth_md="06-15",
            birth_year=1990,
            relation="брат",
            relation_group="family",
            hobbies="футбол",
            occupation="инженер",
        )
        assert c.id > 0
        assert c.name == "Иван"
        assert c.birth_md == "06-15"
        assert c.birth_year == 1990

        fetched = await contacts.get(c.id, USER_ID)
        assert fetched is not None
        assert fetched.name == "Иван"

    async def test_get_other_user_returns_none(
        self, users: UsersRepo, contacts: ContactsRepo
    ) -> None:
        await users.upsert(USER_ID, "UTC")
        await users.upsert(999888, "UTC")
        c = await contacts.add(USER_ID, "Тест", "01-01")
        assert await contacts.get(c.id, 999888) is None

    async def test_count_by_user(self, users: UsersRepo, contacts: ContactsRepo) -> None:
        await users.upsert(USER_ID, "UTC")
        assert await contacts.count_by_user(USER_ID) == 0
        await contacts.add(USER_ID, "А", "01-01")
        await contacts.add(USER_ID, "Б", "02-02")
        assert await contacts.count_by_user(USER_ID) == 2

    async def test_delete(self, users: UsersRepo, contacts: ContactsRepo) -> None:
        await users.upsert(USER_ID, "UTC")
        c = await contacts.add(USER_ID, "А", "01-01")
        assert await contacts.delete(c.id, USER_ID) is True
        assert await contacts.get(c.id, USER_ID) is None
        assert await contacts.delete(c.id, USER_ID) is False

    async def test_find_due(self, users: UsersRepo, contacts: ContactsRepo) -> None:
        await users.upsert(USER_ID, "UTC")
        await contacts.add(USER_ID, "Сегодня", "06-15")
        await contacts.add(USER_ID, "Завтра", "06-16")
        await contacts.add(USER_ID, "Не наш", "07-07")

        result = await contacts.find_due(USER_ID, ["06-15", "06-16"])
        assert len(result) == 2
        names = {c.name for c in result}
        assert names == {"Сегодня", "Завтра"}

    async def test_find_due_empty_targets(self, users: UsersRepo, contacts: ContactsRepo) -> None:
        await users.upsert(USER_ID, "UTC")
        await contacts.add(USER_ID, "А", "06-15")
        assert await contacts.find_due(USER_ID, []) == []


# ============================================================================
# SubscriptionsRepo
# ============================================================================


class TestSubscriptionsRepo:
    async def test_ensure_creates_free(self, users: UsersRepo, subs: SubscriptionsRepo) -> None:
        await users.upsert(USER_ID, "UTC")
        s = await subs.ensure(USER_ID)
        assert s.tier == "free"
        assert s.premium_until is None

    async def test_ensure_idempotent(self, users: UsersRepo, subs: SubscriptionsRepo) -> None:
        await users.upsert(USER_ID, "UTC")
        await subs.ensure(USER_ID)
        s2 = await subs.ensure(USER_ID)
        assert s2.tier == "free"

    async def test_activate_premium_new(self, users: UsersRepo, subs: SubscriptionsRepo) -> None:
        await users.upsert(USER_ID, "UTC")
        s = await subs.activate_premium(USER_ID, "stars", "pay_123", 30)
        assert s.tier == "premium"
        assert s.premium_until is not None
        assert s.provider == "stars"
        assert s.last_payment_id == "pay_123"

    async def test_activate_premium_extends(
        self, users: UsersRepo, subs: SubscriptionsRepo
    ) -> None:
        await users.upsert(USER_ID, "UTC")
        s1 = await subs.activate_premium(USER_ID, "stars", "pay_1", 30)
        s2 = await subs.activate_premium(USER_ID, "stars", "pay_2", 30)
        assert s2.premium_until is not None and s1.premium_until is not None
        # Продление должно дать дату позже первой
        assert s2.premium_until > s1.premium_until

    async def test_find_expiring(self, users: UsersRepo, subs: SubscriptionsRepo) -> None:
        await users.upsert(USER_ID, "UTC")
        # Активируем с минимальным сроком через прямой SQL, чтобы истекла через 1 день
        await subs.activate_premium(USER_ID, "stars", "p1", 1)
        expiring = await subs.find_expiring(within_days=3)
        assert any(s.user_id == USER_ID for s in expiring)

    async def test_mark_notified(self, users: UsersRepo, subs: SubscriptionsRepo) -> None:
        await users.upsert(USER_ID, "UTC")
        await subs.activate_premium(USER_ID, "stars", "p1", 1)
        await subs.mark_notified_expiring(USER_ID)
        s = await subs.get(USER_ID)
        assert s is not None and s.notified_expiring is True


# ============================================================================
# PaymentsRepo
# ============================================================================


class TestPaymentsRepo:
    async def test_create_and_exists(self, users: UsersRepo, payments: PaymentsRepo) -> None:
        await users.upsert(USER_ID, "UTC")
        p = await payments.create(USER_ID, "stars", "tg_charge_1", 799.0, "XTR")
        assert p.id > 0
        assert p.status == "pending"
        assert await payments.exists("stars", "tg_charge_1") is True
        assert await payments.exists("stars", "missing") is False

    async def test_create_idempotent(self, users: UsersRepo, payments: PaymentsRepo) -> None:
        await users.upsert(USER_ID, "UTC")
        p1 = await payments.create(USER_ID, "stars", "tg_2", 799.0, "XTR")
        p2 = await payments.create(USER_ID, "stars", "tg_2", 799.0, "XTR")
        assert p1.id == p2.id  # ON CONFLICT DO UPDATE

    async def test_mark_succeeded(self, users: UsersRepo, payments: PaymentsRepo) -> None:
        await users.upsert(USER_ID, "UTC")
        await payments.create(USER_ID, "stars", "tg_3", 799.0, "XTR")
        p = await payments.mark_succeeded("stars", "tg_3")
        assert p is not None
        assert p.status == "succeeded"
        assert p.completed_at is not None
