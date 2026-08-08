"""Telegram Stars — нативная валюта Telegram для оплаты внутри бота.

Поток:
    1. create_payment() → bot.send_invoice(...) пользователю.
    2. Telegram присылает pre_checkout_query → отвечаем OK.
    3. После оплаты — message.successful_payment → активируем Premium.
Никаких webhook не требуется.
"""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from aiogram.types import LabeledPrice

from bot.config import get_settings
from bot.payments.base import PaymentProvider, PaymentResult

if TYPE_CHECKING:
    from aiogram import Bot


class StarsProvider(PaymentProvider):
    """Провайдер оплаты через Telegram Stars (⭐)."""

    name = "stars"

    async def create_payment(self, bot: Bot, user_id: int) -> PaymentResult:
        settings = get_settings()
        amount = settings.stars_price_xtr
        # Уникальный id для идемпотентности в нашей БД.
        # Telegram не требует его, но нам нужен для записи до успешной оплаты.
        payment_id = f"stars_{user_id}_{uuid.uuid4().hex[:12]}"

        await bot.send_invoice(
            chat_id=user_id,
            title="Premium-подписка (30 дней)",
            description=(
                "Безлимитное количество контактов и напоминаний.\n" "Длительность: 30 дней."
            ),
            payload=payment_id,  # вернётся в successful_payment
            currency="XTR",  # Telegram Stars
            prices=[LabeledPrice(label="Premium", amount=amount)],
            provider_token="",  # для Stars обязателен пустой
        )

        return PaymentResult(
            provider=self.name,
            provider_payment_id=payment_id,
            amount=float(amount),
            currency="XTR",
        )
