"""Платёжная подсистема: абстракции провайдеров и оркестратор.

Поддерживает Telegram Stars (нативный bot API, без webhook).
ЮKassa зарезервирована через интерфейс, но не реализована в MVP.
"""

from __future__ import annotations

from bot.payments.base import PaymentProvider, PaymentResult
from bot.payments.service import PaymentService

__all__ = ["PaymentProvider", "PaymentResult", "PaymentService"]
