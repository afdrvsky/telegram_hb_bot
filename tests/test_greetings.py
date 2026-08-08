"""Тесты генератора поздравлений (без БД)."""

from __future__ import annotations

from datetime import date

from bot.db.repo import ContactDTO
from bot.greetings.templates import TemplateGreeter


# Минимально необходимый набор полей для ContactDTO
def _contact(
    cid: int = 1,
    name: str = "Иван",
    birth_md: str = "06-15",
    birth_year: int | None = 1990,
    relation_group: str | None = "family",
    hobbies: str | None = "футболом",
    occupation: str | None = "инженерия",
) -> ContactDTO:
    from datetime import datetime

    return ContactDTO(
        id=cid,
        user_id=111,
        name=name,
        birth_md=birth_md,
        birth_year=birth_year,
        relation=None,
        relation_group=relation_group,
        hobbies=hobbies,
        occupation=occupation,
        created_at=datetime(2024, 1, 1),
    )


class TestTemplateGreeter:
    def setup_method(self) -> None:
        self.g = TemplateGreeter()

    def test_basic_generation(self) -> None:
        c = _contact()
        text = self.g.generate(c, date(2024, 6, 15))
        assert "Иван" in text
        assert len(text) > 50

    def test_name_substitution(self) -> None:
        c = _contact(name="Мария")
        text = self.g.generate(c, date(2024, 6, 15))
        assert "Мария" in text

    def test_extra_with_hobbies_and_occupation(self) -> None:
        c = _contact(hobbies="шахматами", occupation="музыка")
        text = self.g.generate(c, date(2024, 6, 15))
        assert "шахматами" in text
        assert "музыка" in text

    def test_extra_empty_without_fields(self) -> None:
        c = _contact(hobbies=None, occupation=None)
        text = self.g.generate(c, date(2024, 6, 15))
        # Не должно быть "A ещё" без данных
        assert "А ещё" not in text

    def test_group_fallback_to_neutral(self) -> None:
        c = _contact(relation_group=None)
        text = self.g.generate(c, date(2024, 6, 15))
        assert len(text) > 30

    def test_work_group_used(self) -> None:
        c = _contact(relation_group="work")
        text = self.g.generate(c, date(2024, 6, 15))
        assert "Иван" in text  # хотя бы имя подставилось

    def test_deterministic_within_day(self) -> None:
        """Тот же контакт + тот же день → тот же текст."""
        c = _contact(cid=42)
        d = date(2024, 6, 15)
        t1 = self.g.generate(c, d)
        t2 = self.g.generate(c, d)
        assert t1 == t2

    def test_milestone_suffix_for_round_age(self) -> None:
        # 1990 → 2020 = 30 лет (milestone)
        c = _contact(birth_year=1990)
        text = self.g.generate(c, date(2020, 6, 15))
        assert "юбилеем" in text.lower() or "круглая дата" in text.lower()

    def test_no_milestone_for_non_round_age(self) -> None:
        # 1990 → 2023 = 33 года (не milestone)
        c = _contact(birth_year=1990)
        text = self.g.generate(c, date(2023, 6, 15))
        assert "юбилеем" not in text.lower()

    def test_no_milestone_without_year(self) -> None:
        c = _contact(birth_year=None)
        text = self.g.generate(c, date(2024, 6, 15))
        assert "юбилеем" not in text.lower()
