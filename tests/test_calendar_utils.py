"""Тесты расчёта дат праздников в calendar_utils.

Все тесты самодостаточные — не требуют БД или Telegram.
Проверяем краевые случаи: високосные годы, N-е будни в коротких месяцах,
последний будний, переходы через год.
"""

from __future__ import annotations

from datetime import date

import pytest

from bot.calendar_utils import (
    MON,
    SAT,
    SUN,
    THU,
    days_until,
    fixed_date,
    holiday_occurrence,
    is_today,
    last_weekday_date,
    next_occurrence,
    nth_weekday_date,
)

# ============================================================================
# fixed_date
# ============================================================================


class TestFixedDate:
    def test_simple(self) -> None:
        assert fixed_date(2026, 5, 28) == date(2026, 5, 28)

    def test_leap_year(self) -> None:
        # 29 февраля существует в високосный год
        assert fixed_date(2024, 2, 29) == date(2024, 2, 29)

    def test_non_leap_year_raises(self) -> None:
        with pytest.raises(ValueError):
            fixed_date(2025, 2, 29)

    def test_invalid_month(self) -> None:
        with pytest.raises(ValueError):
            fixed_date(2026, 13, 1)


# ============================================================================
# nth_weekday_date
# ============================================================================


class TestNthWeekdayDate:
    def test_first_sunday_of_november_2026(self) -> None:
        # 1 ноября 2026 — воскресенье
        assert nth_weekday_date(2026, 11, 1, SUN) == date(2026, 11, 1)

    def test_second_sunday_of_november_2026(self) -> None:
        # Второе воскресенье ноября 2026 = 8 ноября
        assert nth_weekday_date(2026, 11, 2, SUN) == date(2026, 11, 8)

    def test_second_sunday_of_november_2024(self) -> None:
        # В 2024: 1 пт, 2 са, 3 вс — первое вс, 10 вс — второе вс
        assert nth_weekday_date(2024, 11, 2, SUN) == date(2024, 11, 10)

    def test_first_monday_of_september_2026(self) -> None:
        # 1 сентября 2026 — вторник. Пн в сентябре 2026: 7, 14, 21, 28
        assert nth_weekday_date(2026, 9, 1, MON) == date(2026, 9, 7)

    def test_third_thursday_of_march_2026(self) -> None:
        # Март 2026: 5, 12, 19, 26 — четверги
        assert nth_weekday_date(2026, 3, 3, THU) == date(2026, 3, 19)

    def test_fifth_falls_back_to_last(self) -> None:
        # В феврале 2026 субботы: 7, 14, 21, 28. Нет 5-й — берём последнюю.
        assert nth_weekday_date(2026, 2, 5, SAT) == date(2026, 2, 28)

    def test_invalid_month(self) -> None:
        with pytest.raises(ValueError):
            nth_weekday_date(2026, 0, 1, MON)

    def test_invalid_weekday(self) -> None:
        with pytest.raises(ValueError):
            nth_weekday_date(2026, 1, 1, 7)


# ============================================================================
# last_weekday_date
# ============================================================================


class TestLastWeekdayDate:
    def test_last_sunday_of_march_2026(self) -> None:
        # Март 2026: вс — 1, 8, 15, 22, 29. Последнее — 29
        assert last_weekday_date(2026, 3, SUN) == date(2026, 3, 29)

    def test_last_monday_of_february_2026(self) -> None:
        # Февраль 2026: пн — 2, 9, 16, 23. Последний — 23
        assert last_weekday_date(2026, 2, MON) == date(2026, 2, 23)

    def test_last_friday_of_december_2026(self) -> None:
        # Декабрь 2026: пт (weekday=4) — 4, 11, 18, 25. Последний — 25.
        assert last_weekday_date(2026, 12, THU + 1) == date(2026, 12, 25)


# ============================================================================
# holiday_occurrence (интерфейс rule_type)
# ============================================================================


class TestHolidayOccurrence:
    def test_fixed(self) -> None:
        occ = holiday_occurrence("fixed", 2026, month=5, day=28)
        assert occ.date == date(2026, 5, 28)
        assert "28 мая 2026" in occ.human_date

    def test_nth_weekday(self) -> None:
        occ = holiday_occurrence("nth_weekday", 2026, month=11, nth=2, weekday=SUN)
        assert occ.date == date(2026, 11, 8)

    def test_last_weekday(self) -> None:
        occ = holiday_occurrence("last_weekday", 2026, month=3, weekday=SUN)
        assert occ.date == date(2026, 3, 29)

    def test_invalid_rule_type(self) -> None:
        with pytest.raises(ValueError):
            holiday_occurrence("weird", 2026, month=1, day=1)

    def test_missing_params_for_fixed(self) -> None:
        with pytest.raises(ValueError):
            holiday_occurrence("fixed", 2026, month=5)


# ============================================================================
# next_occurrence (переход через год)
# ============================================================================


class TestNextOccurrence:
    def test_this_year_future(self) -> None:
        # 28 мая 2026 от 1 января 2026 → 28 мая 2026
        occ = next_occurrence("fixed", date(2026, 1, 1), month=5, day=28)
        assert occ.date == date(2026, 5, 28)

    def test_next_year(self) -> None:
        # 28 мая 2026 от 1 июня 2026 → 28 мая 2027
        occ = next_occurrence("fixed", date(2026, 6, 1), month=5, day=28)
        assert occ.date == date(2027, 5, 28)

    def test_today(self) -> None:
        # Сегодня = сегодня
        occ = next_occurrence("fixed", date(2026, 5, 28), month=5, day=28)
        assert occ.date == date(2026, 5, 28)


# ============================================================================
# is_today
# ============================================================================


class TestIsToday:
    def test_true(self) -> None:
        assert is_today("fixed", date(2026, 5, 28), month=5, day=28)

    def test_false(self) -> None:
        assert not is_today("fixed", date(2026, 5, 27), month=5, day=28)


# ============================================================================
# days_until
# ============================================================================


class TestDaysUntil:
    def test_zero(self) -> None:
        assert days_until("fixed", date(2026, 5, 28), month=5, day=28) == 0

    def test_one_day(self) -> None:
        assert days_until("fixed", date(2026, 5, 27), month=5, day=28) == 1

    def test_next_year(self) -> None:
        # 1 января 2026 → 28 мая 2026 = 147 дней
        # (31+28+31+30+27 = 147)
        assert days_until("fixed", date(2026, 1, 1), month=5, day=28) == 147


# ============================================================================
# Чек-листы: известные праздники
# ============================================================================


class TestKnownHolidays:
    """Известные праздники для проверки корректности."""

    def test_mothers_day_2026(self) -> None:
        # День матери в России — последнее воскресенье ноября.
        # Ноябрь 2026: 1, 8, 15, 22, 29. Последнее — 29.
        occ = holiday_occurrence("last_weekday", 2026, month=11, weekday=SUN)
        assert occ.date == date(2026, 11, 29)

    def test_mothers_day_2024(self) -> None:
        # Ноябрь 2024: 3, 10, 17, 24, 31. Нет, погодите — 30 дней.
        # 1 пт, 2 са, 3 вс, ..., 24 вс, последний вс = 24
        occ = holiday_occurrence("last_weekday", 2024, month=11, weekday=SUN)
        assert occ.date == date(2024, 11, 24)

    def test_border_guard_day(self) -> None:
        # День пограничника — 28 мая каждый год.
        occ = holiday_occurrence("fixed", 2026, month=5, day=28)
        assert occ.date == date(2026, 5, 28)

    def test_teacher_day_russia_2026(self) -> None:
        # День учителя в России — первое воскресенье октября.
        # Октябрь 2026: 4 вс (первое вс), 11, 18, 25
        occ = holiday_occurrence("nth_weekday", 2026, month=10, nth=1, weekday=SUN)
        assert occ.date == date(2026, 10, 4)

    def test_knowledge_day_russia(self) -> None:
        # День знаний — 1 сентября (фиксированный).
        occ = holiday_occurrence("fixed", 2026, month=9, day=1)
        assert occ.date == date(2026, 9, 1)

    def test_medical_worker_day_2026(self) -> None:
        # День медицинского работника — третье воскресенье июня.
        # Июнь 2026: 7, 14, 21, 28. Третье вс — 21.
        occ = holiday_occurrence("nth_weekday", 2026, month=6, nth=3, weekday=SUN)
        assert occ.date == date(2026, 6, 21)
