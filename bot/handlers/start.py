"""Хендлер /start, онбординг и главное меню (кнопки управления)."""

from __future__ import annotations

from zoneinfo import ZoneInfo, available_timezones

from aiogram import F, Router
from aiogram.filters import Command, CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot.db.pool import get_pool
from bot.db.repo import SubscriptionsRepo, UsersRepo
from bot.fsm.states import Onboarding
from bot.handlers.shared import esc
from bot.keyboards import (
    BTN_ADD,
    BTN_DELETE,
    BTN_HELP,
    BTN_HOLIDAYS,
    BTN_LIST,
    BTN_PREMIUM,
    BTN_SETTINGS,
    CB_CANCEL,
    CB_ONBOARD_TZ,
    cancel_keyboard,
    main_menu,
    timezone_keyboard,
)

router = Router(name="start")


WELCOME_TEXT = (
    "👋 <b>Привет! Я бот-напоминалка о днях рождения.</b>\n\n"
    "Я помогу не забыть поздравить близких, друзей и коллег вовремя "
    "и подскажу готовое поздравление.\n\n"
    "Для начала выбери свой часовой пояс — чтобы напоминания приходили вовремя:"
)

HELP_TEXT = (
    "📖 <b>Управление ботом — через кнопки внизу экрана:</b>\n\n"
    "➕ <b>Добавить</b> — добавить контакт (имя, дата рождения, кем приходится, "
    "увлечения)\n"
    "📋 <b>Список</b> — твои контакты и ближайшие дни рождения\n"
    "🎉 <b>Праздники</b> — добавляй свои праздники (День матери, День пограничника и "
    "любые другие) и привязывай их к контактам\n"
    "🗑 <b>Удалить</b> — удалить контакт\n"
    "⚙️ <b>Настройки</b> — часовой пояс, дни и время напоминаний\n"
    "⭐ <b>Premium</b> — оформить подписку\n"
    "❓ <b>Помощь</b> — это сообщение\n\n"
    "💡 На бесплатном тарифе можно добавить до 2 контактов. "
    "Premium открывает безлимит — 799 ⭐ (≈ 7$) на 30 дней."
)


@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext) -> None:
    await state.clear()
    # Удаляем команду /start пользователя
    try:
        await message.delete()
    except Exception:
        pass
    await message.answer(WELCOME_TEXT, reply_markup=timezone_keyboard())
    await state.set_state(Onboarding.timezone)


@router.message(Command("help"))
async def cmd_help(message: Message) -> None:
    try:
        await message.delete()
    except Exception:
        pass
    await message.answer(HELP_TEXT)


# ============================================================================
# Обработка кнопок главного меню (только вне FSM-диалогов)
# ============================================================================


@router.message(StateFilter(None), F.text == BTN_HELP)
async def btn_help(message: Message) -> None:
    """Кнопка '❓ Помощь'."""
    try:
        await message.delete()
    except Exception:
        pass
    await message.answer(HELP_TEXT)


@router.message(StateFilter(None), F.text == BTN_ADD)
async def btn_add(message: Message, state: FSMContext) -> None:
    """Кнопка '➕ Добавить' — делегирует в contacts.add_start."""
    from bot.handlers.contacts import add_start

    try:
        await message.delete()
    except Exception:
        pass
    await add_start(message, state)


@router.message(StateFilter(None), F.text == BTN_LIST)
async def btn_list(message: Message) -> None:
    """Кнопка '📋 Список' — делегирует в contacts.list_contacts."""
    from bot.handlers.contacts import list_contacts

    try:
        await message.delete()
    except Exception:
        pass
    await list_contacts(message)


@router.message(StateFilter(None), F.text == BTN_HOLIDAYS)
async def btn_holidays(message: Message, state: FSMContext) -> None:
    """Кнопка '🎉 Праздники' — делегирует в holidays.holidays_menu."""
    from bot.handlers.holidays import holidays_menu

    try:
        await message.delete()
    except Exception:
        pass
    await holidays_menu(message, state)


@router.message(StateFilter(None), F.text == BTN_DELETE)
async def btn_delete(message: Message, state: FSMContext) -> None:
    """Кнопка '🗑 Удалить' — делегирует в contacts.delete_start."""
    from bot.handlers.contacts import delete_start

    try:
        await message.delete()
    except Exception:
        pass
    await delete_start(message, state)


@router.message(StateFilter(None), F.text == BTN_SETTINGS)
async def btn_settings(message: Message, state: FSMContext) -> None:
    """Кнопка '⚙️ Настройки' — делегирует в settings.settings_menu."""
    from bot.handlers.settings import settings_menu

    try:
        await message.delete()
    except Exception:
        pass
    await settings_menu(message, state)


@router.message(StateFilter(None), F.text == BTN_PREMIUM)
async def btn_premium(message: Message) -> None:
    """Кнопка '⭐ Premium' — делегирует в premium.cmd_premium."""
    from bot.handlers.premium import cmd_premium

    try:
        await message.delete()
    except Exception:
        pass
    await cmd_premium(message)


# ============================================================================
# FSM онбординга (выбор часового пояса)
# ============================================================================


@router.message(StateFilter(Onboarding.timezone), F.text == "❌ Отмена")
async def onboarding_cancel(message: Message, state: FSMContext) -> None:
    await state.clear()
    try:
        await message.delete()
    except Exception:
        pass
    await message.answer(
        "Онбординг отменён. Часовой пояс нужен для корректных напоминаний. "
        "В любой момент: /start",
        reply_markup=main_menu(),
    )


@router.callback_query(F.data == CB_CANCEL, StateFilter(Onboarding.timezone))
async def onboarding_cancel_cb(cb: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await cb.message.answer(  # type: ignore[union-attr]
        "Онбординг отменён. /start — чтобы начать заново.", reply_markup=main_menu()
    )
    await cb.answer()


@router.callback_query(F.data.startswith(CB_ONBOARD_TZ))
async def onboarding_tz_cb(cb: CallbackQuery, state: FSMContext) -> None:
    """Обработка выбора часового пояса в онбординге.

    Внимание: фильтр StateFilter(Onboarding.timezone) НЕ используется, т.к.
    MemoryStorage теряет состояние при рестарте контейнера. Если пользователь
    кликнул по старой клавиатуре (из сообщения до рестарта) — state будет None,
    и callback уйдёт в нию («is not handled»). Этот хендлер перехватит
    выбор пояса в любом состоянии и завершит онбординг.
    """
    # Если мы в другом FSM-диалоге (настройки/добавление) — не перехватываем.
    current_state = await state.get_state()
    if current_state is not None and not current_state.endswith("Onboarding:timezone"):
        return  # пусть обработает целевой хендлер

    tz_value = cb.data.removeprefix(CB_ONBOARD_TZ)  # type: ignore[union-attr]

    if tz_value == "__manual":
        await state.set_state(Onboarding.timezone)
        await cb.message.answer(  # type: ignore[union-attr]
            "Введи свой часовой пояс в формате IANA "
            "(например, <code>Europe/Moscow</code> или <code>Asia/Almaty</code>):",
            reply_markup=cancel_keyboard(),
        )
        await cb.answer()
        return

    await _finalize_onboarding(cb, state, tz_value)


@router.message(StateFilter(Onboarding.timezone))
async def onboarding_tz_text(message: Message, state: FSMContext) -> None:
    tz_value = (message.text or "").strip()
    if tz_value not in available_timezones():
        try:
            await message.delete()
        except Exception:
            pass
        await message.answer(
            "❌ Не знаю такой часовой пояс. Попробуй ещё раз в формате "
            "<code>Europe/Moscow</code> или нажми ❌ Отмена.",
            reply_markup=cancel_keyboard(),
        )
        return
    try:
        await message.delete()
    except Exception:
        pass
    await _finalize_onboarding(message, state, tz_value)


async def _finalize_onboarding(
    event: Message | CallbackQuery,
    state: FSMContext,
    tz_value: str,
) -> None:
    """Сохраняет пользователя и завершает онбординг."""
    import structlog

    log = structlog.get_logger(__name__)
    message = event.message if isinstance(event, CallbackQuery) else event
    user_id = event.from_user.id

    try:
        pool = await get_pool()
        users = UsersRepo(pool)
        subs = SubscriptionsRepo(pool)

        log.info("onboarding_saving", user_id=user_id, tz=tz_value)
        await users.upsert(user_id, tz_value)
        log.info("onboarding_user_saved", user_id=user_id)
        await subs.ensure(user_id)
        log.info("onboarding_sub_ensured", user_id=user_id)
        await state.clear()

        try:
            ZoneInfo(tz_value)
            tz_label = tz_value
        except Exception:
            tz_label = tz_value

        await message.answer(  # type: ignore[union-attr]
            f"✅ Часовой пояс сохранён: <b>{esc(tz_label)}</b>\n\n"
            f"Теперь пользуйся кнопками меню внизу 👇",
            reply_markup=main_menu(),
        )
        if isinstance(event, CallbackQuery):
            await event.answer()
        log.info("onboarding_completed", user_id=user_id)
    except Exception as e:
        log.warning("onboarding_failed", user_id=user_id, error=str(e)[:300], error_type=type(e).__name__)
        try:
            await message.answer(  # type: ignore[union-attr]
                "⚠️ Не удалось сохранить настройки. Попробуй ещё раз: /start"
            )
        except Exception:
            pass
        if isinstance(event, CallbackQuery):
            await event.answer("Ошибка сохранения")


# ============================================================================
# Fallback для неизвестных текстовых сообщений (вне FSM) — подсказка
# ============================================================================


@router.message(StateFilter(None), F.text)
async def fallback_text(message: Message) -> None:
    """Реагирует на любой текст вне команд и FSM — подсказка про меню."""
    try:
        await message.delete()
    except Exception:
        pass
    await message.answer(
        "Используй кнопки меню внизу для управления ботами 👇",
        reply_markup=main_menu(),
    )
