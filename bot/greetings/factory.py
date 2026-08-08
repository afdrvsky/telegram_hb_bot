"""Фабрика для выбора генератора поздравлений по конфигурации."""

from __future__ import annotations

import structlog

from bot.config import Settings
from bot.greetings.gigachat import GigaChatGreeter

_log = structlog.get_logger(__name__)


def create_llm_greeter(settings: Settings) -> GigaChatGreeter | None:
    """Создаёт LLM-генератор, если настроен Authorization Key GigaChat.

    Returns:
        GigaChatGreeter при наличии ключа,
        иначе None (будут использоваться только шаблоны).
    """
    if settings.gigachat_authorization_key:
        _log.info(
            "gigachat_enabled",
            model=settings.gigachat_model,
            scope=settings.gigachat_scope,
        )
        return GigaChatGreeter(settings)

    _log.info("gigachat_disabled_using_templates_only")
    return None
