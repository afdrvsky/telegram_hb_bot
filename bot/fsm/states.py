"""FSM-состояния для пошаговых диалогов."""

from __future__ import annotations

from aiogram.fsm.state import State, StatesGroup


class Onboarding(StatesGroup):
    """Онбординг нового пользователя: выбор часового пояса."""

    timezone = State()


class AddContact(StatesGroup):
    """Добавление нового контакта."""

    name = State()
    birth_date = State()
    relation = State()
    relation_group = State()
    hobbies = State()
    occupation = State()
    confirm = State()


class DeleteContact(StatesGroup):
    """Удаление контакта: выбор из списка."""

    select = State()


class EditContact(StatesGroup):
    """Редактирование существующего контакта (меню по полям).

    select_field — показывает inline-меню с текущими значениями полей и
                   кнопками [✏️] для изменения каждого. Ждёт callback.
    input_value — режим ввода нового значения для выбранного поля.
    """

    select_field = State()
    input_value = State()


class SettingsFlow(StatesGroup):
    """Настройки: изменение часового пояса, дней напоминаний, времени."""

    timezone = State()
    reminder_days = State()
    reminder_time = State()


class RegenerateFlow(StatesGroup):
    """Диалог регенерации поздравления: запрос замечаний пользователя."""

    waiting_notes = State()


class ManageHolidays(StatesGroup):
    """Управление праздниками: создание через wizard + редактирование."""

    # Wizard создания
    name = State()              # ввод названия
    rule_type = State()         # выбор типа даты
    month = State()             # выбор месяца
    day = State()               # ввод дня (для fixed)
    nth = State()               # выбор номера недели (для nth_weekday)
    weekday = State()           # выбор дня недели (для nth/last)
    category = State()          # выбор категории
    confirm = State()           # подтверждение
    link = State()              # привязка к контактам (опционально)

    # Редактирование
    edit_field = State()        # выбор поля для изменения
    edit_value = State()        # ввод нового значения
