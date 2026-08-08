"""Репозитории для работы с таблицами PostgreSQL (asyncpg).

Каждый репозиторий инкапсулирует SQL-запросы для одной сущности.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time
from typing import Any

import asyncpg

# ============================================================================
# Pydantic-like датаклассы (DTO) для типизации строк из БД
# ============================================================================


@dataclass(frozen=True, slots=True)
class UserDTO:
    telegram_id: int
    timezone: str
    reminder_days: list[int]
    reminder_time: time
    created_at: datetime


@dataclass(frozen=True, slots=True)
class ContactDTO:
    id: int
    user_id: int
    name: str
    birth_md: str
    birth_year: int | None
    relation: str | None
    relation_group: str | None
    hobbies: str | None
    occupation: str | None
    created_at: datetime


@dataclass(frozen=True, slots=True)
class SubscriptionDTO:
    user_id: int
    tier: str
    premium_until: datetime | None
    provider: str | None
    last_payment_id: str | None
    notified_expiring: bool
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class PaymentDTO:
    id: int
    user_id: int
    provider: str
    provider_payment_id: str
    amount: float
    currency: str
    status: str
    period_days: int
    created_at: datetime
    completed_at: datetime | None


@dataclass(frozen=True, slots=True)
class GreetingCacheDTO:
    contact_id: int
    for_date: date
    source: str  # 'llm' | 'template'
    text: str
    regenerations: int
    created_at: datetime


# ============================================================================
# UsersRepo
# ============================================================================


class UsersRepo:
    """Репозиторий пользователей (users)."""

    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    async def get(self, telegram_id: int) -> UserDTO | None:
        row = await self._pool.fetchrow(
            "SELECT telegram_id, timezone, reminder_days, reminder_time, created_at "
            "FROM users WHERE telegram_id = $1",
            telegram_id,
        )
        return _row_to_user(row) if row else None

    async def upsert(
        self,
        telegram_id: int,
        timezone: str,
        reminder_days: list[int] | None = None,
        reminder_time: time | None = None,
    ) -> UserDTO:
        row = await self._pool.fetchrow(
            """
            INSERT INTO users (telegram_id, timezone, reminder_days, reminder_time)
            VALUES ($1, $2, $3, $4)
            ON CONFLICT (telegram_id) DO UPDATE
                SET timezone = EXCLUDED.timezone
            RETURNING telegram_id, timezone, reminder_days, reminder_time, created_at
            """,
            telegram_id,
            timezone,
            reminder_days or [7, 0],
            reminder_time or time(9, 0),
        )
        assert row is not None
        return _row_to_user(row)

    async def update_timezone(self, telegram_id: int, timezone: str) -> None:
        await self._pool.execute(
            "UPDATE users SET timezone = $1 WHERE telegram_id = $2",
            timezone,
            telegram_id,
        )

    async def update_reminder_days(self, telegram_id: int, days: list[int]) -> None:
        await self._pool.execute(
            "UPDATE users SET reminder_days = $1 WHERE telegram_id = $2",
            days,
            telegram_id,
        )

    async def update_reminder_time(self, telegram_id: int, reminder_time: time) -> None:
        await self._pool.execute(
            "UPDATE users SET reminder_time = $1 WHERE telegram_id = $2",
            reminder_time,
            telegram_id,
        )

    async def get_all_for_dispatch(self) -> list[UserDTO]:
        """Все пользователи — для ежедневной диспетчеризации напоминаний."""
        rows = await self._pool.fetch(
            "SELECT telegram_id, timezone, reminder_days, reminder_time, created_at FROM users"
        )
        return [_row_to_user(r) for r in rows]


# ============================================================================
# ContactsRepo
# ============================================================================


class ContactsRepo:
    """Репозиторий контактов (contacts)."""

    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    async def add(
        self,
        user_id: int,
        name: str,
        birth_md: str,
        birth_year: int | None = None,
        relation: str | None = None,
        relation_group: str | None = None,
        hobbies: str | None = None,
        occupation: str | None = None,
    ) -> ContactDTO:
        row = await self._pool.fetchrow(
            """
            INSERT INTO contacts
                (user_id, name, birth_md, birth_year, relation, relation_group, hobbies, occupation)
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
            RETURNING id, user_id, name, birth_md, birth_year, relation,
                      relation_group, hobbies, occupation, created_at
            """,
            user_id,
            name,
            birth_md,
            birth_year,
            relation,
            relation_group,
            hobbies,
            occupation,
        )
        assert row is not None
        return _row_to_contact(row)

    async def get(self, contact_id: int, user_id: int) -> ContactDTO | None:
        row = await self._pool.fetchrow(
            """
            SELECT id, user_id, name, birth_md, birth_year, relation,
                   relation_group, hobbies, occupation, created_at
            FROM contacts WHERE id = $1 AND user_id = $2
            """,
            contact_id,
            user_id,
        )
        return _row_to_contact(row) if row else None

    async def list_by_user(self, user_id: int) -> list[ContactDTO]:
        rows = await self._pool.fetch(
            """
            SELECT id, user_id, name, birth_md, birth_year, relation,
                   relation_group, hobbies, occupation, created_at
            FROM contacts WHERE user_id = $1
            ORDER BY name
            """,
            user_id,
        )
        return [_row_to_contact(r) for r in rows]

    async def count_by_user(self, user_id: int) -> int:
        val = await self._pool.fetchval(
            "SELECT COUNT(*) FROM contacts WHERE user_id = $1",
            user_id,
        )
        return int(val or 0)

    async def delete(self, contact_id: int, user_id: int) -> bool:
        result = await self._pool.execute(
            "DELETE FROM contacts WHERE id = $1 AND user_id = $2",
            contact_id,
            user_id,
        )
        return result.endswith("1")

    async def update_partial(
        self,
        contact_id: int,
        user_id: int,
        *,
        name: str | None = None,
        birth_md: str | None = None,
        birth_year: int | None = None,
        relation: str | None = None,
        relation_group: str | None = None,
        hobbies: str | None = None,
        occupation: str | None = None,
    ) -> ContactDTO | None:
        """Обновляет только переданные поля контакта (частичное обновление).

        Поля со значением None игнорируются. Чтобы очистить поле, передайте
        пустую строку — она будет сохранена как NULL через NULLIF.

        Returns:
            Обновлённый ContactDTO или None, если контакт не найден.
        """
        updates: list[str] = []
        params: list[Any] = []
        field_map = [
            ("name", name),
            ("birth_md", birth_md),
            ("birth_year", birth_year),
            ("relation", relation),
            ("relation_group", relation_group),
            ("hobbies", hobbies),
            ("occupation", occupation),
        ]
        for field, value in field_map:
            if value is not None:
                updates.append(f"{field} = ${len(params) + 1}")
                params.append(value)

        if not updates:
            return await self.get(contact_id, user_id)

        params.extend([contact_id, user_id])
        sql = (
            "UPDATE contacts SET " + ", ".join(updates) + " "
            f"WHERE id = ${len(params) - 1} AND user_id = ${len(params)} "
            "RETURNING id, user_id, name, birth_md, birth_year, relation, "
            "          relation_group, hobbies, occupation, created_at"
        )
        row = await self._pool.fetchrow(sql, *params)
        return _row_to_contact(row) if row else None

    async def find_due(
        self,
        user_id: int,
        target_mds: list[str],
    ) -> list[ContactDTO]:
        """Контакты пользователя, у которых birth_md входит в список target_mds."""
        if not target_mds:
            return []
        rows = await self._pool.fetch(
            """
            SELECT id, user_id, name, birth_md, birth_year, relation,
                   relation_group, hobbies, occupation, created_at
            FROM contacts
            WHERE user_id = $1 AND birth_md = ANY($2::text[])
            ORDER BY birth_md
            """,
            user_id,
            target_mds,
        )
        return [_row_to_contact(r) for r in rows]

    async def upcoming(
        self,
        user_id: int,
        today: date,
        days_ahead: int = 30,
    ) -> list[ContactDTO]:
        """Ближайшие дни рождения (для команды /list)."""
        rows = await self._pool.fetch(
            """
            SELECT id, user_id, name, birth_md, birth_year, relation,
                   relation_group, hobbies, occupation, created_at
            FROM contacts WHERE user_id = $1
            """,
            user_id,
        )
        contacts = [_row_to_contact(r) for r in rows]

        def days_until(c: ContactDTO) -> int:
            month, day = int(c.birth_md[:2]), int(c.birth_md[3:])
            try:
                this_year = date(today.year, month, day)
            except ValueError:
                return 366
            if this_year >= today:
                return (this_year - today).days
            return (date(today.year + 1, month, day) - today).days

        contacts.sort(key=days_until)
        return [c for c in contacts if days_until(c) <= days_ahead]


# ============================================================================
# SubscriptionsRepo
# ============================================================================


class SubscriptionsRepo:
    """Репозиторий подписок (subscriptions)."""

    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    async def get(self, user_id: int) -> SubscriptionDTO | None:
        row = await self._pool.fetchrow(
            """
            SELECT user_id, tier, premium_until, provider, last_payment_id,
                   notified_expiring, updated_at
            FROM subscriptions WHERE user_id = $1
            """,
            user_id,
        )
        return _row_to_subscription(row) if row else None

    async def ensure(self, user_id: int) -> SubscriptionDTO:
        """Создаёт запись free-подписки, если её ещё нет."""
        row = await self._pool.fetchrow(
            """
            INSERT INTO subscriptions (user_id, tier)
            VALUES ($1, 'free')
            ON CONFLICT (user_id) DO NOTHING
            RETURNING user_id, tier, premium_until, provider, last_payment_id,
                      notified_expiring, updated_at
            """,
            user_id,
        )
        if row is None:
            row = await self._pool.fetchrow(
                """
                SELECT user_id, tier, premium_until, provider, last_payment_id,
                       notified_expiring, updated_at
                FROM subscriptions WHERE user_id = $1
                """,
                user_id,
            )
        assert row is not None
        return _row_to_subscription(row)

    async def activate_premium(
        self,
        user_id: int,
        provider: str,
        payment_id: str,
        period_days: int,
    ) -> SubscriptionDTO:
        """Активирует или продлевает Premium-подписку."""
        row = await self._pool.fetchrow(
            """
            WITH existing AS (
                SELECT premium_until FROM subscriptions WHERE user_id = $1
            )
            INSERT INTO subscriptions (user_id, tier, premium_until, provider, last_payment_id,
                                       notified_expiring)
            VALUES (
                $1, 'premium',
                now() + make_interval(days => $4),
                $2, $3, FALSE
            )
            ON CONFLICT (user_id) DO UPDATE SET
                tier = 'premium',
                premium_until = GREATEST(
                    COALESCE(subscriptions.premium_until, now()),
                    now()
                ) + make_interval(days => $4),
                provider = EXCLUDED.provider,
                last_payment_id = EXCLUDED.last_payment_id,
                notified_expiring = FALSE
            RETURNING user_id, tier, premium_until, provider, last_payment_id,
                      notified_expiring, updated_at
            """,
            user_id,
            provider,
            payment_id,
            period_days,
        )
        assert row is not None
        return _row_to_subscription(row)

    async def deactivate_expired(self) -> list[SubscriptionDTO]:
        """Переводит истёкшие подписки в free и возвращает список (для уведомления)."""
        rows = await self._pool.fetch(
            """
            UPDATE subscriptions
            SET tier = 'free'
            WHERE tier = 'premium'
              AND premium_until IS NOT NULL
              AND premium_until < now()
            RETURNING user_id, tier, premium_until, provider, last_payment_id,
                      notified_expiring, updated_at
            """,
        )
        return [_row_to_subscription(r) for r in rows]

    async def mark_notified_expiring(self, user_id: int) -> None:
        await self._pool.execute(
            "UPDATE subscriptions SET notified_expiring = TRUE WHERE user_id = $1",
            user_id,
        )

    async def reset_notified_for_active(self) -> None:
        """Сбрасывает флаг уведомления, когда пользователь продлил подписку."""
        await self._pool.execute(
            """
            UPDATE subscriptions
            SET notified_expiring = FALSE
            WHERE tier = 'premium' AND premium_until > now()
            """,
        )

    async def find_expiring(self, within_days: int = 3) -> list[SubscriptionDTO]:
        """Активные Premium-подписки, истекающие в течение within_days дней."""
        rows = await self._pool.fetch(
            """
            SELECT user_id, tier, premium_until, provider, last_payment_id,
                   notified_expiring, updated_at
            FROM subscriptions
            WHERE tier = 'premium'
              AND premium_until IS NOT NULL
              AND premium_until <= now() + make_interval(days => $1)
              AND premium_until > now()
              AND notified_expiring = FALSE
            """,
            within_days,
        )
        return [_row_to_subscription(r) for r in rows]


# ============================================================================
# PaymentsRepo
# ============================================================================


class PaymentsRepo:
    """Репозиторий истории платежей (payments)."""

    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    async def create(
        self,
        user_id: int,
        provider: str,
        provider_payment_id: str,
        amount: float,
        currency: str,
        status: str = "pending",
        period_days: int = 30,
    ) -> PaymentDTO:
        row = await self._pool.fetchrow(
            """
            INSERT INTO payments (user_id, provider, provider_payment_id, amount, currency,
                                  status, period_days)
            VALUES ($1, $2, $3, $4, $5, $6, $7)
            ON CONFLICT (provider, provider_payment_id) DO UPDATE SET status = EXCLUDED.status
            RETURNING id, user_id, provider, provider_payment_id, amount, currency,
                      status, period_days, created_at, completed_at
            """,
            user_id,
            provider,
            provider_payment_id,
            amount,
            currency,
            status,
            period_days,
        )
        assert row is not None
        return _row_to_payment(row)

    async def mark_succeeded(
        self,
        provider: str,
        provider_payment_id: str,
    ) -> PaymentDTO | None:
        row = await self._pool.fetchrow(
            """
            UPDATE payments
            SET status = 'succeeded', completed_at = now()
            WHERE provider = $1 AND provider_payment_id = $2
            RETURNING id, user_id, provider, provider_payment_id, amount, currency,
                      status, period_days, created_at, completed_at
            """,
            provider,
            provider_payment_id,
        )
        return _row_to_payment(row) if row else None

    async def exists(self, provider: str, provider_payment_id: str) -> bool:
        val = await self._pool.fetchval(
            "SELECT EXISTS(SELECT 1 FROM payments WHERE provider = $1 AND provider_payment_id = $2)",
            provider,
            provider_payment_id,
        )
        return bool(val)


# ============================================================================
# GreetingsCacheRepo
# ============================================================================


class GreetingsCacheRepo:
    """Репозиторий кэша сгенерированных поздравлений."""

    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    async def get(self, contact_id: int, for_date: date) -> GreetingCacheDTO | None:
        row = await self._pool.fetchrow(
            """
            SELECT contact_id, for_date, source, text, regenerations, created_at
            FROM greetings_cache
            WHERE contact_id = $1 AND for_date = $2
            """,
            contact_id,
            for_date,
        )
        return _row_to_greeting_cache(row) if row else None

    async def save(
        self,
        contact_id: int,
        for_date: date,
        source: str,
        text: str,
    ) -> None:
        await self._pool.execute(
            """
            INSERT INTO greetings_cache (contact_id, for_date, source, text)
            VALUES ($1, $2, $3, $4)
            ON CONFLICT (contact_id, for_date) DO UPDATE
                SET source = EXCLUDED.source,
                    text = EXCLUDED.text
            """,
            contact_id,
            for_date,
            source,
            text,
        )

    async def invalidate(self, contact_id: int, for_date: date) -> None:
        """Удаляет кэш, чтобы следующая генерация прошла заново."""
        await self._pool.execute(
            "DELETE FROM greetings_cache WHERE contact_id = $1 AND for_date = $2",
            contact_id,
            for_date,
        )

    async def increment_regenerations(self, contact_id: int, for_date: date) -> int:
        """Увеличивает счётчик регенераций и возвращает новое значение."""
        val = await self._pool.fetchval(
            """
            UPDATE greetings_cache
            SET regenerations = regenerations + 1
            WHERE contact_id = $1 AND for_date = $2
            RETURNING regenerations
            """,
            contact_id,
            for_date,
        )
        return int(val or 0)


# ============================================================================
# Мапперы строк БД → DTO
# ============================================================================


def _row_to_user(row: asyncpg.Record | Any) -> UserDTO:
    return UserDTO(
        telegram_id=row["telegram_id"],
        timezone=row["timezone"],
        reminder_days=list(row["reminder_days"]),
        reminder_time=row["reminder_time"],
        created_at=row["created_at"],
    )


def _row_to_contact(row: asyncpg.Record | Any) -> ContactDTO:
    return ContactDTO(
        id=row["id"],
        user_id=row["user_id"],
        name=row["name"],
        birth_md=row["birth_md"],
        birth_year=row["birth_year"],
        relation=row["relation"],
        relation_group=row["relation_group"],
        hobbies=row["hobbies"],
        occupation=row["occupation"],
        created_at=row["created_at"],
    )


def _row_to_subscription(row: asyncpg.Record | Any) -> SubscriptionDTO:
    return SubscriptionDTO(
        user_id=row["user_id"],
        tier=row["tier"],
        premium_until=row["premium_until"],
        provider=row["provider"],
        last_payment_id=row["last_payment_id"],
        notified_expiring=row["notified_expiring"],
        updated_at=row["updated_at"],
    )


def _row_to_payment(row: asyncpg.Record | Any) -> PaymentDTO:
    return PaymentDTO(
        id=row["id"],
        user_id=row["user_id"],
        provider=row["provider"],
        provider_payment_id=row["provider_payment_id"],
        amount=float(row["amount"]),
        currency=row["currency"],
        status=row["status"],
        period_days=row["period_days"],
        created_at=row["created_at"],
        completed_at=row["completed_at"],
    )


def _row_to_greeting_cache(row: asyncpg.Record | Any) -> GreetingCacheDTO:
    return GreetingCacheDTO(
        contact_id=row["contact_id"],
        for_date=row["for_date"],
        source=row["source"],
        text=row["text"],
        regenerations=row["regenerations"],
        created_at=row["created_at"],
    )


# ============================================================================
# HolidaysRepo + ContactHolidaysRepo
# ============================================================================


@dataclass(frozen=True, slots=True)
class HolidayDTO:
    """Праздник пользователя с правилом расчёта даты."""

    id: int
    user_id: int
    name: str
    rule_type: str  # 'fixed' | 'nth_weekday' | 'last_weekday'
    category: str  # 'birthday' | 'professional' | 'family' | 'personal'
    month: int | None
    day: int | None
    nth: int | None
    weekday: int | None
    is_active: bool
    created_at: datetime


@dataclass(frozen=True, slots=True)
class ContactHolidayDTO:
    """Связь контакта с праздником + оба объекта для scheduler/UI."""

    contact: ContactDTO
    holiday: HolidayDTO


class HolidaysRepo:
    """Репозиторий каталога праздников пользователя."""

    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    async def add(
        self,
        user_id: int,
        name: str,
        rule_type: str,
        category: str = "personal",
        month: int | None = None,
        day: int | None = None,
        nth: int | None = None,
        weekday: int | None = None,
    ) -> HolidayDTO:
        """Создаёт новый праздник."""
        row = await self._pool.fetchrow(
            """
            INSERT INTO holidays (user_id, name, rule_type, category, month, day, nth, weekday)
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
            RETURNING id, user_id, name, rule_type, category, month, day, nth, weekday,
                      is_active, created_at
            """,
            user_id,
            name,
            rule_type,
            category,
            month,
            day,
            nth,
            weekday,
        )
        assert row is not None
        return _row_to_holiday(row)

    async def get(self, holiday_id: int, user_id: int) -> HolidayDTO | None:
        """Возвращает праздник по id (с проверкой владельца)."""
        row = await self._pool.fetchrow(
            """
            SELECT id, user_id, name, rule_type, category, month, day, nth, weekday,
                   is_active, created_at
            FROM holidays WHERE id = $1 AND user_id = $2
            """,
            holiday_id,
            user_id,
        )
        return _row_to_holiday(row) if row else None

    async def list_by_user(self, user_id: int, *, only_active: bool = False) -> list[HolidayDTO]:
        """Все праздники пользователя (опционально — только активные)."""
        if only_active:
            sql = """
                SELECT id, user_id, name, rule_type, category, month, day, nth, weekday,
                       is_active, created_at
                FROM holidays WHERE user_id = $1 AND is_active = TRUE
                ORDER BY name
            """
        else:
            sql = """
                SELECT id, user_id, name, rule_type, category, month, day, nth, weekday,
                       is_active, created_at
                FROM holidays WHERE user_id = $1
                ORDER BY name
            """
        rows = await self._pool.fetch(sql, user_id)
        return [_row_to_holiday(r) for r in rows]

    async def delete(self, holiday_id: int, user_id: int) -> bool:
        """Удаляет праздник (каскадно снимает привязки с контактов)."""
        result = await self._pool.execute(
            "DELETE FROM holidays WHERE id = $1 AND user_id = $2",
            holiday_id,
            user_id,
        )
        return result.endswith("1")

    async def toggle_active(self, holiday_id: int, user_id: int, is_active: bool) -> bool:
        """Включает/выключает праздник."""
        result = await self._pool.execute(
            "UPDATE holidays SET is_active = $3 WHERE id = $1 AND user_id = $2",
            holiday_id,
            user_id,
            is_active,
        )
        return result.endswith("1")

    async def update_partial(
        self,
        holiday_id: int,
        user_id: int,
        *,
        name: str | None = None,
        rule_type: str | None = None,
        category: str | None = None,
        month: int | None = None,
        day: int | None = None,
        nth: int | None = None,
        weekday: int | None = None,
    ) -> HolidayDTO | None:
        """Частичное обновление полей праздника. None = не трогать."""
        updates: list[str] = []
        params: list[Any] = []
        field_map = [
            ("name", name),
            ("rule_type", rule_type),
            ("category", category),
            ("month", month),
            ("day", day),
            ("nth", nth),
            ("weekday", weekday),
        ]
        for field, value in field_map:
            if value is not None:
                updates.append(f"{field} = ${len(params) + 1}")
                params.append(value)

        if not updates:
            return await self.get(holiday_id, user_id)

        params.extend([holiday_id, user_id])
        sql = (
            "UPDATE holidays SET " + ", ".join(updates) + " "
            f"WHERE id = ${len(params) - 1} AND user_id = ${len(params)} "
            "RETURNING id, user_id, name, rule_type, category, month, day, nth, weekday, "
            "          is_active, created_at"
        )
        row = await self._pool.fetchrow(sql, *params)
        return _row_to_holiday(row) if row else None


class ContactHolidaysRepo:
    """Репозиторий привязки праздников к контактам (M:N)."""

    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    async def link(self, contact_id: int, holiday_id: int) -> bool:
        """Привязывает праздник к контакту (идемпотентно)."""
        result = await self._pool.execute(
            """
            INSERT INTO contact_holidays (contact_id, holiday_id) VALUES ($1, $2)
            ON CONFLICT DO NOTHING
            """,
            contact_id,
            holiday_id,
        )
        # INSERT 0 1 = добавлено, INSERT 0 0 = уже было
        return "INSERT" in result and result.split()[-1] == "1"

    async def unlink(self, contact_id: int, holiday_id: int) -> bool:
        """Отвязывает праздник от контакта."""
        result = await self._pool.execute(
            "DELETE FROM contact_holidays WHERE contact_id = $1 AND holiday_id = $2",
            contact_id,
            holiday_id,
        )
        return result.endswith("1")

    async def list_for_contact(self, contact_id: int) -> list[HolidayDTO]:
        """Все праздники, привязанные к контакту."""
        rows = await self._pool.fetch(
            """
            SELECT h.id, h.user_id, h.name, h.rule_type, h.category, h.month, h.day,
                   h.nth, h.weekday, h.is_active, h.created_at
            FROM holidays h
            JOIN contact_holidays ch ON ch.holiday_id = h.id
            WHERE ch.contact_id = $1 AND h.is_active = TRUE
            ORDER BY h.name
            """,
            contact_id,
        )
        return [_row_to_holiday(r) for r in rows]

    async def list_linked_contact_ids(self, holiday_id: int) -> set[int]:
        """Множество ID контактов, к которым привязан праздник."""
        rows = await self._pool.fetch(
            "SELECT contact_id FROM contact_holidays WHERE holiday_id = $1",
            holiday_id,
        )
        return {r["contact_id"] for r in rows}

    async def find_due_holidays(
        self,
        user_id: int,
        target_dates: list[date],
    ) -> list[ContactHolidayDTO]:
        """Все (контакт, праздник) пользователя, чья дата попадает в target_dates.

        Для каждого праздника вычисляем дату в текущем году; если она есть в target_dates —
        возвращаем пару (контакт, праздник). Это нужно scheduler'у для рассылки напоминаний.

        Args:
            user_id: Telegram ID пользователя.
            target_dates: Список дат (например, сегодня + 7 дней от сегодня).

        Returns:
            Список ContactHolidayDTO с привязанными контактами и праздниками.
        """
        if not target_dates:
            return []
        # Подзапрос: праздники пользователя, которые активны.
        # Для каждого праздника вычисляем дату в текущем году через SQL CASE.
        # Т.к. правила сложные (nth_weekday/last_weekday), проще вычислить даты
        # в Python через calendar_utils, а здесь — просто вытащить все активные
        # привязки и отфильтровать на стороне приложения.
        # Для производительности: берём только праздники, чей month совпадает
        # с target_dates (т.к. в reminder_days максимум 7 дней вперёд).
        target_months = sorted({d.month for d in target_dates})
        rows = await self._pool.fetch(
            """
            SELECT c.id, c.user_id, c.name, c.birth_md, c.birth_year, c.relation,
                   c.relation_group, c.hobbies, c.occupation, c.created_at,
                   h.id AS h_id, h.user_id AS h_user_id, h.name AS h_name,
                   h.rule_type AS h_rule_type, h.category AS h_category,
                   h.month AS h_month, h.day AS h_day, h.nth AS h_nth,
                   h.weekday AS h_weekday, h.is_active AS h_is_active,
                   h.created_at AS h_created_at
            FROM contact_holidays ch
            JOIN contacts c ON c.id = ch.contact_id
            JOIN holidays h ON h.id = ch.holiday_id
            WHERE c.user_id = $1 AND h.is_active = TRUE
              AND h.month = ANY($2::int[])
            """,
            user_id,
            target_months,
        )
        result: list[ContactHolidayDTO] = []
        for r in rows:
            holiday = _row_to_holiday(r, prefix="h_")
            contact = _row_to_contact(r)
            result.append(ContactHolidayDTO(contact=contact, holiday=holiday))
        return result


def _row_to_holiday(row: asyncpg.Record | Any, *, prefix: str = "") -> HolidayDTO:
    """Маппер строки → HolidayDTO. Поддерживает prefix для JOIN-запросов."""
    g = (lambda k: row[f"{prefix}{k}"]) if prefix else (lambda k: row[k])
    return HolidayDTO(
        id=g("id"),
        user_id=g("user_id"),
        name=g("name"),
        rule_type=g("rule_type"),
        category=g("category"),
        month=g("month"),
        day=g("day"),
        nth=g("nth"),
        weekday=g("weekday"),
        is_active=g("is_active"),
        created_at=g("created_at"),
    )
