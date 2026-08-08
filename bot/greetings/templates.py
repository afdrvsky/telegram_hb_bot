"""Генератор поздравлений на основе YAML-шаблонов.

Алгоритм:
    1. Выбираем группу шаблонов по relation_group (family/work/friend/neutral).
    2. Подставляем {name}, {extra} (увлечения/деятельность).
    3. Если известен год рождения и возраст — круглая дата, добавляем milestone_suffix.
    4. Случайный выбор варианта детерминирован (seed = сегодня + contact_id),
       чтобы в течение дня текст был стабильным.
"""

from __future__ import annotations

import random
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from bot.config import PROJECT_ROOT
from bot.db.repo import ContactDTO

_TEMPLATE_PATH = PROJECT_ROOT / "templates" / "greetings.yaml"


class TemplateGreeter:
    """Генерирует поздравления из YAML-шаблонов."""

    def __init__(self, template_path: Path | None = None) -> None:
        self._path = template_path or _TEMPLATE_PATH
        self._data: dict[str, Any] = self._load()

    def _load(self) -> dict[str, Any]:
        with self._path.open(encoding="utf-8") as fh:
            data = yaml.safe_load(fh)
        return data or {}

    def generate(self, contact: ContactDTO, today: date) -> str:
        """Возвращает готовый текст поздравления.

        Args:
            contact: Контакт именинника.
            today: Дата «сегодня» (для стабильности random-seed).
        """
        group = contact.relation_group or "neutral"
        templates: list[str] = self._data.get(group) or self._data["neutral"]

        # Детерминированный seed: день + id контакта
        seed = today.toordinal() + contact.id
        rng = random.Random(seed)
        template = rng.choice(templates)

        extra = _build_extra(contact)
        # Результат попадает в HTML-сообщение пользователя — экранируем.
        from bot.handlers.shared import esc

        text = template.format(name=esc(contact.name), extra=esc(extra))

        # Юбилейный суффикс
        if contact.birth_year and _is_milestone(
            self._data.get("milestone_ages", []), contact, today
        ):
            suffixes = self._data.get("milestone_suffix", [])
            if suffixes:
                text += "\n\n" + rng.choice(suffixes)

        return text.strip()


def _build_extra(contact: ContactDTO) -> str:
    """Собирает «доп. абзац» про увлечения/деятельность."""
    bits: list[str] = []
    if contact.hobbies:
        bits.append(f"знаю, что ты увлекаешься {contact.hobbies.lower()}")
    if contact.occupation:
        bits.append(f"твой труд в сфере «{contact.occupation.lower()}» приносит плоды")
    if not bits:
        return ""
    return "А ещё " + ", и ".join(bits) + "!"


def _is_milestone(milestone_ages: list[int], contact: ContactDTO, today: date) -> bool:
    """Проверяет, исполняется ли круглая дата в этом году."""
    if not contact.birth_year:
        return False
    from bot.handlers.shared import age_on

    age = age_on(contact, today)
    if age is None:
        return False
    return age in milestone_ages
