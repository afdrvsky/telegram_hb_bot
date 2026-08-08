"""Пакет хендлеров aiogram."""

from __future__ import annotations

from aiogram import Router


def get_main_router() -> Router:
    """Собирает главный роутер из всех хендлеров.

    Порядок подключения роутеров важен:
    1. Узкие callback-хендлеры напоминаний (callbacks).
    2. Платежи (premium).
    3. FSM контактов, праздников и настроек.
    4. Команды + кнопки главного меню + fallback (start) — ПОСЛЕДНИМ,
       т.к. содержит catch-all fallback для текста вне FSM.
    """
    from bot.handlers import (
        callbacks as cb_module,
    )
    from bot.handlers import (
        contacts as contacts_module,
    )
    from bot.handlers import (
        holidays as holidays_module,
    )
    from bot.handlers import (
        premium as premium_module,
    )
    from bot.handlers import (
        settings as settings_module,
    )
    from bot.handlers import (
        start as start_module,
    )

    router = Router(name="main")
    # Узкие роутеры подключаем первыми
    router.include_router(cb_module.router)
    router.include_router(premium_module.router)
    router.include_router(contacts_module.router)
    router.include_router(holidays_module.router)
    router.include_router(settings_module.router)
    # start — последним (содержит fallback для произвольного текста)
    router.include_router(start_module.router)
    return router
