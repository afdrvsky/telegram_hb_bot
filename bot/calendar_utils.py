"""Вычисление дат праздников: фиксированных и плавающих (N-й будний/выходной).

Поддерживается три rule_type:
  - 'fixed'       — ежегодно в один и тот же день (28 мая).
  - 'nth_weekday' — N-й день недели месяца («второе воскресенье ноября»).
  - 'last_weekday' — последний день недели месяца («последнее воскресенье марта»).

Дни недели: 0=понедельник ... 6=воскресенье (Python/ISO convention).
Месяцы: 1=январь ... 12=декабрь.
"""

from __future__ import annotations

import calendar as _cal
from dataclasses import dataclass
from datetime import date

# ============================================================================
# Константы дней недели
# ============================================================================

MON = 0
TUE = 1
WED = 2
THU = 3
FRI = 4
SAT = 5
SUN = 6

WEEKDAY_LABELS_RU = {
    MON: "понедельник",
    TUE: "вторник",
    WED: "среда",
    THU: "четверг",
    FRI: "пятница",
    SAT: "суббота",
    SUN: "воскресенье",
}

MONTH_LABELS_RU = {
    1: "января",
    2: "февраля",
    3: "марта",
    4: "апреля",
    5: "мая",
    6: "июня",
    7: "июля",
    8: "августа",
    9: "сентября",
    10: "октября",
    11: "ноября",
    12: "декабря",
}


# ============================================================================
# Результат расчёта
# ============================================================================


@dataclass(frozen=True, slots=True)
class HolidayOccurrence:
    """Дата наступления праздника в конкретном году + человекочитаемое описание."""

    date: date
    human_date: str  # «8 ноября 2026»


# ============================================================================
# Расчёт дат
# ============================================================================


def fixed_date(year: int, month: int, day: int) -> date:
    """Дата для фиксированного праздника (например, 28 мая).

    Raises:
        ValueError: если день не существует в этом месяце/году (29 февраля в невисокосный год).
    """
    # Используем datetime.date — он сам проверит валидность
    return date(year, month, day)


def nth_weekday_date(year: int, month: int, nth: int, weekday: int) -> date:
    """Дата N-го дня недели в месяце («второе воскресенье ноября»).

    Args:
        year: Год.
        month: Месяц (1-12).
        nth: Номер вхождения: 1=первый, 2=второй, 3=третий, 4=четвёртый, 5=пятый.
             Если N-го нет в этом месяце (например, 5-й вторник) — берётся последний.
        weekday: День недели (0=Пн ... 6=Вс).

    Returns:
        Дата N-го буднего/выходного дня месяца.

    Raises:
        ValueError: некорректные month/weekday/nth.
    """
    if not 1 <= month <= 12:
        raise ValueError(f"Месяц должен быть 1-12, получено {month}")
    if not 0 <= weekday <= 6:
        raise ValueError(f"День недели должен быть 0-6, получено {weekday}")
    if not 1 <= nth <= 5:
        raise ValueError(f"nth должен быть 1-5, получено {nth}")

    # Calendar.monthcalendar возвращает матрицу недель:
    # [[0, 0, 0, 1, 2, 3, 4], [5, 6, 7, 8, 9, 10, 11], ...]
    # 0 = дни предыдущего/следующего месяца, выровненные по неделям (Пн-Вс).
    weeks = _cal.monthcalendar(year, month)
    matching: list[int] = []
    for week in weeks:
        day = week[weekday]
        if day != 0:
            matching.append(day)
    if not matching:
        raise ValueError(f"Не нашли день недели {weekday} в месяце {month}/{year}")
    # Если N-го нет — берём последнее вхождение
    idx = min(nth - 1, len(matching) - 1)
    return date(year, month, matching[idx])


def last_weekday_date(year: int, month: int, weekday: int) -> date:
    """Дата последнего дня недели в месяце («последнее воскресенье марта»).

    Args:
        year: Год.
        month: Месяц (1-12).
        weekday: День недели (0=Пн ... 6=Вс).

    Returns:
        Дата последнего буднего/выходного дня месяца.
    """
    if not 1 <= month <= 12:
        raise ValueError(f"Месяц должен быть 1-12, получено {month}")
    if not 0 <= weekday <= 6:
        raise ValueError(f"День недели должен быть 0-6, получено {weekday}")

    weeks = _cal.monthcalendar(year, month)
    matching: list[int] = []
    for week in weeks:
        day = week[weekday]
        if day != 0:
            matching.append(day)
    if not matching:
        raise ValueError(f"Не нашли день недели {weekday} в месяце {month}/{year}")
    return date(year, month, matching[-1])


# ============================================================================
# Главная функция: вычисление даты праздника в году
# ============================================================================


def holiday_occurrence(
    rule_type: str,
    year: int,
    month: int | None = None,
    day: int | None = None,
    nth: int | None = None,
    weekday: int | None = None,
) -> HolidayOccurrence:
    """Вычисляет дату праздника в указанном году по правилу.

    Args:
        rule_type: 'fixed' | 'nth_weekday' | 'last_weekday'.
        year: Год расчёта.
        month: Месяц (для всех типов).
        day: День месяца (для 'fixed').
        nth: Номер вхождения (для 'nth_weekday').
        weekday: День недели (для 'nth_weekday' и 'last_weekday').

    Returns:
        HolidayOccurrence с датой и человекочитаемой строкой.

    Raises:
        ValueError: некорректные параметры.
    """
    if rule_type == "fixed":
        if month is None or day is None:
            raise ValueError("Для 'fixed' нужны month и day")
        d = fixed_date(year, month, day)
    elif rule_type == "nth_weekday":
        if month is None or nth is None or weekday is None:
            raise ValueError("Для 'nth_weekday' нужны month, nth, weekday")
        d = nth_weekday_date(year, month, nth, weekday)
    elif rule_type == "last_weekday":
        if month is None or weekday is None:
            raise ValueError("Для 'last_weekday' нужны month, weekday")
        d = last_weekday_date(year, month, weekday)
    else:
        raise ValueError(f"Неизвестный rule_type: {rule_type}")

    human = _format_human(d)
    return HolidayOccurrence(date=d, human_date=human)


def _format_human(d: date) -> str:
    """Форматирует дату как «8 ноября 2026»."""
    return f"{d.day} {MONTH_LABELS_RU.get(d.month, d.month)} {d.year}"


# ============================================================================
# Поиск ближайших наступлений праздника от today
# ============================================================================


def next_occurrence(
    rule_type: str,
    today: date,
    month: int | None = None,
    day: int | None = None,
    nth: int | None = None,
    weekday: int | None = None,
) -> HolidayOccurrence:
    """Возвращает следующее наступление праздника от today (включая сегодня).

    Сначала пробует текущий год; если дата уже прошла — переходит на следующий год.
    """
    occ = holiday_occurrence(rule_type, today.year, month, day, nth, weekday)
    if occ.date >= today:
        return occ
    return holiday_occurrence(rule_type, today.year + 1, month, day, nth, weekday)


def is_today(
    rule_type: str,
    today: date,
    month: int | None = None,
    day: int | None = None,
    nth: int | None = None,
    weekday: int | None = None,
) -> bool:
    """Проверяет, наступает ли праздник сегодня."""
    occ = holiday_occurrence(rule_type, today.year, month, day, nth, weekday)
    return occ.date == today


def days_until(
    rule_type: str,
    today: date,
    month: int | None = None,
    day: int | None = None,
    nth: int | None = None,
    weekday: int | None = None,
) -> int:
    """Сколько дней до ближайшего наступления праздника (от today).

    0 = сегодня. Может возвращать отрицательное, если сегодня уже прошло,
    но это маловероятно т.к. ищется next_occurrence.
    """
    occ = next_occurrence(rule_type, today, month, day, nth, weekday)
    return (occ.date - today).days
