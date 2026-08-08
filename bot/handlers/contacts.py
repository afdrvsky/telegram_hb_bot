"""Хендлеры управления контактами: /add, /list, /delete, редактирование (FSM)."""

from __future__ import annotations

from datetime import date

from aiogram import F, Router
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot.db.pool import get_pool
from bot.db.repo import ContactDTO, ContactsRepo
from bot.fsm.states import AddContact, DeleteContact, EditContact
from bot.handlers.shared import (
    esc,
    fmt_contact_line,
    is_cancelled,
    sanitize_text,
    validate_birth_date,
)
from bot.keyboards import (
    CB_CANCEL,
    CB_CONFIRM_ADD,
    CB_CONTACT_ACTION,
    CB_EDIT_FIELD,
    CB_RELATION_GROUP,
    CB_SAVE_EDIT,
    cancel_keyboard,
    confirm_add_keyboard,
    contacts_list_keyboard,
    edit_contact_keyboard,
    edit_select_keyboard,
    main_menu,
    relation_group_keyboard,
    skip_or_cancel_keyboard,
)
from bot.middlewares import (
    LAST_BOT_MSG_KEY,
    cleanup_dialog,
    delete_callback_message,
    delete_user_message,
    replace_bot_message,
)
from bot.services.access import AccessService

router = Router(name="contacts")


@router.message(Command("add"))
async def add_start(message: Message, state: FSMContext) -> None:
    """Точка входа в FSM добавления контакта с проверкой лимита."""
    user_id = message.from_user.id  # type: ignore[assignment]
    pool = await get_pool()
    access = AccessService(pool)

    decision = await access.can_add_contact(user_id)
    if not decision.allowed:
        from bot.keyboards import premium_keyboard

        await delete_user_message(message)
        await message.answer(
            f"🔒 <b>Лимит бесплатного тарифа исчерпан</b>\n\n"
            f"На бесплатном тарифе можно добавить до {decision.limit} контактов. "
            f"У тебя уже {decision.contacts_count}.\n\n"
            f"Оформи Premium — и добавляй без ограничений:",
            reply_markup=premium_keyboard(),
        )
        return

    await state.set_state(AddContact.name)
    await state.update_data(**{LAST_BOT_MSG_KEY: None})
    msg = await message.answer(
        "➕ <b>Добавление контакта</b>\n\nВведи имя человека:",
        reply_markup=cancel_keyboard(),
    )
    await state.update_data(**{LAST_BOT_MSG_KEY: msg.message_id})


# ============================================================================
# Шаг 1: имя
# ============================================================================


@router.message(StateFilter(AddContact.name))
async def add_name(message: Message, state: FSMContext) -> None:
    if is_cancelled(message):
        await _cancel_add(state, message)
        return
    await delete_user_message(message)
    name = (message.text or "").strip()
    if not name or len(name) > 100:
        await replace_bot_message(
            message,
            state,
            text="Имя не может быть пустым или длиннее 100 символов. Попробуй ещё раз:",
            reply_markup=cancel_keyboard(),
        )
        return
    await state.update_data(name=name)
    await state.set_state(AddContact.birth_date)
    await replace_bot_message(
        message,
        state,
        text=(
            "🎂 Введи дату рождения в формате <code>ДД.ММ</code> или <code>ДД.ММ.ГГГГ</code>.\n"
            "Пример: <code>15.06</code> или <code>15.06.1990</code>"
        ),
        reply_markup=cancel_keyboard(),
    )


# ============================================================================
# Шаг 2: дата рождения
# ============================================================================


@router.message(StateFilter(AddContact.birth_date))
async def add_birth_date(message: Message, state: FSMContext) -> None:
    if is_cancelled(message):
        await _cancel_add(state, message)
        return
    await delete_user_message(message)
    parsed = validate_birth_date(message.text or "")
    if parsed is None:
        await replace_bot_message(
            message,
            state,
            text=(
                "❌ Не понял дату. Формат: <code>ДД.ММ</code> или <code>ДД.ММ.ГГГГ</code>. "
                "Например, <code>15.06</code> или <code>15.06.1990</code>"
            ),
            reply_markup=cancel_keyboard(),
        )
        return

    birth_md, birth_year = parsed
    await state.update_data(birth_md=birth_md, birth_year=birth_year)
    await state.set_state(AddContact.relation)
    await replace_bot_message(
        message,
        state,
        text="🤔 Кем приходится этот человек? (родственник, коллега, друг и т.д.)",
        reply_markup=cancel_keyboard(),
    )


# ============================================================================
# Шаг 3: кем приходится (свободный текст)
# ============================================================================


@router.message(StateFilter(AddContact.relation))
async def add_relation(message: Message, state: FSMContext) -> None:
    if is_cancelled(message):
        await _cancel_add(state, message)
        return
    await delete_user_message(message)
    relation = sanitize_text(message.text, max_length=100)
    await state.update_data(relation=relation)
    await state.set_state(AddContact.relation_group)
    await replace_bot_message(
        message,
        state,
        text="Выбери группу (для подбора поздравления):",
        reply_markup=relation_group_keyboard(),
    )


# ============================================================================
# Шаг 4: группа родства (inline-кнопка)
# ============================================================================


@router.callback_query(StateFilter(AddContact.relation_group), F.data.startswith(CB_RELATION_GROUP))
async def add_relation_group(cb: CallbackQuery, state: FSMContext) -> None:
    group = cb.data.removeprefix(CB_RELATION_GROUP)  # type: ignore[union-attr]
    await state.update_data(relation_group=group)
    await state.set_state(AddContact.hobbies)
    # Удаляем предыдущее сообщение бота (с inline-кнопками групп)
    await cleanup_dialog(state, cb.message.chat.id, cb.bot)  # type: ignore[union-attr]
    msg = await cb.message.answer(  # type: ignore[union-attr]
        "🎯 Какие у человека увлечения? (можно пропустить)",
        reply_markup=skip_or_cancel_keyboard(),
    )
    await state.update_data(**{LAST_BOT_MSG_KEY: msg.message_id})
    await cb.answer()


# ============================================================================
# Шаг 5: увлечения
# ============================================================================


@router.message(StateFilter(AddContact.hobbies))
async def add_hobbies(message: Message, state: FSMContext) -> None:
    if is_cancelled(message):
        await _cancel_add(state, message)
        return
    await delete_user_message(message)
    hobbies: str | None = None
    if message.text and not _is_skip(message.text):
        hobbies = sanitize_text(message.text, max_length=200)
    await state.update_data(hobbies=hobbies)
    await state.set_state(AddContact.occupation)
    await replace_bot_message(
        message,
        state,
        text="💼 Род деятельности человека? (опционально, можно пропустить)",
        reply_markup=skip_or_cancel_keyboard(),
    )


# ============================================================================
# Шаг 6: род деятельности + подтверждение
# ============================================================================


@router.message(StateFilter(AddContact.occupation))
async def add_occupation(message: Message, state: FSMContext) -> None:
    if is_cancelled(message):
        await _cancel_add(state, message)
        return
    await delete_user_message(message)
    occupation: str | None = None
    if message.text and not _is_skip(message.text):
        occupation = sanitize_text(message.text, max_length=200)
    await state.update_data(occupation=occupation)

    data = await state.get_data()
    await state.set_state(AddContact.confirm)

    summary = _build_summary(data)
    await replace_bot_message(
        message,
        state,
        text=summary,
        reply_markup=confirm_add_keyboard(),
        parse_mode="HTML",
    )


# ============================================================================
# Подтверждение / Отмена
# ============================================================================


@router.callback_query(StateFilter(AddContact.confirm), F.data == CB_CONFIRM_ADD)
async def confirm_add(cb: CallbackQuery, state: FSMContext) -> None:
    user_id = cb.from_user.id
    data = await state.get_data()
    pool = await get_pool()
    contacts = ContactsRepo(pool)

    try:
        await contacts.add(
            user_id=user_id,
            name=data["name"],
            birth_md=data["birth_md"],
            birth_year=data.get("birth_year"),
            relation=data.get("relation"),
            relation_group=data.get("relation_group"),
            hobbies=data.get("hobbies"),
            occupation=data.get("occupation"),
        )
    except Exception as e:
        await state.clear()
        await delete_callback_message(cb)
        await cb.message.answer(  # type: ignore[union-attr]
            f"❌ Не удалось сохранить контакт: {e.__class__.__name__}. Попробуй снова.",
            reply_markup=main_menu(),
        )
        await cb.answer()
        return

    await state.clear()
    await delete_callback_message(cb)
    await cb.message.answer(  # type: ignore[union-attr]
        "✅ Контакт сохранён! Я напомню о дне рождения вовремя.",
        reply_markup=main_menu(),
    )
    await cb.answer()


@router.callback_query(StateFilter(AddContact.confirm), F.data == CB_CANCEL)
async def cancel_confirm_add(cb: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await delete_callback_message(cb)
    await cb.message.answer(  # type: ignore[union-attr]
        "Добавление отменено.", reply_markup=main_menu()
    )
    await cb.answer()


# ============================================================================
# /list
# ============================================================================


@router.message(Command("list"))
async def list_contacts(message: Message) -> None:
    user_id = message.from_user.id  # type: ignore[assignment]
    pool = await get_pool()
    contacts = ContactsRepo(pool)
    items = await contacts.upcoming(user_id, today=date.today(), days_ahead=365)

    await delete_user_message(message)

    if not items:
        await message.answer("📭 Список контактов пуст. Добавь первого через кнопку ➕ Добавить")
        return

    today = date.today()
    lines = ["📋 <b>Твои контакты и ближайшие дни рождения:</b>\n"]
    for c in items:
        lines.append(fmt_contact_line(c, today))

    await message.answer(
        "\n".join(lines),
        reply_markup=edit_select_keyboard(items),
    )


# ============================================================================
# /delete
# ============================================================================


@router.message(Command("delete"))
async def delete_start(message: Message, state: FSMContext) -> None:
    user_id = message.from_user.id  # type: ignore[assignment]
    pool = await get_pool()
    contacts = ContactsRepo(pool)
    items = await contacts.list_by_user(user_id)

    await delete_user_message(message)

    if not items:
        await message.answer("📭 Нет контактов для удаления.")
        return

    await state.set_state(DeleteContact.select)
    await message.answer(
        "Выбери контакт для удаления:",
        reply_markup=contacts_list_keyboard(items),
    )


@router.callback_query(StateFilter(DeleteContact.select), F.data == CB_CANCEL)
async def cancel_delete(cb: CallbackQuery, state: FSMContext) -> None:
    """Отмена удаления: пользователь нажал «❌ Отмена» под списком контактов."""
    await state.clear()
    await delete_callback_message(cb)
    await cb.message.answer(  # type: ignore[union-attr]
        "Удаление отменено.", reply_markup=main_menu()
    )
    await cb.answer()


@router.message(StateFilter(DeleteContact.select))
async def cancel_delete_on_any_text(message: Message, state: FSMContext) -> None:
    """Выход из режима удаления при любой команде/кнопке меню/тексте.

    Без этого хендлера нажатие кнопок главного меню или ввод команд в режиме
    выбора контакта игнорируются — пользователь «застревал» в диалоге удаления.
    Любое сообщение просто отменяет удаление и возвращает в главное меню.
    """
    await state.clear()
    await delete_user_message(message)
    await message.answer(
        "Удаление отменено. Выбери действие в меню ниже 👇",
        reply_markup=main_menu(),
    )


@router.callback_query(StateFilter(DeleteContact.select), F.data.startswith("delete:"))
async def delete_contact(cb: CallbackQuery, state: FSMContext) -> None:
    contact_id = int(cb.data.removeprefix("delete:"))  # type: ignore[union-attr]
    user_id = cb.from_user.id
    pool = await get_pool()
    contacts = ContactsRepo(pool)
    deleted = await contacts.delete(contact_id, user_id)

    await state.clear()
    if deleted:
        await delete_callback_message(cb)
        await cb.message.answer(  # type: ignore[union-attr]
            "🗑 Контакт удалён.", reply_markup=main_menu()
        )
    else:
        await cb.message.answer(  # type: ignore[union-attr]
            "Не удалось удалить (контакт не найден).", reply_markup=main_menu()
        )
    await cb.answer()


# ============================================================================
# Редактирование контакта (меню по полям)
# ============================================================================


# Лейблы для запроса значения поля при редактировании
_FIELD_PROMPTS: dict[str, str] = {
    "name": "Введи новое имя:",
    "birth_md": (
        "Введи новую дату рождения в формате <code>ДД.ММ</code> "
        "или <code>ДД.ММ.ГГГГ</code>.\nПример: <code>15.06</code> или <code>15.06.1990</code>"
    ),
    "relation": "Кем приходится этот человек? (родственник, коллега, друг и т.д.)",
    "hobbies": "Какие у человека увлечения?",
    "occupation": "Род деятельности человека?",
}

# Поля, которые можно очистить (установить в NULL) через ввод «—»
_CLEARABLE_FIELDS = {"relation", "hobbies", "occupation"}


@router.callback_query(F.data.startswith(CB_CONTACT_ACTION))
async def open_edit_menu(cb: CallbackQuery, state: FSMContext) -> None:
    """Открывает меню редактирования контакта прямо в сообщении /list."""
    contact_id = int(cb.data.removeprefix(CB_CONTACT_ACTION))  # type: ignore[union-attr]
    user_id = cb.from_user.id
    pool = await get_pool()
    contacts = ContactsRepo(pool)
    contact = await contacts.get(contact_id, user_id)

    if contact is None:
        await cb.answer("Контакт не найден.", show_alert=True)
        return

    await state.set_state(EditContact.select_field)
    await state.update_data(contact_id=contact_id, editing_field=None)

    await cb.message.edit_text(  # type: ignore[union-attr]
        _edit_menu_text(contact),
        reply_markup=edit_contact_keyboard(contact),
    )
    await cb.answer()


@router.callback_query(
    StateFilter(EditContact.select_field), F.data.startswith(CB_EDIT_FIELD)
)
async def edit_field_start(cb: CallbackQuery, state: FSMContext) -> None:
    """Пользователь нажал на поле — переводим в режим ввода нового значения."""
    field = cb.data.removeprefix(CB_EDIT_FIELD)  # type: ignore[union-attr]

    if field == "relation_group":
        # Для группы сразу показываем inline-выбор (без текстового FSM-ввода).
        await cb.message.edit_reply_markup(  # type: ignore[union-attr]
            reply_markup=relation_group_keyboard()
        )
        await cb.answer()
        return

    await state.set_state(EditContact.input_value)
    await state.update_data(editing_field=field)
    await cb.message.edit_text(  # type: ignore[union-attr]
        _FIELD_PROMPTS.get(field, "Введи новое значение:"),
        reply_markup=None,
    )
    await cb.answer()


@router.callback_query(
    StateFilter(EditContact.select_field), F.data.startswith(CB_RELATION_GROUP)
)
async def edit_relation_group(cb: CallbackQuery, state: FSMContext) -> None:
    """Выбор группы родства в режиме редактирования (inline-кнопка)."""
    group = cb.data.removeprefix(CB_RELATION_GROUP)  # type: ignore[union-attr]
    data = await state.get_data()
    contact_id = data.get("contact_id")
    if contact_id is None:
        await cb.answer()
        return

    pool = await get_pool()
    contacts = ContactsRepo(pool)
    updated = await contacts.update_partial(
        contact_id, cb.from_user.id, relation_group=group
    )
    if updated is None:
        await cb.answer("Контакт не найден.", show_alert=True)
        await state.clear()
        return

    # Возвращаемся в меню — обновляем то же сообщение
    await cb.message.edit_text(  # type: ignore[union-attr]
        _edit_menu_text(updated),
        reply_markup=edit_contact_keyboard(updated),
    )
    await cb.answer()


@router.message(StateFilter(EditContact.input_value))
async def edit_field_input(message: Message, state: FSMContext) -> None:
    """Пользователь ввёл новое значение поля — сохраняем и возвращаем в меню."""
    if is_cancelled(message):
        await _cancel_edit(state, message)
        return

    await delete_user_message(message)
    data = await state.get_data()
    field = data.get("editing_field")
    contact_id = data.get("contact_id")

    if field is None or contact_id is None:
        await state.clear()
        return

    text = (message.text or "").strip()
    user_id = message.from_user.id  # type: ignore[assignment]

    # Обработка «очистить поле»
    if field in _CLEARABLE_FIELDS and text in {"—", "-", "пусто", "нет", "skip", "пропустить"}:
        text_value: str | None = None
    elif field in _CLEARABLE_FIELDS:
        text_value = sanitize_text(text, max_length=200)
    else:
        text_value = sanitize_text(text, max_length=100)

    # Валидация
    field_kwargs: dict[str, str | int | None] = {}
    if field == "name":
        if not text_value or len(text_value) > 100:
            await message.answer(
                "Имя не может быть пустым или длиннее 100 символов. Попробуй ещё раз:"
            )
            return
        field_kwargs["name"] = text_value
    elif field == "birth_md":
        parsed = validate_birth_date(text)
        if parsed is None:
            await message.answer("❌ Не понял дату. Формат: <code>ДД.ММ</code> или <code>ДД.ММ.ГГГГ</code>.")
            return
        field_kwargs["birth_md"] = parsed[0]
        field_kwargs["birth_year"] = parsed[1]
    elif field in {"relation", "hobbies", "occupation"}:
        field_kwargs[field] = text_value
    else:
        await state.clear()
        return

    pool = await get_pool()
    contacts = ContactsRepo(pool)
    updated = await contacts.update_partial(contact_id, user_id, **field_kwargs)
    if updated is None:
        await message.answer("Не удалось сохранить (контакт не найден).", reply_markup=main_menu())
        await state.clear()
        return

    # Возвращаемся в меню — обновляем сообщение с меню.
    # Сообщение с меню было заменено на prompt через edit_text, так что
    # просто шлём новое сообщение с меню (старого prompt-сообщения уже нет в FSM).
    await _return_to_menu(message, state, updated)


@router.callback_query(StateFilter(EditContact.select_field), F.data == CB_SAVE_EDIT)
async def save_edit(cb: CallbackQuery, state: FSMContext) -> None:
    """Завершение редактирования (кнопка «✅ Готово»)."""
    await state.clear()
    await cb.message.edit_text(  # type: ignore[union-attr]
        "✅ Контакт обновлён.",
        reply_markup=None,
    )
    # Возвращаем reply-меню отдельным сообщением
    await cb.message.answer(  # type: ignore[union-attr]
        "Выбери действие в меню ниже 👇",
        reply_markup=main_menu(),
    )
    await cb.answer()


async def _return_to_menu(
    message: Message, state: FSMContext, contact: ContactDTO
) -> None:
    """Возвращает в меню редактирования после ввода значения поля."""
    await state.set_state(EditContact.select_field)
    await state.update_data(editing_field=None)
    await message.answer(
        _edit_menu_text(contact),
        reply_markup=edit_contact_keyboard(contact),
    )


def _edit_menu_text(contact: ContactDTO) -> str:
    return (
        f"✏️ <b>Редактирование:</b> {esc(contact.name)}\n\n"
        "Нажми на поле, чтобы изменить его:"
    )


async def _cancel_edit(state: FSMContext, message: Message) -> None:
    await state.clear()
    await delete_user_message(message)
    await message.answer("Редактирование отменено.", reply_markup=main_menu())


# ============================================================================
# Вспомогательные функции
# ============================================================================


def _is_skip(text: str) -> bool:
    return text.strip() in {"⏭ Пропустить", "Пропустить", "skip", " Skip"}


async def _cancel_add(state: FSMContext, message: Message) -> None:
    await state.clear()
    await delete_user_message(message)
    await message.answer("Добавление отменено.", reply_markup=main_menu())


def _build_summary(data: dict) -> str:
    parts = ["<b>Проверь данные:</b>\n"]
    parts.append(f"👤 Имя: <b>{esc(data.get('name'))}</b>")
    # Дата рождения в формате dd.mm(.yyyy) для сводки перед сохранением
    md = data.get("birth_md", "?")
    year = data.get("birth_year")
    day = md[3:5] if len(md) >= 5 else "??"
    month = md[:2] if len(md) >= 2 else "??"
    bd = f"{day}.{month}.{year}" if year else f"{day}.{month}"
    parts.append(f"🎂 Дата рождения: {bd}")
    if data.get("relation"):
        parts.append(f"🤔 Кем приходится: {esc(data['relation'])}")
    if data.get("relation_group"):
        parts.append(f"🏷 Группа: {esc(data['relation_group'])}")
    if data.get("hobbies"):
        parts.append(f"🎯 Увлечения: {esc(data['hobbies'])}")
    if data.get("occupation"):
        parts.append(f"💼 Деятельность: {esc(data['occupation'])}")
    return "\n".join(parts)
