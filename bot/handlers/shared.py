"""Общие утилиты хендлеров: форматирование, валидация дат, проверка отмены."""

from __future__ import annotations

import html as _html
from datetime import UTC, date

from aiogram.types import Message

from bot.db.repo import ContactDTO


def esc(value: str | None) -> str:
    """Экранирует строку для безопасной вставки в HTML-сообщение Telegram.

    Бот использует ParseMode.HTML глобально (main.py). Любой пользовательский
    текст (имя контакта, увлечения, текст LLM и т.д.) ДОЛЖЕН проходить через
    эту функцию перед подстановкой в сообщение — иначе пользователь сможет
    внедрить HTML-теги (ссылки-обманки, поломку разметки).

    Принимает None и возвращает пустую строку — удобно для опциональных полей.
    """
    if not value:
        return ""
    return _html.escape(value)


def sanitize_text(value: str | None, max_length: int = 200) -> str | None:
    """Очищает и ограничивает длину свободного пользовательского текста.

    Применяется к полям вроде relation/hobbies/occupation/user_notes:
    защита от хранилищного DoS и усиления HTML/Prompt-инъекций.

    Args:
        value: Сырой текст от пользователя.
        max_length: Максимум символов после trim. Лишнее отбрасывается.

    Returns:
        Очищенная строка или None, если ввод пустой.
    """
    if not value:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    return cleaned[:max_length]


def is_cancelled(message: Message) -> bool:
    """Проверяет, не нажал ли пользователь «Отмена»."""
    text = (message.text or "").strip()
    return text in {"❌ Отмена", "Отмена", "/cancel", "/cancel@hb_reminder_bot"}


def validate_birth_date(text: str) -> tuple[str, int | None] | None:
    """Парсит дату рождения.

    Принимает форматы:
        - ДД.ММ          → ('MM-DD', None)
        - ДД.ММ.ГГГГ     → ('MM-DD', YYYY)

    Returns:
        Кортеж (birth_md, birth_year) или None при ошибке.
    """
    text = text.strip().replace("-", ".")
    parts = text.split(".")
    if len(parts) < 2 or len(parts) > 3:
        return None
    try:
        day = int(parts[0])
        month = int(parts[1])
        if not (1 <= month <= 12 and 1 <= day <= 31):
            return None
        # Проверка валидности дня/месяца
        _check_day_month(day, month)
        birth_md = f"{month:02d}-{day:02d}"
    except (ValueError, IndexError):
        return None

    birth_year: int | None = None
    if len(parts) == 3:
        try:
            birth_year = int(parts[2])
            if not (1900 <= birth_year <= date.today().year):
                return None
        except ValueError:
            return None

    return birth_md, birth_year


def _check_day_month(day: int, month: int) -> None:
    """Дополнительная проверка дней в месяце (без високосных нюансов)."""
    days_in_month = {
        1: 31,
        2: 29,
        3: 31,
        4: 30,
        5: 31,
        6: 30,
        7: 31,
        8: 31,
        9: 30,
        10: 31,
        11: 30,
        12: 31,
    }
    if day > days_in_month[month]:
        raise ValueError(f"В месяце {month} нет {day} дней")


def fmt_birth_date(c: ContactDTO) -> str:
    """Форматирует дату рождения контакта для отображения.

    Возвращает строку в формате dd.mm.yyyy (если известен год) или dd.mm.
    """
    day = c.birth_md[3:5]
    month = c.birth_md[:2]
    if c.birth_year:
        return f"{day}.{month}.{c.birth_year}"
    return f"{day}.{month}"


def fmt_contact_line(c: ContactDTO, today: date) -> str:
    """Форматирует строку контакта для списка."""
    month = int(c.birth_md[:2])
    day = int(c.birth_md[3:])
    try:
        this_year = date(today.year, month, day)
    except ValueError:
        return f"• {esc(c.name)} — {fmt_birth_date(c)}"
    if this_year < today:
        next_celebration = date(today.year + 1, month, day)
    else:
        next_celebration = this_year
    days_left = (next_celebration - today).days

    age_note = ""
    if c.birth_year:
        turning = next_celebration.year - c.birth_year
        age_note = f" (исполнится {turning})"

    if days_left == 0:
        when = "🎉 <b>сегодня!</b>"
    elif days_left == 1:
        when = "завтра"
    elif days_left <= 7:
        when = f"через {days_left} дн."
    else:
        when = f"{next_celebration.strftime('%d.%m')} (через {days_left} дн.)"

    return f"• <b>{esc(c.name)}</b> — {fmt_birth_date(c)}{age_note} — {when}"


def plural_days(n: int) -> str:
    """Возвращает правильную форму слова 'день' для числа n."""
    if n % 10 == 1 and n % 100 != 11:
        return "день"
    if 2 <= n % 10 <= 4 and not (12 <= n % 100 <= 14):
        return "дня"
    return "дней"


def format_reminder_days(days: list[int]) -> str:
    """Форматирует список дней напоминаний для отображения."""
    sorted_days = sorted(days, reverse=True)
    parts: list[str] = []
    for d in sorted_days:
        if d == 0:
            parts.append("в день рождения")
        elif d == 1:
            parts.append("за 1 день")
        else:
            parts.append(f"за {d} {plural_days(d)}")
    return ", ".join(parts)


def age_on(contact: ContactDTO, on_date: date) -> int | None:
    """Возраст контакта на указанную дату (если известен год)."""
    if not contact.birth_year:
        return None
    month = int(contact.birth_md[:2])
    day = int(contact.birth_md[3:])
    try:
        birthday_this_year = date(on_date.year, month, day)
    except ValueError:
        return None
    age = on_date.year - contact.birth_year
    if birthday_this_year > on_date:
        age -= 1
    return age


def now_local_iso() -> str:
    """Текущая метка времени в ISO (для логов)."""
    from datetime import datetime

    return datetime.now(UTC).isoformat()
