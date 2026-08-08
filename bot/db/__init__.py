"""Слой доступа к данным (база данных)."""

from __future__ import annotations

from bot.db.pool import close_pool, create_pool, get_pool
from bot.db.repo import (
    ContactsRepo,
    GreetingsCacheRepo,
    PaymentsRepo,
    SubscriptionsRepo,
    UsersRepo,
)

__all__ = [
    "close_pool",
    "create_pool",
    "get_pool",
    "ContactsRepo",
    "GreetingsCacheRepo",
    "PaymentsRepo",
    "SubscriptionsRepo",
    "UsersRepo",
]
