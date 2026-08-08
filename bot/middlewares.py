"""Утилиты для удаления старых сообщений бота в FSM-диалогах.

Подход: в FSM-данных храним ключ LAST_BOT_MSG_KEY с id последнего сообщения бота
в текущем диалоге. При следующем шаге — удаляем его, чтобы чат не засорялся
промежуточными сообщениями (валидации, подсказки).

Пользовательские команды/сообщения удаляются явно в хендлерах через
delete_user_message() — это позволяет сохранять текст до его обработки.

Дополнительно: delete_inline_keyboard удаляет inline-кнопки из сообщения,
оставляя текст (для напоминаний после клика «Поздравить»).
"""

from __future__ import annotations

from typing import Any

from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

LAST_BOT_MSG_KEY = "last_bot_message_id"


async def replace_bot_message(message: Message, state: FSMContext, **send_kwargs: Any) -> None:
    """Отправляет новое сообщение бота и удаляет предыдущее.

    Используется в FSM-хендлерах вместо message.answer(): сначала удаляет
    прошлое сообщение бота (если было), потом шлёт новое и запоминает его id.

    Args:
        message: Точка отправки (обычно message или cb.message).
        state: FSM-контекст пользователя.
        **send_kwargs: Аргументы для message.answer (text, reply_markup, ...).
    """
    data = await state.get_data()
    prev_id = data.get(LAST_BOT_MSG_KEY)
    if prev_id is not None:
        try:
            await message.bot.delete_message(chat_id=message.chat.id, message_id=prev_id)
        except Exception:
            pass

    new_msg = await message.answer(**send_kwargs)
    await state.update_data(**{LAST_BOT_MSG_KEY: new_msg.message_id})


async def cleanup_dialog(state: FSMContext, chat_id: int, bot: Any) -> None:
    """Удаляет последнее сообщение бота при выходе из диалога."""
    data = await state.get_data()
    prev_id = data.get(LAST_BOT_MSG_KEY)
    if prev_id is not None:
        try:
            await bot.delete_message(chat_id=chat_id, message_id=prev_id)
        except Exception:
            pass
    await state.update_data(**{LAST_BOT_MSG_KEY: None})


async def delete_user_message(message: Message) -> None:
    """Удаляет сообщение пользователя (если есть права). Безопасная обёртка."""
    try:
        await message.delete()
    except Exception:
        pass


async def delete_callback_message(cb: CallbackQuery) -> None:
    """Удаляет сообщение, к которому привязан callback (inline-кнопка)."""
    if cb.message is not None and isinstance(cb.message, Message):
        try:
            await cb.message.delete()
        except Exception:
            pass


async def remove_inline_keyboard(cb: CallbackQuery) -> None:
    """Убирает inline-клавиатуру из сообщения callback'а, оставляя текст.

    Полезно для напоминаний: после клика «Поздравить» убираем кнопки,
    но оставляем текст напоминания в чате.
    """
    if cb.message is not None and isinstance(cb.message, Message):
        try:
            await cb.message.edit_reply_markup(reply_markup=None)
        except Exception:
            pass


async def delete_message_safe(bot: Any, chat_id: int, message_id: int | None) -> None:
    """Безопасно удаляет сообщение по id (если задано и существует)."""
    if message_id is None:
        return
    try:
        await bot.delete_message(chat_id=chat_id, message_id=message_id)
    except Exception:
        pass
