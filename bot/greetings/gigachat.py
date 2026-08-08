"""Генератор поздравлений через GigaChat API (Сбер).

Документация: https://developers.sber.ru/portal/products/gigachat

Поток:
    1. Получаем актуальный IAM-токен (через GigaChatAuth).
    2. POST /api/v1/chat/completions с системным промптом и контекстом контакта.
    3. Парсим ответ, возвращаем текст.
    4. При ошибке/таймауте/пустом ответе — возвращаем None (сигнал для fallback).
"""

from __future__ import annotations

from datetime import date
from typing import Any

import httpx
import structlog

from bot.config import Settings
from bot.db.repo import ContactDTO
from bot.greetings.gigachat_auth import GigaChatAuth, _build_gigachat_ssl_context

_log = structlog.get_logger(__name__)

_CHAT_URL = "https://gigachat.devices.sberbank.ru/api/v1/chat/completions"

_SYSTEM_PROMPT_BIRTHDAY = (
    "Ты — помощник, который пишет короткие душевные поздравления с днём рождения "
    "на русском языке.\n"
    "Правила:\n"
    "- Длина: 3–6 предложений.\n"
    "- Тон: тёплый, искренний, без официоза.\n"
    "- НЕ используй эмодзи (отправитель добавит сам при желании).\n"
    "- НЕ упоминай, что текст сгенерирован ИИ.\n"
    "- Если указан возраст и это круглая дата (18, 20, 25, 30, 40, 50, 60, 70), "
    "особо отмети это.\n"
    "- Если указаны увлечения, естественно вплети их в пожелания.\n"
    "- Обращайся на «ты».\n"
)

_SYSTEM_PROMPT_HOLIDAY = (
    "Ты — помощник, который пишет короткие душевные поздравления с праздником "
    "на русском языке.\n"
    "Правила:\n"
    "- Длина: 3–6 предложений.\n"
    "- Тон: тёплый, искренний, без официоза.\n"
    "- НЕ используй эмодзи (отправитель добавит сам при желании).\n"
    "- НЕ упоминай, что текст сгенерирован ИИ.\n"
    "- Обязательно упомяни название праздника в тексте.\n"
    "- Если указаны увлечения или род деятельности — естественно свяжи их с праздником.\n"
    "- Обращайся на «ты».\n"
)

_MIN_VALID_LENGTH = 50


class GigaChatGreeter:
    """Генерация поздравлений через GigaChat API."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._auth = GigaChatAuth(settings)
        self._ssl_ctx = _build_gigachat_ssl_context()

    async def generate(
        self,
        contact: ContactDTO,
        today: date,
        user_notes: str | None = None,
        holiday_name: str | None = None,
    ) -> str | None:
        """Генерирует поздравление через GigaChat.

        Args:
            contact: Данные контакта, кому поздравление.
            today: Текущая дата (для расчёта возраста).
            user_notes: Необязательные пожелания пользователя к тексту.
            holiday_name: Название праздника (если не день рождения).
                Если None — поздравление с днём рождения.

        Returns:
            Текст поздравления или None при ошибке (для fallback на шаблоны).
        """
        token = await self._auth.get_token()
        if not token:
            _log.warning("gigachat_no_token", contact_id=contact.id)
            return None

        # Выбираем системный промпт и пользовательский в зависимости от типа события
        if holiday_name:
            system_prompt = _SYSTEM_PROMPT_HOLIDAY
        else:
            system_prompt = _SYSTEM_PROMPT_BIRTHDAY

        user_msg = _build_user_prompt(contact, today, user_notes, holiday_name)
        payload = {
            "model": self._settings.gigachat_model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_msg},
            ],
            "temperature": 0.7,
            "max_tokens": self._settings.gigachat_max_tokens,
        }
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }

        try:
            async with httpx.AsyncClient(
                timeout=self._settings.gigachat_timeout_sec,
                verify=self._ssl_ctx,
            ) as client:
                resp = await client.post(_CHAT_URL, json=payload, headers=headers)

            # При 401 — инвалидируем токен и пробуем ещё раз
            if resp.status_code == 401:
                _log.warning("gigachat_401_unauthorized", contact_id=contact.id)
                await self._auth.invalidate()
                token = await self._auth.get_token()
                if not token:
                    return None
                headers["Authorization"] = f"Bearer {token}"
                async with httpx.AsyncClient(
                    timeout=self._settings.gigachat_timeout_sec,
                    verify=self._ssl_ctx,
                ) as client:
                    resp = await client.post(_CHAT_URL, json=payload, headers=headers)

            if resp.status_code != 200:
                _log.warning(
                    "gigachat_http_error",
                    contact_id=contact.id,
                    status=resp.status_code,
                    body=resp.text[:300],
                )
                return None

            data: dict[str, Any] = resp.json()
            text = _extract_text(data)
            if not text or len(text.strip()) < _MIN_VALID_LENGTH:
                _log.warning(
                    "gigachat_short_response",
                    contact_id=contact.id,
                    length=len(text) if text else 0,
                )
                return None

            _log.info("gigachat_generated", contact_id=contact.id, length=len(text))
            return text.strip()

        except httpx.TimeoutException:
            _log.warning("gigachat_timeout", contact_id=contact.id)
            return None
        except Exception as e:
            _log.warning("gigachat_error", contact_id=contact.id, error=str(e))
            return None


def _extract_text(data: dict[str, Any]) -> str | None:
    """Извлекает текст из ответа GigaChat chat-completions."""
    try:
        if not isinstance(data, dict):
            return None
        choices = data.get("choices") or []
        if not choices:
            return None
        message = choices[0].get("message") or {}
        content = message.get("content")
        return content if isinstance(content, str) else None
    except (KeyError, IndexError, TypeError):
        return None


def _build_user_prompt(
    contact: ContactDTO,
    today: date,
    user_notes: str | None = None,
    holiday_name: str | None = None,
) -> str:
    """Формирует пользовательский промпт с данными контакта.

    Args:
        contact: Данные контакта.
        today: Текущая дата (для возраста).
        user_notes: Пожелания пользователя к тексту (опционально).
        holiday_name: Название праздника (если не день рождения).
    """
    from bot.handlers.shared import age_on

    if holiday_name:
        # Праздник (не день рождения)
        parts = [f"Напиши поздравление с праздником «{holiday_name}» для: {contact.name}"]
        relation_info = contact.relation or "не указано"
        parts.append(f"Кем приходится: {relation_info}")
        parts.append(f"Увлечения: {contact.hobbies or 'не указаны'}")
        parts.append(f"Деятельность: {contact.occupation or 'не указана'}")
    else:
        # День рождения
        age = age_on(contact, today)
        parts = [f"Напиши поздравление для: {contact.name}"]
        relation_info = contact.relation or "не указано"
        group_info = contact.relation_group or "не указана"
        parts.append(f"Кем приходится: {relation_info} (группа: {group_info})")
        parts.append(f"Возраст: {age if age else 'не указан'}")
        parts.append(f"Увлечения: {contact.hobbies or 'не указаны'}")
        parts.append(f"Деятельность: {contact.occupation or 'не указана'}")

    if user_notes and user_notes.strip():
        parts.append(
            f"\nПожелания к поздравлению (обязательно учти): {user_notes.strip()}"
        )

    return "\n".join(parts)
