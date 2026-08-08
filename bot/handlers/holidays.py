"""Хендлеры управления праздниками: команда /holidays, wizard создания, привязка к контактам."""

from __future__ import annotations

from datetime import date

from aiogram import F, Router
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot.calendar_utils import MONTH_LABELS_RU, WEEKDAY_LABELS_RU, holiday_occurrence
from bot.db.pool import get_pool
from bot.db.repo import ContactHolidaysRepo, ContactsRepo, HolidayDTO, HolidaysRepo
from bot.fsm.states import ManageHolidays
from bot.handlers.shared import esc, is_cancelled, sanitize_text
from bot.keyboards import (
    CB_CANCEL,
    CB_HOLIDAY_ADD,
    CB_HOLIDAY_CATEGORY,
    CB_HOLIDAY_DELETE,
    CB_HOLIDAY_EDIT_FIELD,
    CB_HOLIDAY_LINK,
    CB_HOLIDAY_LINK_TOGGLE,
    CB_HOLIDAY_MONTH,
    CB_HOLIDAY_NTH,
    CB_HOLIDAY_OPEN,
    CB_HOLIDAY_SAVE,
    CB_HOLIDAY_TYPE,
    CB_HOLIDAY_WEEKDAY,
    CB_HOLIDAYS_MENU,
    CB_SAVE_EDIT,
    holiday_actions_keyboard,
    holiday_category_keyboard,
    holiday_confirm_keyboard,
    holiday_edit_fields_keyboard,
    holiday_link_keyboard,
    holiday_type_keyboard,
    holidays_list_keyboard,
    main_menu,
    months_keyboard,
    nth_keyboard,
    weekdays_keyboard,
)
from bot.middlewares import delete_callback_message, delete_user_message

router = Router(name="holidays")


# ============================================================================
# /holidays — список праздников
# ============================================================================


@router.message(Command("holidays"))
async def holidays_menu(message: Message, state: FSMContext) -> None:
    """Открывает список праздников пользователя."""
    await state.clear()
    user_id = message.from_user.id  # type: ignore[assignment]
    pool = await get_pool()
    repo = HolidaysRepo(pool)
    holidays = await repo.list_by_user(user_id)

    await delete_user_message(message)
    await message.answer(
        "🎉 <b>Твои праздники</b>\n\n"
        + _format_holidays_list(holidays),
        reply_markup=holidays_list_keyboard(holidays),
    )


def _format_holidays_list(holidays: list[HolidayDTO]) -> str:
    """Форматирует список праздников для отображения."""
    if not holidays:
        return "Пока пусто. Нажми «Добавить праздник» 👇"
    lines: list[str] = []
    today = date.today()
    for h in holidays:
        status = "✅" if h.is_active else "❌"
        # Вычисляем следующую дату
        try:
            occ = holiday_occurrence(
                rule_type=h.rule_type,
                year=today.year,
                month=h.month,
                day=h.day,
                nth=h.nth,
                weekday=h.weekday,
            )
            date_str = occ.human_date
        except Exception:
            date_str = "—"
        lines.append(f"{status} <b>{esc(h.name)}</b> — {date_str}")
    return "\n".join(lines)


# ============================================================================
# Wizard: добавление праздника
# ============================================================================


@router.callback_query(F.data == CB_HOLIDAY_ADD)
async def holiday_add_start(cb: CallbackQuery, state: FSMContext) -> None:
    """Начало wizard'а добавления праздника — запрос названия."""
    await state.set_state(ManageHolidays.name)
    await state.update_data(
        name=None, rule_type=None, month=None, day=None,
        nth=None, weekday=None, category=None,
    )
    await cb.message.edit_text(  # type: ignore[union-attr]
        "➕ <b>Новый праздник</b>\n\nВведи название (например, «День матери»):",
        reply_markup=None,
    )
    await cb.answer()


@router.message(StateFilter(ManageHolidays.name))
async def holiday_name(message: Message, state: FSMContext) -> None:
    """Получено название — переходим к выбору типа даты."""
    if is_cancelled(message):
        await _cancel_holiday(state, message)
        return
    await delete_user_message(message)
    name = sanitize_text(message.text, max_length=100)
    if not name:
        await message.answer("Название не может быть пустым. Попробуй ещё раз:")
        return
    await state.update_data(name=name)
    await state.set_state(ManageHolidays.rule_type)
    await message.answer(
        f"📅 <b>{esc(name)}</b>\n\nВыбери тип даты:",
        reply_markup=holiday_type_keyboard(),
    )


@router.callback_query(StateFilter(ManageHolidays.rule_type), F.data.startswith(CB_HOLIDAY_TYPE))
async def holiday_type(cb: CallbackQuery, state: FSMContext) -> None:
    """Выбран тип даты — переходим к выбору месяца."""
    rule_type = cb.data.removeprefix(CB_HOLIDAY_TYPE)  # type: ignore[union-attr]
    # Нормализуем: 'fixed' | 'nth' → 'nth_weekday' | 'last' → 'last_weekday'
    if rule_type == "nth":
        rule_type = "nth_weekday"
    elif rule_type == "last":
        rule_type = "last_weekday"
    await state.update_data(rule_type=rule_type)
    await state.set_state(ManageHolidays.month)
    await cb.message.edit_text(  # type: ignore[union-attr]
        "📅 Выбери месяц:",
        reply_markup=months_keyboard(),
    )
    await cb.answer()


@router.callback_query(StateFilter(ManageHolidays.month), F.data.startswith(CB_HOLIDAY_MONTH))
async def holiday_month(cb: CallbackQuery, state: FSMContext) -> None:
    """Выбран месяц — для fixed переходим к вводу дня, для других — к выбору недели."""
    month = int(cb.data.removeprefix(CB_HOLIDAY_MONTH))  # type: ignore[union-attr]
    data = await state.get_data()
    rule_type = data.get("rule_type")
    await state.update_data(month=month)

    if rule_type == "fixed":
        await state.set_state(ManageHolidays.day)
        await cb.message.edit_text(  # type: ignore[union-attr]
            f"📅 Месяц: {MONTH_LABELS_RU[month].capitalize()}\n\n"
            "Введи день месяца (1-31):",
            reply_markup=None,
        )
    elif rule_type == "nth_weekday":
        await state.set_state(ManageHolidays.nth)
        await cb.message.edit_text(  # type: ignore[union-attr]
            f"📅 Месяц: {MONTH_LABELS_RU[month].capitalize()}\n\n"
            "Выбери номер недели:",
            reply_markup=nth_keyboard(),
        )
    elif rule_type == "last_weekday":
        await state.set_state(ManageHolidays.weekday)
        await cb.message.edit_text(  # type: ignore[union-attr]
            f"📅 Месяц: {MONTH_LABELS_RU[month].capitalize()}\n\n"
            "Выбери день недели (последний в месяце):",
            reply_markup=weekdays_keyboard(),
        )
    await cb.answer()


@router.message(StateFilter(ManageHolidays.day))
async def holiday_day(message: Message, state: FSMContext) -> None:
    """Введён день месяца (для fixed) — переходим к категории."""
    if is_cancelled(message):
        await _cancel_holiday(state, message)
        return
    await delete_user_message(message)
    try:
        day = int((message.text or "").strip())
        if not 1 <= day <= 31:
            raise ValueError
    except ValueError:
        await message.answer("❌ День — число от 1 до 31. Попробуй ещё раз:")
        return
    await state.update_data(day=day)
    await state.set_state(ManageHolidays.category)
    await message.answer("Выбери категорию праздника:", reply_markup=holiday_category_keyboard())


@router.callback_query(StateFilter(ManageHolidays.nth), F.data.startswith(CB_HOLIDAY_NTH))
async def holiday_nth(cb: CallbackQuery, state: FSMContext) -> None:
    """Выбран номер недели — переходим к выбору дня недели."""
    nth = int(cb.data.removeprefix(CB_HOLIDAY_NTH))  # type: ignore[union-attr]
    await state.update_data(nth=nth)
    await state.set_state(ManageHolidays.weekday)
    await cb.message.edit_text(  # type: ignore[union-attr]
        "Выбери день недели:",
        reply_markup=weekdays_keyboard(),
    )
    await cb.answer()


@router.callback_query(StateFilter(ManageHolidays.weekday), F.data.startswith(CB_HOLIDAY_WEEKDAY))
async def holiday_weekday(cb: CallbackQuery, state: FSMContext) -> None:
    """Выбран день недели — переходим к категории."""
    weekday = int(cb.data.removeprefix(CB_HOLIDAY_WEEKDAY))  # type: ignore[union-attr]
    await state.update_data(weekday=weekday)
    await state.set_state(ManageHolidays.category)
    await cb.message.edit_text(  # type: ignore[union-attr]
        "Выбери категорию праздника:",
        reply_markup=holiday_category_keyboard(),
    )
    await cb.answer()


@router.callback_query(StateFilter(ManageHolidays.confirm), F.data == CB_HOLIDAY_SAVE)
async def holiday_save(cb: CallbackQuery, state: FSMContext) -> None:
    """Подтверждение создания праздника — запись в БД."""
    data = await state.get_data()
    user_id = cb.from_user.id
    pool = await get_pool()
    repo = HolidaysRepo(pool)
    try:
        holiday = await repo.add(
            user_id=user_id,
            name=data["name"],
            rule_type=data["rule_type"],
            category=data.get("category", "personal"),
            month=data.get("month"),
            day=data.get("day"),
            nth=data.get("nth"),
            weekday=data.get("weekday"),
        )
    except Exception as e:
        await cb.message.answer(  # type: ignore[union-attr]
            f"❌ Не удалось сохранить праздник: {e.__class__.__name__}.",
            reply_markup=main_menu(),
        )
        await state.clear()
        await cb.answer()
        return

    # Предлагаем привязать к контактам
    contacts_repo = ContactsRepo(pool)
    contacts = await contacts_repo.list_by_user(user_id)
    if contacts:
        ch_repo = ContactHolidaysRepo(pool)
        linked_ids = await ch_repo.list_linked_contact_ids(holiday.id)  # пусто, т.к. только создан
        await state.set_state(ManageHolidays.link)
        await cb.message.edit_text(  # type: ignore[union-attr]
            f"✅ Праздник <b>{esc(holiday.name)}</b> созден!\n\n"
            "Хочешь привязать его к контактам? Выбери контакты:",
            reply_markup=holiday_link_keyboard(holiday.id, contacts, linked_ids),
        )
    else:
        await state.clear()
        await cb.message.edit_text(  # type: ignore[union-attr]
            f"✅ Праздник <b>{esc(holiday.name)}</b> создан!",
            reply_markup=None,
        )
        await cb.message.answer(  # type: ignore[union-attr]
            "Выбери действие в меню 👇",
            reply_markup=main_menu(),
        )
    await cb.answer()


@router.callback_query(StateFilter(ManageHolidays.link), F.data.startswith(CB_HOLIDAY_LINK_TOGGLE))
async def holiday_link_toggle(cb: CallbackQuery, state: FSMContext) -> None:
    """Toggle привязки праздника к контакту."""
    parts = cb.data.removeprefix(CB_HOLIDAY_LINK_TOGGLE).split(":")  # type: ignore[union-attr]
    holiday_id = int(parts[0])
    contact_id = int(parts[1])
    user_id = cb.from_user.id
    pool = await get_pool()
    ch_repo = ContactHolidaysRepo(pool)
    contacts_repo = ContactsRepo(pool)

    # Переключатель: если уже привязан — отвязать, иначе привязать.
    linked_now = await ch_repo.list_linked_contact_ids(holiday_id)
    if contact_id in linked_now:
        await ch_repo.unlink(contact_id, holiday_id)
    else:
        await ch_repo.link(contact_id, holiday_id)

    # Перерисуем клавиатуру одним запросом.
    contacts = await contacts_repo.list_by_user(user_id)
    linked_ids = await ch_repo.list_linked_contact_ids(holiday_id)
    try:
        await cb.message.edit_reply_markup(  # type: ignore[union-attr]
            reply_markup=holiday_link_keyboard(holiday_id, contacts, linked_ids),
        )
    except Exception:
        pass
    await cb.answer()


@router.callback_query(StateFilter(ManageHolidays.link), F.data.startswith(CB_SAVE_EDIT))
async def holiday_link_done(cb: CallbackQuery, state: FSMContext) -> None:
    """Завершение привязки праздника к контактам."""
    await state.clear()
    await cb.message.edit_text(  # type: ignore[union-attr]
        "✅ Готово! Праздник сохранён.",
        reply_markup=None,
    )
    await cb.message.answer(  # type: ignore[union-attr]
        "Выбери действие в меню 👇",
        reply_markup=main_menu(),
    )
    await cb.answer()


# ============================================================================
# Подменю действий праздника (открытие из списка)
# ============================================================================


@router.callback_query(F.data == CB_HOLIDAYS_MENU)
async def holiday_back_to_list(cb: CallbackQuery, state: FSMContext) -> None:
    """Возврат к списку праздников из подменю действий."""
    await state.clear()
    user_id = cb.from_user.id
    pool = await get_pool()
    repo = HolidaysRepo(pool)
    holidays = await repo.list_by_user(user_id)
    await cb.message.edit_text(  # type: ignore[union-attr]
        "🎉 <b>Твои праздники</b>\n\n" + _format_holidays_list(holidays),
        reply_markup=holidays_list_keyboard(holidays),
    )
    await cb.answer()


@router.callback_query(F.data.startswith(CB_HOLIDAY_OPEN))
async def holiday_open_actions(cb: CallbackQuery, state: FSMContext) -> None:
    """Открывает подменю действий праздника (Изменить/Вкл-Выкл/Привязать/Удалить)."""
    payload = cb.data.removeprefix(CB_HOLIDAY_OPEN)  # type: ignore[union-attr]
    # Может быть с суффиксом :toggle
    parts = payload.split(":")
    holiday_id = int(parts[0])
    user_id = cb.from_user.id
    pool = await get_pool()
    repo = HolidaysRepo(pool)

    # Обработка переключения is_active (если есть суффикс :toggle)
    if len(parts) > 1 and parts[1] == "toggle":
        holiday = await repo.get(holiday_id, user_id)
        if holiday is None:
            await cb.answer("Праздник не найден.", show_alert=True)
            return
        await repo.toggle_active(holiday_id, user_id, not holiday.is_active)
        holiday = await repo.get(holiday_id, user_id)  # обновлённый
        assert holiday is not None
    else:
        holiday = await repo.get(holiday_id, user_id)
        if holiday is None:
            await cb.answer("Праздник не найден.", show_alert=True)
            return

    await state.clear()
    # Краткое описание праздника
    try:
        occ = holiday_occurrence(
            rule_type=holiday.rule_type,
            year=date.today().year,
            month=holiday.month,
            day=holiday.day,
            nth=holiday.nth,
            weekday=holiday.weekday,
        )
        date_line = f" ({esc(occ.human_date)})"
    except Exception:
        date_line = ""
    await cb.message.edit_text(  # type: ignore[union-attr]
        f"🎉 <b>{esc(holiday.name)}</b>{date_line}\n\nВыбери действие:",
        reply_markup=holiday_actions_keyboard(holiday.id, holiday.is_active),
    )
    await cb.answer()


@router.callback_query(F.data.startswith(CB_HOLIDAY_LINK))
async def holiday_link_open(cb: CallbackQuery, state: FSMContext) -> None:
    """Открытие экрана привязки праздника к контактам."""
    holiday_id = int(cb.data.removeprefix(CB_HOLIDAY_LINK))  # type: ignore[union-attr]
    user_id = cb.from_user.id
    pool = await get_pool()
    contacts_repo = ContactsRepo(pool)
    ch_repo = ContactHolidaysRepo(pool)

    contacts = await contacts_repo.list_by_user(user_id)
    if not contacts:
        await cb.answer("У тебя пока нет контактов.", show_alert=True)
        return

    linked_ids = await ch_repo.list_linked_contact_ids(holiday_id)

    await state.set_state(ManageHolidays.link)
    await state.update_data(holiday_id=holiday_id)
    await cb.message.edit_text(  # type: ignore[union-attr]
        "🔗 Выбери контакты, к которым привязать праздник:",
        reply_markup=holiday_link_keyboard(holiday_id, contacts, linked_ids),
    )
    await cb.answer()


# ============================================================================
# Редактирование праздника
# ============================================================================


@router.callback_query(F.data.startswith(CB_HOLIDAY_EDIT_FIELD))
async def holiday_edit_select_field(cb: CallbackQuery, state: FSMContext) -> None:
    """Открывает меню выбора поля для редактирования, либо начинает ввод значения."""
    payload = cb.data.removeprefix(CB_HOLIDAY_EDIT_FIELD)  # type: ignore[union-attr]
    parts = payload.split(":")
    holiday_id = int(parts[0])
    field = parts[1] if len(parts) > 1 else None

    user_id = cb.from_user.id
    pool = await get_pool()
    repo = HolidaysRepo(pool)
    holiday = await repo.get(holiday_id, user_id)
    if holiday is None:
        await cb.answer("Праздник не найден.", show_alert=True)
        return

    if field is None:
        # Показываем меню выбора поля
        await state.clear()
        await state.set_state(ManageHolidays.edit_field)
        await state.update_data(holiday_id=holiday_id)
        await cb.message.edit_text(  # type: ignore[union-attr]
            f"✏️ <b>Редактирование:</b> {esc(holiday.name)}\n\n"
            "Нажми на поле, чтобы изменить его:",
            reply_markup=holiday_edit_fields_keyboard(holiday_id, holiday),
        )
        await cb.answer()
        return

    # Конкретное поле выбрано → переход к вводу/выбору значения
    await state.set_state(ManageHolidays.edit_value)
    await state.update_data(holiday_id=holiday_id, editing_field=field)

    if field == "name":
        await cb.message.edit_text(  # type: ignore[union-attr]
            "Введи новое название праздника:",
            reply_markup=None,
        )
    elif field == "date":
        # Для смены даты запускаем тот же wizard выбора типа/месяца/дня.
        await state.set_state(ManageHolidays.rule_type)
        await state.update_data(holiday_id=holiday_id, editing_field="date")
        await cb.message.edit_text(  # type: ignore[union-attr]
            "📅 Выбери новый тип даты:",
            reply_markup=holiday_type_keyboard(),
        )
    elif field == "category":
        await cb.message.edit_text(  # type: ignore[union-attr]
            "Выбери новую категорию:",
            reply_markup=holiday_category_keyboard(),
        )
    await cb.answer()


@router.message(StateFilter(ManageHolidays.edit_value))
async def holiday_edit_input(message: Message, state: FSMContext) -> None:
    """Ввод нового значения для редактируемого поля праздника."""
    if is_cancelled(message):
        await _cancel_edit_holiday(state, message)
        return

    await delete_user_message(message)
    data = await state.get_data()
    field = data.get("editing_field")
    holiday_id = data.get("holiday_id")

    if field is None or holiday_id is None:
        await state.clear()
        return

    user_id = message.from_user.id  # type: ignore[assignment]
    text = (message.text or "").strip()
    pool = await get_pool()
    repo = HolidaysRepo(pool)

    field_kwargs: dict = {}
    if field == "name":
        name = sanitize_text(text, max_length=100)
        if not name:
            await message.answer("Название не может быть пустым. Попробуй ещё раз:")
            return
        field_kwargs["name"] = name
    else:
        # Неизвестное поле
        await state.clear()
        return

    updated = await repo.update_partial(holiday_id, user_id, **field_kwargs)
    if updated is None:
        await message.answer("Не удалось сохранить (праздник не найден).", reply_markup=main_menu())
        await state.clear()
        return

    # Возвращаемся в меню выбора поля
    await state.set_state(ManageHolidays.edit_field)
    await message.answer(
        f"✏️ <b>Редактирование:</b> {esc(updated.name)}\n\n"
        "Нажми на поле, чтобы изменить его:",
        reply_markup=holiday_edit_fields_keyboard(updated.id, updated),
    )


# Перехватчик: при редактировании даты wizard проходит через rule_type → month → ...
# После выбора категории (последний шаг wizard даты) нужно сохранить и вернуться.
# Но т.к. wizard создания и редактирования используют одни и те же states,
# отличаем их по наличию holiday_id в state data.


@router.callback_query(
    StateFilter(ManageHolidays.category),
    F.data.startswith(CB_HOLIDAY_CATEGORY),
)
async def holiday_wizard_or_edit_category(cb: CallbackQuery, state: FSMContext) -> None:
    """Разветвление: wizard создания ИЛИ завершение редактирования даты/категории."""
    category = cb.data.removeprefix(CB_HOLIDAY_CATEGORY)  # type: ignore[union-attr]
    data = await state.get_data()
    holiday_id = data.get("holiday_id")
    editing_field = data.get("editing_field")

    # Если есть holiday_id и editing_field — это редактирование
    if holiday_id is not None and editing_field is not None:
        user_id = cb.from_user.id
        pool = await get_pool()
        repo = HolidaysRepo(pool)

        if editing_field == "date":
            # При редактировании даты — обновляем rule_type/month/day/nth/weekday
            updated = await repo.update_partial(
                holiday_id,
                user_id,
                rule_type=data.get("rule_type"),
                month=data.get("month"),
                day=data.get("day"),
                nth=data.get("nth"),
                weekday=data.get("weekday"),
            )
        else:
            # Редактирование категории
            updated = await repo.update_partial(holiday_id, user_id, category=category)

        if updated is None:
            await cb.answer("Праздник не найден.", show_alert=True)
            await state.clear()
            return

        await state.set_state(ManageHolidays.edit_field)
        await state.update_data(editing_field=None)
        await cb.message.edit_text(  # type: ignore[union-attr]
            f"✏️ <b>Редактирование:</b> {esc(updated.name)}\n\n"
            "Нажми на поле, чтобы изменить его:",
            reply_markup=holiday_edit_fields_keyboard(updated.id, updated),
        )
        await cb.answer()
        return

    # Иначе — это wizard создания, продолжаем стандартный flow
    await state.update_data(category=category)
    await state.set_state(ManageHolidays.confirm)

    summary = _build_summary(data)
    await cb.message.edit_text(  # type: ignore[union-attr]
        summary,
        reply_markup=holiday_confirm_keyboard(),
    )
    await cb.answer()


async def _cancel_edit_holiday(state: FSMContext, message: Message) -> None:
    """Отмена редактирования праздника."""
    await state.clear()
    await delete_user_message(message)
    await message.answer("Редактирование отменено.", reply_markup=main_menu())


# ============================================================================
# Удаление праздника
# ============================================================================


@router.callback_query(F.data.startswith(CB_HOLIDAY_DELETE))
async def holiday_delete(cb: CallbackQuery, state: FSMContext) -> None:
    """Удаление праздника из подменю действий."""
    holiday_id = int(cb.data.removeprefix(CB_HOLIDAY_DELETE))  # type: ignore[union-attr]
    user_id = cb.from_user.id
    pool = await get_pool()
    repo = HolidaysRepo(pool)
    deleted = await repo.delete(holiday_id, user_id)

    await state.clear()
    if deleted:
        holidays = await repo.list_by_user(user_id)
        await cb.message.edit_text(  # type: ignore[union-attr]
            "🗑 Праздник удалён.\n\n" + _format_holidays_list(holidays),
            reply_markup=holidays_list_keyboard(holidays),
        )
        await cb.answer("Праздник удалён.")
    else:
        await cb.answer("Не удалось удалить (праздник не найден).", show_alert=True)


# ============================================================================
# Отмена wizard'а
# ============================================================================


@router.callback_query(StateFilter(ManageHolidays), F.data == CB_CANCEL)
async def holiday_cancel_cb(cb: CallbackQuery, state: FSMContext) -> None:
    """Отмена wizard'а по inline-кнопке."""
    await state.clear()
    await delete_callback_message(cb)
    await cb.message.answer(  # type: ignore[union-attr]
        "Добавление праздника отменено.",
        reply_markup=main_menu(),
    )
    await cb.answer()


async def _cancel_holiday(state: FSMContext, message: Message) -> None:
    """Отмена wizard'а по текстовой кнопке ❌ Отмена."""
    await state.clear()
    await delete_user_message(message)
    await message.answer("Добавление праздника отменено.", reply_markup=main_menu())


# ============================================================================
# Вспомогательные функции
# ============================================================================


def _build_summary(data: dict) -> str:
    """Сводка праздника для предпросмотра перед сохранением."""
    parts = ["<b>Проверь данные праздника:</b>\n"]
    parts.append(f"🎉 Название: <b>{esc(data.get('name'))}</b>")

    rule_type = data.get("rule_type")
    month = data.get("month")
    day = data.get("day")
    nth = data.get("nth")
    weekday = data.get("weekday")

    if rule_type == "fixed":
        date_desc = f"{day} {MONTH_LABELS_RU.get(month, '')}"
    elif rule_type == "nth_weekday":
        nth_words = {1: "первый", 2: "второй", 3: "третий", 4: "четвёртый", 5: "пятый"}
        date_desc = (
            f"{nth_words.get(nth, nth)} "
            f"{WEEKDAY_LABELS_RU.get(weekday, '')} {MONTH_LABELS_RU.get(month, '')}"
        )
    elif rule_type == "last_weekday":
        date_desc = (
            f"последний {WEEKDAY_LABELS_RU.get(weekday, '')} "
            f"{MONTH_LABELS_RU.get(month, '')}"
        )
    else:
        date_desc = "—"

    parts.append(f"📅 Дата: {date_desc}")

    # Вычислим конкретную дату в текущем году для предпросмотра
    try:
        occ = holiday_occurrence(
            rule_type=rule_type,
            year=date.today().year,
            month=month,
            day=day,
            nth=nth,
            weekday=weekday,
        )
        parts.append(f"📌 В {date.today().year} году: {esc(occ.human_date)}")
    except Exception:
        pass

    cat_labels = {
        "professional": "💼 Профессиональный",
        "family": "👪 Семейный",
        "personal": "👤 Личный",
    }
    parts.append(f"🏷 Категория: {cat_labels.get(data.get('category'), data.get('category'))}")

    return "\n".join(parts)
