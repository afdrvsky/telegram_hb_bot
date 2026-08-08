"""Планировщик напоминаний (APScheduler).

Содержит две периодические задачи:
    - daily_dispatch: каждый час проверяет, кому пора слать напоминания.
    - subscription_check: ежедневно проверяет истечение Premium-подписок.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import structlog
from aiogram import Bot
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from bot.calendar_utils import holiday_occurrence
from bot.db.pool import get_pool
from bot.db.repo import (
    ContactDTO,
    ContactHolidayDTO,
    ContactHolidaysRepo,
    ContactsRepo,
    SubscriptionsRepo,
    UsersRepo,
)
from bot.handlers.callbacks import is_already_greeted
from bot.keyboards import greeting_keyboard
from bot.services.access import AccessService

_log = structlog.get_logger(__name__)


def create_scheduler(bot: Bot) -> AsyncIOScheduler:
    """Создаёт и настраивает AsyncIOScheduler с задачами бота."""
    scheduler = AsyncIOScheduler(timezone="UTC")

    scheduler.add_job(
        daily_dispatch,
        trigger=CronTrigger(minute="0"),
        args=[bot],
        id="daily_dispatch",
        max_instances=1,
        coalesce=True,
        replace_existing=True,
    )

    scheduler.add_job(
        subscription_check,
        trigger=CronTrigger(hour="6", minute="0", timezone="UTC"),
        args=[bot],
        id="subscription_check",
        max_instances=1,
        coalesce=True,
        replace_existing=True,
    )

    _log.info("scheduler_configured")
    return scheduler


# ============================================================================
# daily_dispatch
# ============================================================================


async def daily_dispatch(bot: Bot) -> None:
    """Перебирает всех пользователей и шлёт напоминания тем, у кого наступило время."""
    pool = await get_pool()
    users_repo = UsersRepo(pool)
    contacts_repo = ContactsRepo(pool)
    contact_holidays_repo = ContactHolidaysRepo(pool)
    access = AccessService(pool)

    users = await users_repo.get_all_for_dispatch()
    sent = 0

    for user in users:
        try:
            tz = ZoneInfo(user.timezone)
        except Exception:
            _log.warning("bad_timezone", user_id=user.telegram_id, tz=user.timezone)
            continue

        local_now = datetime.now(tz)
        local_today = local_now.date()
        # Проверяем, попало ли локальное время в окно [reminder_time; reminder_time + 60мин)
        if not _in_dispatch_window(local_now, user.reminder_time):
            continue

        # Целевые 'MM-DD' для каждого N из reminder_days (для дней рождения)
        target_mds = [
            (local_today + timedelta(days=n)).strftime("%m-%d") for n in user.reminder_days
        ]
        due = await contacts_repo.find_due(user.telegram_id, target_mds)

        is_premium = await access.is_premium(user.telegram_id)
        contacts_over_limit = (
            not is_premium
            and await contacts_repo.count_by_user(user.telegram_id) > access.free_limit
        )

        for contact in due:
            if is_already_greeted(user.telegram_id, contact):
                continue
            await _send_reminder(
                bot=bot,
                chat_id=user.telegram_id,
                contact=contact,
                today=local_today,
                add_premium_banner=contacts_over_limit,
            )
            sent += 1

        # ====================================================================
        # Праздники: проверяем привязанные к контактам праздники (Premium-фича).
        # Вычисляем целевые даты (сегодня + reminder_days вперёд) и ищем совпадения.
        # Проверка независима от дней рождения выше.
        # ====================================================================
        target_dates = [local_today + timedelta(days=n) for n in user.reminder_days]
        due_holidays = await contact_holidays_repo.find_due_holidays(
            user.telegram_id, target_dates
        )
        _log.info(
            "holidays_check",
            user_id=user.telegram_id,
            reminder_days=user.reminder_days,
            target_dates=[d.isoformat() for d in target_dates],
            due_holidays_count=len(due_holidays),
        )
        sent += await _dispatch_holidays(
            bot=bot,
            chat_id=user.telegram_id,
            today=local_today,
            target_dates=target_dates,
            due_holidays=due_holidays,
        )

    _log.info("daily_dispatch_done", users=len(users), messages_sent=sent)


async def _dispatch_holidays(
    bot: Bot,
    chat_id: int,
    today: date,
    target_dates: list[date],
    due_holidays: list[ContactHolidayDTO],
) -> int:
    """Рассылает напоминания о праздниках контактов.

    Для каждой пары (контакт, праздник) вычисляем дату в текущем году и проверяем,
    попадает ли она в target_dates. Если да — отправляем напоминание.

    Returns:
        Количество отправленных сообщений.
    """
    from bot.handlers.shared import esc

    target_set = set(target_dates)
    sent = 0

    for item in due_holidays:
        contact = item.contact
        holiday = item.holiday
        try:
            occ = holiday_occurrence(
                rule_type=holiday.rule_type,
                year=today.year,
                month=holiday.month,
                day=holiday.day,
                nth=holiday.nth,
                weekday=holiday.weekday,
            )
        except ValueError as e:
            _log.warning(
                "holiday_calc_failed",
                holiday_id=holiday.id,
                holiday_name=holiday.name,
                rule_type=holiday.rule_type,
                month=holiday.month,
                day=holiday.day,
                nth=holiday.nth,
                weekday=holiday.weekday,
                error=str(e)[:200],
            )
            continue

        _log.info(
            "holiday_check_detail",
            holiday_id=holiday.id,
            holiday_name=holiday.name,
            contact_id=contact.id,
            contact_name=contact.name,
            occ_date=occ.date.isoformat(),
            in_target=occ.date in target_set,
        )

        if occ.date not in target_set:
            continue

        days_left = (occ.date - today).days
        safe_name = esc(contact.name)
        safe_holiday = esc(holiday.name)

        if days_left == 0:
            header = f"🎉 <b>Сегодня {safe_holiday} у {safe_name}!</b>"
        elif days_left == 1:
            header = f"🔔 <b>Завтра {safe_holiday} у {safe_name}.</b>"
        else:
            header = f"🔔 <b>Через {days_left} дн. {safe_holiday} у {safe_name}.</b>"

        details_parts: list[str] = []
        if contact.relation:
            details_parts.append(f"Кем приходится: {esc(contact.relation)}")
        details_parts.append(f"Дата: {esc(occ.human_date)}")

        text = header + "\n" + "\n".join(details_parts)

        # Кнопка «Поздравить» с holiday_id, чтобы LLM знал название праздника
        from bot.keyboards import InlineKeyboardButton, InlineKeyboardMarkup
        greet_button = InlineKeyboardMarkup(
            inline_keyboard=[[
                InlineKeyboardButton(
                    text="🎉 Поздравить",
                    callback_data=f"greet:{contact.id}:{holiday.id}",
                ),
                InlineKeyboardButton(
                    text="✓ Уже поздравил",
                    callback_data=f"done:{contact.id}:{holiday.id}",
                ),
            ]]
        )

        try:
            await bot.send_message(
                chat_id=chat_id,
                text=text,
                reply_markup=greet_button,
            )
            sent += 1
        except Exception as e:
            _log.warning("send_holiday_reminder_failed", chat_id=chat_id, error=str(e))

    return sent


async def _send_reminder(
    bot: Bot,
    chat_id: int,
    contact: ContactDTO,
    today: date,
    add_premium_banner: bool,
) -> None:
    """Формирует и отправляет одно напоминание."""
    # Вычисляем «через сколько»
    month = int(contact.birth_md[:2])
    day = int(contact.birth_md[3:])
    try:
        next_celebration = date(today.year, month, day)
        if next_celebration < today:
            next_celebration = date(today.year + 1, month, day)
        days_left = (next_celebration - today).days
    except ValueError:
        days_left = 0

    # Заголовок напоминания (без возраста — это приватно!)
    from bot.handlers.shared import esc

    safe_name = esc(contact.name)
    if days_left == 0:
        header = f"🎉 <b>Сегодня день рождения у {safe_name}!</b>"
    elif days_left == 1:
        header = f"🔔 <b>Завтра день рождения у {safe_name}.</b>"
    else:
        header = f"🔔 <b>Через {days_left} дн. день рождения у {safe_name}.</b>"

    # Детали
    details_parts: list[str] = []
    if contact.relation:
        details_parts.append(f"Кем приходится: {esc(contact.relation)}")
    if contact.hobbies:
        details_parts.append(f"Увлечения: {esc(contact.hobbies)}")
    if contact.occupation:
        details_parts.append(f"Деятельность: {esc(contact.occupation)}")
    details = "\n".join(details_parts)

    text = header
    if details:
        text += "\n" + details

    if add_premium_banner:
        text += (
            "\n\n<i>🔒 Лимит бесплатного тарифа превышен. "
            "Оформи Premium, чтобы убрать это сообщение: /premium</i>"
        )

    try:
        await bot.send_message(
            chat_id=chat_id,
            text=text,
            reply_markup=greeting_keyboard(contact.id),
        )
    except Exception as e:
        _log.warning("send_reminder_failed", chat_id=chat_id, error=str(e))


def _in_dispatch_window(local_now: datetime, reminder_time: time) -> bool:
    """Проверяет, находится ли локальное время в часовом окне начиная с reminder_time.

    Рассылка запускается раз в час (в минуту XX:00 по UTC). Окно 60 минут
    гарантирует, что каждый пользователь получит напоминание ровно один раз
    в свой локальный час, независимо от часового пояса.
    """
    rt = local_now.replace(
        hour=reminder_time.hour,
        minute=reminder_time.minute,
        second=0,
        microsecond=0,
    )
    delta = (local_now - rt).total_seconds()
    return 0 <= delta < 60 * 60


def _utcnow() -> datetime:
    return datetime.now(UTC)


# ============================================================================
# subscription_check
# ============================================================================


async def subscription_check(bot: Bot) -> None:
    """Ежедневная задача: уведомляет об истечении Premium и деактивирует просроченные."""
    pool = await get_pool()
    subs_repo = SubscriptionsRepo(pool)

    # 1. Уведомляем тех, у кого подписка истекает в течение 3 дней
    expiring = await subs_repo.find_expiring(within_days=3)
    for sub in expiring:
        try:
            await bot.send_message(
                chat_id=sub.user_id,
                text=(
                    "⏰ <b>Подписка скоро истекает</b>\n\n"
                    "Через пару дней Premium перестанет действовать. "
                    "Продли, чтобы не потерять безлимит контактов: /premium"
                ),
            )
            await subs_repo.mark_notified_expiring(sub.user_id)
        except Exception as e:
            _log.warning("expiring_notify_failed", user_id=sub.user_id, error=str(e))

    # 2. Деактивируем истёкшие
    expired = await subs_repo.deactivate_expired()
    for sub in expired:
        try:
            await bot.send_message(
                chat_id=sub.user_id,
                text=(
                    "ℹ️ <b>Подписка истекла</b>\n\n"
                    "Ты вернулся на бесплатный тариф (до 2 контактов). "
                    "Оформи Premium снова в любой момент: /premium"
                ),
            )
        except Exception as e:
            _log.warning("expired_notify_failed", user_id=sub.user_id, error=str(e))

    _log.info(
        "subscription_check_done",
        expiring_notified=len(expiring),
        expired_deactivated=len(expired),
    )
