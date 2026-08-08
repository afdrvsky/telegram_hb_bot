"""Базовый интерфейс генератора поздравлений."""

from __future__ import annotations

from datetime import date
from typing import Protocol

from bot.db.repo import ContactDTO


class Greeter(Protocol):
    """Интерфейс для всех генераторов поздравлений."""

    async def generate(
        self,
        contact: ContactDTO,
        today: date,
        user_notes: str | None = None,
        holiday_name: str | None = None,
    ) -> str | None:
        """Генерирует текст поздравления.

        Args:
            contact: Контакт именинника.
            today: Текущая дата.
            user_notes: Необязательные пожелания пользователя к тексту.
            holiday_name: Название праздника (если не день рождения).
                Если None — поздравление с днём рождения.

        Returns:
            Текст поздравления или None при ошибке (для fallback).
        """
        ...
