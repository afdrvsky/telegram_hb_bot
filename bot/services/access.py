"""Сервис контроля доступа на основе подписки.

Инкапсулирует логику проверки лимитов Free/Premium тарифов.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

import asyncpg

from bot.config import get_settings
from bot.db.repo import ContactsRepo, SubscriptionsRepo


@dataclass(frozen=True, slots=True)
class AccessDecision:
    """Результат проверки возможности добавить контакт."""

    allowed: bool
    reason: str
    tier: str
    contacts_count: int
    limit: int


class AccessService:
    """Проверяет, может ли пользователь добавить новый контакт."""

    def __init__(self, pool: asyncpg.Pool) -> None:
        self._contacts = ContactsRepo(pool)
        self._subs = SubscriptionsRepo(pool)
        self._limit = get_settings().free_tier_contacts_limit

    async def can_add_contact(self, user_id: int) -> AccessDecision:
        """Проверяет, может ли пользователь добавить ещё один контакт.

        Premium-пользователи (tier='premium' и подписка активна) могут добавлять без лимита.
        Free-пользователи ограничены self._limit контактами.
        """
        sub = await self._subs.ensure(user_id)
        count = await self._contacts.count_by_user(user_id)

        is_premium_active = sub.tier == "premium" and (
            sub.premium_until is not None and sub.premium_until > _utcnow()
        )

        if is_premium_active:
            return AccessDecision(
                allowed=True,
                reason="premium",
                tier="premium",
                contacts_count=count,
                limit=self._limit,
            )

        if count < self._limit:
            return AccessDecision(
                allowed=True,
                reason="free_within_limit",
                tier="free",
                contacts_count=count,
                limit=self._limit,
            )

        return AccessDecision(
            allowed=False,
            reason="free_limit_exceeded",
            tier="free",
            contacts_count=count,
            limit=self._limit,
        )

    async def is_premium(self, user_id: int) -> bool:
        """Активна ли Premium-подписка пользователя."""
        sub = await self._subs.get(user_id)
        if sub is None:
            return False
        return sub.tier == "premium" and (
            sub.premium_until is not None and sub.premium_until > _utcnow()
        )

    @property
    def free_limit(self) -> int:
        """Лимит контактов на бесплатном тарифе."""
        return self._limit


def _utcnow() -> datetime:
    return datetime.now(UTC)
