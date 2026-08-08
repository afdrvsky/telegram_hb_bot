"""Хендлер /settings и FSM изменения настроек."""

from __future__ import annotations

from zoneinfo import ZoneInfo, available_timezones

from aiogram import F, Router
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot.db.pool import get_pool
from bot.db.repo import UsersRepo
from bot.fsm.states import SettingsFlow
from bot.handlers.shared import format_reminder_days, is_cancelled
from bot.keyboards import (
    CB_CANCEL,
    CB_ONBOARD_TZ,
    CB_SETTINGS,
    CB_SETTINGS_DAYS,
    CB_SETTINGS_TIME,
    cancel_keyboard,
    main_menu,
    settings_days_keyboard,
    settings_keyboard,
    settings_time_keyboard,
    timezone_keyboard,
)
from bot.middlewares import delete_user_message

router = Router(name="settings")


@router.message(Command("settings"))
async def settings_menu(message: Message, state: FSMContext) -> None:
    await state.clear()
    user_id = message.from_user.id  # type: ignore[assignment]
    pool = await get_pool()
    users = UsersRepo(pool)
    user = await users.get(user_id)
    if user is None:
        await delete_user_message(message)
        await message.answer("Сначала пройди онбординг: /start")
        return

    await delete_user_message(message)
    info = (
        f"⚙️ <b>Твои настройки</b>\n\n"
        f"🌍 Часовой пояс: <code>{user.timezone}</code>\n"
        f"🔔 Напоминать: {format_reminder_days(user.reminder_days)}\n"
        f"🕐 Время: <code>{user.reminder_time.strftime('%H:%M')}</code>\n\n"
        f"Что изменить?"
    )
    await message.answer(info, reply_markup=settings_keyboard())


@router.callback_query(F.data.startswith(CB_SETTINGS))
async def settings_open(cb: CallbackQuery, state: FSMContext) -> None:
    """Открывает выбор настройки — обновляем то же сообщение in-place."""
    target = cb.data.removeprefix(CB_SETTINGS)  # type: ignore[union-attr]
    if target == "tz":
        await state.set_state(SettingsFlow.timezone)
        await cb.message.edit_text(  # type: ignore[union-attr]
            "Выбери новый часовой пояс:",
            reply_markup=timezone_keyboard(prefix=CB_ONBOARD_TZ),
        )
    elif target == "days":
        await cb.message.edit_text(  # type: ignore[union-attr]
            "Выбери дни напоминаний:",
            reply_markup=settings_days_keyboard(),
        )
    elif target == "time":
        await cb.message.edit_text(  # type: ignore[union-attr]
            "Выбери время напоминаний:",
            reply_markup=settings_time_keyboard(),
        )
    await cb.answer()


# ----- Часовой пояс ----------------------------------------------------------


@router.callback_query(StateFilter(SettingsFlow.timezone), F.data.startswith(CB_ONBOARD_TZ))
async def settings_tz_cb(cb: CallbackQuery, state: FSMContext) -> None:
    tz_value = cb.data.removeprefix(CB_ONBOARD_TZ)  # type: ignore[union-attr]
    if tz_value == "__manual":
        await cb.message.edit_text(  # type: ignore[union-attr]
            "Введи часовой пояс (например, <code>Europe/Moscow</code>):",
            reply_markup=None,
        )
        await cb.answer()
        return
    await _save_tz(cb, state, tz_value)


@router.message(StateFilter(SettingsFlow.timezone))
async def settings_tz_text(message: Message, state: FSMContext) -> None:
    if is_cancelled(message):
        await state.clear()
        await delete_user_message(message)
        await message.answer("Изменение часового пояса отменено.", reply_markup=main_menu())
        return
    tz_value = (message.text or "").strip()
    if tz_value not in available_timezones():
        await delete_user_message(message)
        await message.answer(
            "❌ Не знаю такой пояс. Попробуй ещё раз или нажми ❌ Отмена.",
            reply_markup=cancel_keyboard(),
        )
        return
    await delete_user_message(message)
    await _save_tz(message, state, tz_value)


async def _save_tz(event: Message | CallbackQuery, state: FSMContext, tz_value: str) -> None:
    message = event.message if isinstance(event, CallbackQuery) else event
    user_id = event.from_user.id
    pool = await get_pool()
    users = UsersRepo(pool)
    await users.update_timezone(user_id, tz_value)
    await state.clear()
    try:
        ZoneInfo(tz_value)
        label = tz_value
    except Exception:
        label = tz_value
    await message.answer(  # type: ignore[union-attr]
        f"✅ Часовой пояс изменён: <b>{label}</b>",
        reply_markup=main_menu(),
    )
    if isinstance(event, CallbackQuery):
        await event.answer()


# ----- Дни напоминаний -------------------------------------------------------


@router.callback_query(F.data.startswith(CB_SETTINGS_DAYS))
async def settings_days_cb(cb: CallbackQuery) -> None:
    raw = cb.data.removeprefix(CB_SETTINGS_DAYS)  # type: ignore[union-attr]
    try:
        days = [int(x) for x in raw.split(",") if x != ""]
    except ValueError:
        await cb.answer("Некорректный выбор", show_alert=True)
        return
    user_id = cb.from_user.id
    pool = await get_pool()
    users = UsersRepo(pool)
    await users.update_reminder_days(user_id, days)
    # Обновляем то же сообщение in-place
    await cb.message.edit_text(  # type: ignore[union-attr]
        f"✅ Дни напоминаний обновлены: {format_reminder_days(days)}",
        reply_markup=None,
    )
    await cb.message.answer(  # type: ignore[union-attr]
        "Выбери действие в меню 👇",
        reply_markup=main_menu(),
    )
    await cb.answer()


# ----- Время напоминаний -----------------------------------------------------


@router.callback_query(F.data.startswith(CB_SETTINGS_TIME))
async def settings_time_cb(cb: CallbackQuery) -> None:
    """Выбор времени напоминаний — только целые часы (ЧЧ:00)."""
    raw = cb.data.removeprefix(CB_SETTINGS_TIME)  # type: ignore[union-attr]
    from datetime import time

    try:
        hh, mm = raw.split(":")
        t = time(int(hh), int(mm))
    except (ValueError, AttributeError):
        await cb.answer("Некорректное время", show_alert=True)
        return
    user_id = cb.from_user.id
    pool = await get_pool()
    users = UsersRepo(pool)
    await users.update_reminder_time(user_id, t)
    # Обновляем то же сообщение in-place
    await cb.message.edit_text(  # type: ignore[union-attr]
        f"✅ Время напоминаний обновлено: <b>{t.strftime('%H:%M')}</b>",
        reply_markup=None,
    )
    await cb.message.answer(  # type: ignore[union-attr]
        "Выбери действие в меню 👇",
        reply_markup=main_menu(),
    )
    await cb.answer()


@router.callback_query(F.data == CB_CANCEL)
async def settings_cancel(cb: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await cb.message.edit_text(  # type: ignore[union-attr]
        "Действие отменено.",
        reply_markup=None,
    )
    await cb.message.answer(  # type: ignore[union-attr]
        "Выбери действие в меню 👇",
        reply_markup=main_menu(),
    )
    await cb.answer()
