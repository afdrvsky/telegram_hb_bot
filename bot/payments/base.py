"""Базовые абстракции платёжных провайдеров.

Позволяет в будущем добавить ЮKassa или другой провайдер без переписывания сервиса.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from aiogram import Bot


@dataclass(frozen=True, slots=True)
class PaymentResult:
    """Результат инициации платежа провайдером."""

    provider: str  # 'stars' | 'yookassa'
    provider_payment_id: str  # id платежа у провайдера
    amount: float
    currency: str  # 'XTR' | 'RUB' | 'USD'


class PaymentProvider(ABC):
    """Интерфейс платёжного провайдера."""

    name: str

    @abstractmethod
    async def create_payment(self, bot: Bot, user_id: int) -> PaymentResult:
        """Инициирует платёж — отправляет invoice/ссылку пользователю.

        Args:
            bot: Экземпляр aiogram Bot.
            user_id: Telegram ID плательщика.

        Returns:
            Описание платежа (для записи в БД).
        """
        raise NotImplementedError
