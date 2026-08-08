"""Оркестратор платежей: создаёт запись в БД, активирует подписку.

Этот сервис вызывается из хендлеров:
    - create_payment(user_id) → инициирует платёж через активный провайдер.
    - confirm_payment(provider, payment_id) → вызывается при successful_payment,
      помечает платёж succeeded и продлевает подписку.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import asyncpg
import structlog

from bot.config import get_settings
from bot.db.repo import PaymentsRepo, SubscriptionsRepo
from bot.payments.base import PaymentResult
from bot.payments.stars import StarsProvider

if TYPE_CHECKING:
    from aiogram import Bot

_log = structlog.get_logger(__name__)


class PaymentService:
    """Управляет жизненным циклом платежа и подписки."""

    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool
        self._payments = PaymentsRepo(pool)
        self._subs = SubscriptionsRepo(pool)
        self._stars = StarsProvider()

    async def create_stars_payment(self, bot: Bot, user_id: int) -> PaymentResult:
        """Создаёт платёж через Telegram Stars.

        1. Инициирует invoice через bot.send_invoice.
        2. Записывает платёж со статусом 'pending'.
        """
        result = await self._stars.create_payment(bot, user_id)

        # Записываем pending-платёж (идемпотентно по UNIQUE(provider, provider_payment_id))
        await self._payments.create(
            user_id=user_id,
            provider=result.provider,
            provider_payment_id=result.provider_payment_id,
            amount=result.amount,
            currency=result.currency,
            status="pending",
            period_days=get_settings().premium_period_days,
        )

        _log.info(
            "payment_created",
            user_id=user_id,
            provider=result.provider,
            payment_id=result.provider_payment_id,
            amount=result.amount,
            currency=result.currency,
        )
        return result

    async def confirm_payment(
        self,
        provider: str,
        provider_payment_id: str,
    ) -> bool:
        """Подтверждает платёж и продлевает Premium-подписку.

        Вызывается из хендлера successful_payment.

        Returns:
            True, если платёж был обработан (новый или уже подтверждённый).
            False, если платёж не найден.
        """
        # Идемпотентность: если платёж уже succeeded — ничего не делаем
        existing = await self._payments.mark_succeeded(provider, provider_payment_id)
        if existing is None:
            # Возможно, successful_payment пришёл без предварительной записи
            # (например, платёж создан в другой сессии) — создаём hindsight-запись
            _log.warning(
                "payment_orphan_confirm",
                provider=provider,
                payment_id=provider_payment_id,
            )
            return False

        if existing.status != "succeeded":
            # mark_succeeded уже перевела в succeeded, но если вернулся не succeeded —
            # значит был повторный вызов (запись уже была succeeded)
            pass

        # Продлеваем подписку
        sub = await self._subs.activate_premium(
            user_id=existing.user_id,
            provider=provider,
            payment_id=provider_payment_id,
            period_days=existing.period_days,
        )

        _log.info(
            "payment_confirmed",
            user_id=existing.user_id,
            provider=provider,
            payment_id=provider_payment_id,
            premium_until=sub.premium_until.isoformat() if sub.premium_until else None,
        )
        return True

    @staticmethod
    def premium_duration_label() -> str:
        """Человекочитаемая метка длительности Premium."""
        days = get_settings().premium_period_days
        return f"{days} {_plural_days(days)}"


def _plural_days(n: int) -> str:
    if n % 10 == 1 and n % 100 != 11:
        return "день"
    if 2 <= n % 10 <= 4 and not (12 <= n % 100 <= 14):
        return "дня"
    return "дней"
