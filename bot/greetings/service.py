"""Сервис генерации поздравлений: кэш → LLM → fallback на шаблоны.

Стратегия:
    1. Проверяем кэш в БД (greetings_cache по contact_id + for_date).
       При попадании — возвращаем мгновенно.
    2. Пробуем LLM (GigaChat), если настроен.
       При успехе — кэшируем с source='llm'.
    3. При ошибке/отсутствии LLM — fallback на YAML-шаблоны.
       Кэшируем с source='template'.
"""

from __future__ import annotations

import asyncio
from datetime import date

import asyncpg
import structlog

from bot.db.repo import ContactDTO, GreetingsCacheRepo
from bot.greetings.gigachat import GigaChatGreeter
from bot.greetings.templates import TemplateGreeter

_log = structlog.get_logger(__name__)


class GreetingService:
    """Оркестрирует кэш, LLM и шаблоны для генерации поздравлений."""

    def __init__(
        self,
        pool: asyncpg.Pool,
        llm_greeter: GigaChatGreeter | None = None,
        template_greeter: TemplateGreeter | None = None,
        regenerations_limit: int = 3,
    ) -> None:
        self._cache = GreetingsCacheRepo(pool)
        self._llm = llm_greeter
        self._templates = template_greeter or TemplateGreeter()
        self._regenerations_limit = regenerations_limit
        # Лок для атомарности регенераций (защита от TOCTOU при конкурентных
        # вызовах regenerate на одном контакте).
        self._regenerate_lock = asyncio.Lock()

    async def get(
        self, contact: ContactDTO, today: date, holiday_name: str | None = None
    ) -> str:
        """Возвращает поздравление для контакта на указанную дату.

        Гарантированно возвращает текст (либо LLM, либо шаблон).

        Args:
            contact: Контакт.
            today: Текущая дата.
            holiday_name: Название праздника (если не день рождения).
        """
        # 1. Проверяем кэш
        cached = await self._cache.get(contact.id, today)
        if cached:
            return cached.text

        # 2. Генерируем
        text = await self._generate_fresh(contact, today, holiday_name=holiday_name)
        return text

    async def regenerate(
        self,
        contact: ContactDTO,
        today: date,
        user_notes: str | None = None,
        holiday_name: str | None = None,
    ) -> str | None:
        """Принудительно генерирует новое поздравление (кнопка «Ещё вариант»).

        Args:
            contact: Данные контакта.
            today: Текущая дата.
            user_notes: Необязательные пожелания пользователя к тексту.
            holiday_name: Название праздника (если не день рождения).

        Returns:
            Новый текст или None, если достигнут лимит регенераций.
        """
        async with self._regenerate_lock:
            cached = await self._cache.get(contact.id, today)
            current_regenerations = cached.regenerations if cached else 0

            if current_regenerations >= self._regenerations_limit:
                _log.info(
                    "regeneration_limit_reached",
                    contact_id=contact.id,
                    count=current_regenerations,
                )
                return None

            # Удаляем старый кэш и генерируем заново
            await self._cache.invalidate(contact.id, today)
            text = await self._generate_fresh(
                contact, today, user_notes, holiday_name=holiday_name
            )

            # Увеличиваем счётчик регенераций
            await self._cache.increment_regenerations(contact.id, today)

        return text

    @property
    def is_llm_available(self) -> bool:
        """Активен ли LLM-генератор."""
        return self._llm is not None

    async def can_regenerate(self, contact_id: int, today: date) -> bool:
        """Проверяет, доступна ли ещё одна регенерация."""
        cached = await self._cache.get(contact_id, today)
        current = cached.regenerations if cached else 0
        return current < self._regenerations_limit

    async def _generate_fresh(
        self,
        contact: ContactDTO,
        today: date,
        user_notes: str | None = None,
        holiday_name: str | None = None,
    ) -> str:
        """Генерирует поздравление с нуля: сначала LLM, потом шаблон."""
        # Пробуем LLM
        if self._llm:
            llm_text = await self._llm.generate(
                contact, today, user_notes, holiday_name=holiday_name
            )
            if llm_text:
                await self._cache.save(contact.id, today, "llm", llm_text)
                return llm_text
            _log.info("llm_fallback_to_template", contact_id=contact.id)

        # Fallback на шаблоны
        text = self._templates.generate(contact, today)
        await self._cache.save(contact.id, today, "template", text)
        return text
