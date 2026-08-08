"""Хендлер монетизации: /premium, Stars invoice, pre_checkout, successful_payment."""

from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardMarkup,
    Message,
    PreCheckoutQuery,
    ReplyKeyboardMarkup,
)

from bot.config import get_settings
from bot.db.pool import get_pool
from bot.db.repo import SubscriptionsRepo
from bot.keyboards import CB_PREMIUM, CB_PREMIUM_STARS, main_menu, premium_keyboard
from bot.middlewares import delete_user_message
from bot.payments.service import PaymentService
from bot.services.access import AccessService

router = Router(name="premium")


PREMIUM_INFO = (
    "⭐ <b>Premium-подписка</b>\n\n"
    "<b>Что входит:</b>\n"
    "• Безлимитное количество контактов\n"
    "• 🎲 <b>«Ещё вариант»</b> — генерация нового поздравления "
    "с учётом твоих пожеланий (короче, без упоминания работы и т.д.)\n"
    "• Все напоминания без баннеров\n"
    "• Поддержка разработки бота ❤️\n\n"
    f"Стоимость: <b>{get_settings().stars_price_xtr} ⭐</b> "
    f"(≈ 7$, Telegram Stars) на {get_settings().premium_period_days} дней.\n\n"
    "Оплата проходит прямо в Telegram — никаких внешних ссылок и карт."
)


@router.message(Command("premium"))
async def cmd_premium(message: Message) -> None:
    await delete_user_message(message)
    text, keyboard = await _premium_view(message.from_user.id)
    await message.answer(text, reply_markup=keyboard)


@router.callback_query(F.data == CB_PREMIUM)
async def cb_premium(cb: CallbackQuery) -> None:
    text, keyboard = await _premium_view(cb.from_user.id)
    await cb.message.answer(text, reply_markup=keyboard)  # type: ignore[union-attr]
    await cb.answer()


async def _premium_view(user_id: int) -> tuple[str, ReplyKeyboardMarkup | InlineKeyboardMarkup]:
    """Возвращает (текст, клавиатуру) в зависимости от статуса Premium.

    Если Premium активен — показывает статус и дату окончания.
    Если нет — показывает описание и кнопку оплаты.
    """
    pool = await get_pool()
    access = AccessService(pool)
    if await access.is_premium(user_id):
        subs = SubscriptionsRepo(pool)
        sub = await subs.get(user_id)
        until_str = (
            sub.premium_until.strftime("%d.%m.%Y")  # type: ignore[union-attr]
            if sub and sub.premium_until
            else "неизвестно"
        )
        text = (
            "⭐ <b>Premium активен</b>\n\n"
            f"Подписка действует до <b>{until_str}</b>.\n\n"
            "Спасибо за поддержку бота ❤️"
        )
        return text, main_menu()

    return PREMIUM_INFO, premium_keyboard()


@router.callback_query(F.data == CB_PREMIUM_STARS)
async def cb_premium_stars(cb: CallbackQuery) -> None:
    """Инициирует оплату через Telegram Stars."""
    bot = cb.bot
    user_id = cb.from_user.id
    pool = await get_pool()
    service = PaymentService(pool)
    try:
        await service.create_stars_payment(bot, user_id)
    except Exception as e:
        await cb.message.answer(  # type: ignore[union-attr]
            f"❌ Не удалось выставить счёт: {e.__class__.__name__}. Попробуй позже.",
        )
        await cb.answer(show_alert=True)
        return
    await cb.answer("Счёт отправлен ⭐")


@router.pre_checkout_query()
async def pre_checkout(query: PreCheckoutQuery) -> None:
    """Подтверждаем готовность принять платёж (Telegram Stars)."""
    await query.answer(ok=True)


@router.message(F.successful_payment)
async def on_successful_payment(message: Message) -> None:
    """Срабатывает после успешной оплаты Stars."""
    sp = message.successful_payment
    pool = await get_pool()
    service = PaymentService(pool)
    provider_payment_id = sp.invoice_payload  # type: ignore[union-attr]

    ok = await service.confirm_payment(
        provider="stars",
        provider_payment_id=provider_payment_id,
    )
    if ok:
        await message.answer(
            "🎉 <b>Premium активирован!</b>\n\n"
            "Теперь ты можешь добавлять неограниченное количество контактов. "
            "Спасибо за поддержку!",
            reply_markup=main_menu(),
        )
    else:
        await message.answer(
            "✅ Платёж получен. Если Premium ещё не активировался — напиши /premium "
            "или попробуй добавить контакт ещё раз.",
            reply_markup=main_menu(),
        )
