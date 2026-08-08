"""Callback-хендлеры напоминаний: «Поздравить», «Ещё вариант», «Уже поздравил».

Диалог «Ещё вариант» двухфазный:
    1. cb_regenerate — проверяет лимит, переключает в FSM RegenerateFlow.waiting_notes,
       просит пользователя указать пожелания к тексту.
    2. regenerate_notes — принимает текст (или «пропустить»), генерирует
       новый вариант с учётом замечаний, показывает результат.
"""

from __future__ import annotations

from datetime import date

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from bot.config import get_settings
from bot.db.pool import get_pool
from bot.db.repo import ContactDTO, ContactsRepo
from bot.fsm.states import RegenerateFlow
from bot.greetings.factory import create_llm_greeter
from bot.greetings.service import GreetingService
from bot.greetings.templates import TemplateGreeter
from bot.handlers.shared import esc, sanitize_text
from bot.keyboards import CB_DONE_GREET, CB_GREET, CB_REGENERATE
from bot.middlewares import delete_user_message, remove_inline_keyboard
from bot.services.access import AccessService

router = Router(name="callbacks")

# In-memory кэш «уже поздравил» на текущий день.
_greeted_today: set[tuple[int, int]] = set()

# Однократно инициализируем сервис генерации при первом обращении
_greeting_service: GreetingService | None = None


async def _get_greeting_service() -> GreetingService:
    """Лениво инициализирует GreetingService (после старта пула БД)."""
    global _greeting_service
    if _greeting_service is None:
        pool = await get_pool()
        settings = get_settings()
        llm = create_llm_greeter(settings)
        _greeting_service = GreetingService(
            pool=pool,
            llm_greeter=llm,
            template_greeter=TemplateGreeter(),
            regenerations_limit=settings.gigachat_regenerations_limit,
        )
    return _greeting_service


@router.callback_query(F.data.startswith(CB_GREET))
async def cb_greet(cb: CallbackQuery) -> None:
    """Генерирует поздравление и показывает с кнопками действий.

    Callback data: greet:<contact_id> или greet:<contact_id>:<holiday_id>
    """
    # Парсим contact_id и опциональный holiday_id
    payload = cb.data.removeprefix(CB_GREET)  # type: ignore[union-attr]
    parts = payload.split(":")
    contact_id = int(parts[0])
    holiday_id = int(parts[1]) if len(parts) > 1 and parts[1] else None
    user_id = cb.from_user.id

    pool = await get_pool()
    contacts = ContactsRepo(pool)
    contact = await contacts.get(contact_id, user_id)
    if contact is None:
        await cb.answer("Контакт не найден.", show_alert=True)
        return

    # Если есть holiday_id — достаём название праздника
    holiday_name: str | None = None
    if holiday_id is not None:
        from bot.db.repo import HolidaysRepo

        holidays_repo = HolidaysRepo(pool)
        holiday = await holidays_repo.get(holiday_id, user_id)
        if holiday:
            holiday_name = holiday.name

    # Отвечаем на callback немедленно (Telegram требует ответ в течение ~3 сек),
    # а генерация через LLM может занять 2-5 секунд.
    await cb.answer("Генерирую поздравление… ⏳")

    # Убираем inline-кнопки с напоминания (оставляем текст).
    await remove_inline_keyboard(cb)

    service = await _get_greeting_service()
    text = await service.get(contact, date.today(), holiday_name=holiday_name)

    keyboard = await _build_greeting_keyboard(service, contact_id, date.today(), user_id, holiday_id)
    await cb.message.answer(  # type: ignore[union-attr]
        f"🎉 <i>Готовое поздравление (можно скопировать):</i>\n\n{esc(text)}",
        reply_markup=keyboard,
    )
    _greeted_today.add((user_id, contact_id))


@router.callback_query(F.data.startswith(CB_REGENERATE))
async def cb_regenerate(cb: CallbackQuery, state: FSMContext) -> None:
    """Спрашивает пожелания к новому варианту, затем передаёт в генерацию.

    Callback data: regen:<contact_id> или regen:<contact_id>:<holiday_id>
    """
    payload = cb.data.removeprefix(CB_REGENERATE)  # type: ignore[union-attr]
    parts = payload.split(":")
    contact_id = int(parts[0])
    holiday_id = int(parts[1]) if len(parts) > 1 and parts[1] else None
    user_id = cb.from_user.id

    # Premium-гейт: «Ещё вариант» доступен только подписчикам.
    pool = await get_pool()
    access = AccessService(pool)
    if not await access.is_premium(user_id):
        await cb.answer(
            "⭐ «Ещё вариант» — возможность Premium.\n"
            "Оформи подписку: /premium",
            show_alert=True,
        )
        return

    contacts = ContactsRepo(pool)
    contact = await contacts.get(contact_id, user_id)
    if contact is None:
        await cb.answer("Контакт не найден.", show_alert=True)
        return

    service = await _get_greeting_service()
    today = date.today()

    # Проверяем лимит регенераций
    if not await service.can_regenerate(contact_id, today):
        await cb.answer(
            "Достигнут лимит новых вариантов на сегодня (3).\n"
            "Завтра можно сгенерировать заново.",
            show_alert=True,
        )
        return

    # Сохраняем контакт в FSM и переводим в состояние ожидания замечаний
    await state.set_state(RegenerateFlow.waiting_notes)
    await state.update_data(contact_id=contact_id, holiday_id=holiday_id)

    # Убираем inline-кнопки со старого поздравления.
    await remove_inline_keyboard(cb)

    await cb.message.answer(  # type: ignore[union-attr]
        "✏️ Напиши пожелания к новому варианту — я постараюсь учесть.\n\n"
        "Например: «короче», «добавь шутку про футбол», "
        "«без упоминания возраста», «более официально».\n\n"
        "Или пришли «пропустить», если замечаний нет.",
    )
    await cb.answer()


@router.message(RegenerateFlow.waiting_notes, F.text)
async def regenerate_notes(message: Message, state: FSMContext) -> None:
    """Принимает пожелания пользователя и генерирует новый вариант."""
    user_id = message.from_user.id  # type: ignore[assignment]
    raw_text = (message.text or "").strip()

    # Команда отмены
    if raw_text.lower() in {"отмена", "/cancel", "❌ отмена"}:
        await state.clear()
        await delete_user_message(message)
        await message.answer("Генерация нового варианта отменена.")
        return

    # Достаём contact_id и holiday_id из FSM
    data = await state.get_data()
    contact_id = data.get("contact_id")
    holiday_id = data.get("holiday_id")
    if contact_id is None:
        await state.clear()
        await delete_user_message(message)
        await message.answer("⚠️ Сессия устарела. Нажми «Ещё вариант» ещё раз.")
        return

    pool = await get_pool()
    contacts = ContactsRepo(pool)
    contact = await contacts.get(contact_id, user_id)
    if contact is None:
        await state.clear()
        await delete_user_message(message)
        await message.answer("Контакт не найден.")
        return

    await state.clear()
    await delete_user_message(message)

    today = date.today()
    service = await _get_greeting_service()

    # Если есть holiday_id — достаём название праздника
    holiday_name: str | None = None
    if holiday_id is not None:
        from bot.db.repo import HolidaysRepo

        holidays_repo = HolidaysRepo(pool)
        holiday = await holidays_repo.get(holiday_id, user_id)
        if holiday:
            holiday_name = holiday.name

    # «пропустить» / «нет» / пустой ввод → генерация без замечаний
    skip_markers = {"пропустить", "пропуск", "нет", "-", "—"}
    user_notes: str | None = (
        None
        if raw_text.lower() in skip_markers
        else sanitize_text(raw_text, max_length=500)
    )

    # Предупреждаем, что генерация может занять время
    notice = await message.answer("Генерирую новый вариант… ⏳")

    text = await service.regenerate(contact, today, user_notes, holiday_name=holiday_name)
    if text is None:
        await notice.delete()
        await message.answer(
            "❌ Не удалось сгенерировать новый вариант. "
            "Возможно, достигнут лимит на сегодня.",
        )
        return

    keyboard = await _build_greeting_keyboard(service, contact_id, today, user_id, holiday_id)
    await notice.delete()
    await message.answer(
        f"🎲 <i>Новый вариант:</i>\n\n{esc(text)}",
        reply_markup=keyboard,
    )


@router.callback_query(F.data.startswith(CB_DONE_GREET))
async def cb_done(cb: CallbackQuery) -> None:
    """Отмечает контакт как «уже поздравил» на сегодня."""
    contact_id = int(cb.data.removeprefix(CB_DONE_GREET))  # type: ignore[union-attr]
    user_id = cb.from_user.id
    _greeted_today.add((user_id, contact_id))
    # Убираем inline-кнопки (оставляем текст поздравления).
    await remove_inline_keyboard(cb)
    await cb.answer("Отметил ✓")


async def _build_greeting_keyboard(
    service: GreetingService,
    contact_id: int,
    today: date,
    user_id: int | None = None,
    holiday_id: int | None = None,
) -> InlineKeyboardMarkup:
    """Строит клавиатуру под поздравлением: «Ещё вариант» (если доступен) + «Уже поздравил».

    Кнопку «Ещё вариант» показываем только если:
        1) LLM включён (для шаблонов бессмысленна — фикс. набор);
        2) ещё не достигнут лимит регенераций;
        3) у пользователя активна Premium-подписка.
    """
    # callback_data: done:<contact_id> или done:<contact_id>:<holiday_id>
    done_cb = f"{CB_DONE_GREET}{contact_id}"
    regen_cb = f"{CB_REGENERATE}{contact_id}"
    if holiday_id is not None:
        done_cb += f":{holiday_id}"
        regen_cb += f":{holiday_id}"

    buttons: list[list[InlineKeyboardButton]] = [
        [
            InlineKeyboardButton(text="✓ Уже поздравил", callback_data=done_cb)
        ],
    ]

    show_regenerate = service.is_llm_available and await service.can_regenerate(
        contact_id, today
    )
    if show_regenerate and user_id is not None:
        pool = await get_pool()
        access = AccessService(pool)
        show_regenerate = await access.is_premium(user_id)

    if show_regenerate:
        buttons.insert(
            0,
            [
                InlineKeyboardButton(
                    text="🎲 Ещё вариант", callback_data=regen_cb
                )
            ],
        )

    return InlineKeyboardMarkup(inline_keyboard=buttons)


def is_already_greeted(user_id: int, contact: ContactDTO) -> bool:
    """Используется scheduler'ом, чтобы не дублировать напоминание в тот же день."""
    return (user_id, contact.id) in _greeted_today
