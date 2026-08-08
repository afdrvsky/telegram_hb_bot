"""Точка входа: запуск Telegram-бота (long polling) и планировщика."""

from __future__ import annotations

import asyncio
import os
import ssl

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage

from bot.config import get_settings
from bot.db.pool import close_pool, create_pool
from bot.handlers import get_main_router
from bot.logging_setup import configure_logging, get_logger
from bot.scheduler import create_scheduler


def _build_bot_session() -> AiohttpSession:
    """Создаёт HTTP-сессию aiogram с опциональным прокси и SSL-бандлом.

    Прокси: если задана TG_PROXY_URL (http://, https://, socks5://, socks4://),
    весь трафик к Telegram Bot API идёт через неё. Необходимо на РФ-хостингах,
    где api.telegram.org блокируется РКН. Формат:
        http://user:pass@host:port
        socks5://host:port

    SSL: при работе без прокси подхватываем системный бандл сертификатов
    контейнера (/etc/ssl/certs/ca-certificates.crt в Debian/Ubuntu), а также
    уважаем REQUESTS_CA_BUNDLE / SSL_CERT_FILE.
    ВАЖНО: при использовании HTTP-прокси НЕ задаём кастомный SSL-контекст —
    aiohttp-socks может конфликтовать с ручным ssl в connector_init, что
    приводит к ProxyTimeoutError на long-polling.
    """
    proxy_url = os.environ.get("TG_PROXY_URL", "").strip()
    # timeout=120 — щедрый request timeout, чтобы нестабильный прокси успевал.
    session = AiohttpSession(proxy=proxy_url or None, timeout=120.0)

    # SSL-контекст применяем ТОЛЬКО без прокси (прямой HTTPS к api.telegram.org).
    if not proxy_url:
        ca_bundle_candidates = [
            os.environ.get("REQUESTS_CA_BUNDLE", ""),
            os.environ.get("SSL_CERT_FILE", ""),
            "/etc/ssl/certs/ca-certificates.crt",  # Debian/Ubuntu
            "/etc/ssl/cert.pem",  # Alpine/macOS
        ]
        ca_bundle = next((p for p in ca_bundle_candidates if p and os.path.exists(p)), None)
        if ca_bundle:
            ssl_ctx = ssl.create_default_context(cafile=ca_bundle)
            session._connector_init["ssl"] = ssl_ctx  # type: ignore[attr-defined]

    return session


def _mask_proxy(url: str) -> str:
    """Маскирует креды в URL прокси для безопасного логирования."""
    import re

    return re.sub(r"://([^:]+):([^@]+)@", r"://\1:***@", url)


async def main() -> None:
    configure_logging()
    log = get_logger("main")

    settings = get_settings()
    log.info("startup", tz_default=settings.timezone_default)

    # Логируем статус прокси ДО всех тяжёлых операций — чтобы увидеть его в логах
    proxy_url = os.environ.get("TG_PROXY_URL", "").strip()
    if proxy_url:
        log.info("telegram_proxy_will_use", proxy=_mask_proxy(proxy_url))
    else:
        log.info("telegram_proxy_disabled")

    # 1. Пул БД
    log.info("db_pool_creating")
    pool = await create_pool(settings)
    log.info("db_connected")

    # 2. Bot + Dispatcher (с опциональным прокси для обхода блокировки РКН)
    log.info("bot_session_creating")
    bot_session = _build_bot_session()
    bot = Bot(
        token=settings.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
        session=bot_session,
    )
    dp = Dispatcher(storage=MemoryStorage())
    dp.include_router(get_main_router())

    # 3. Scheduler
    scheduler = create_scheduler(bot)
    scheduler.start()
    log.info("scheduler_started")

    # 4. Long polling
    try:
        log.info("polling_started")
        # handle_as_tasks=True — каждый апдейт обрабатывается в отдельной таске,
        # что не блокирует polling при зависании одного обработчика.
        await dp.start_polling(bot, _pool=pool, handle_as_tasks=True)
    finally:
        scheduler.shutdown(wait=False)
        await close_pool()
        await bot.session.close()
        log.info("shutdown_complete")


def run() -> None:
    """Синхронная обёртка для запуска из CLI / Docker CMD."""
    asyncio.run(main())


if __name__ == "__main__":
    run()
