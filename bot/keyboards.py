"""Конструкторы reply/inline клавиатур.

Все клавиатуры вынесены в один модуль для удобства сопровождения.
"""

from __future__ import annotations

from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
)

from bot.db.repo import ContactDTO
from bot.handlers.shared import esc, fmt_birth_date

# ============================================================================
# Callback-префиксы (для роутинга callback_query)
# ============================================================================

CB_ONBOARD_TZ = "onboard_tz:"  # onboard_tz:<ZoneId>
CB_RELATION_GROUP = "rel_group:"  # rel_group:<group>
CB_SKIP_OCCUPATION = "skip_occ"
CB_CANCEL = "cancel"
CB_CONFIRM_ADD = "confirm_add"
CB_DELETE = "delete:"  # delete:<contact_id>
CB_PREMIUM = "premium"
CB_PREMIUM_STARS = "premium_stars"
CB_SETTINGS = "settings:"
CB_SETTINGS_TZ = "set_tz:"
CB_SETTINGS_DAYS = "set_days:"
CB_SETTINGS_TIME = "set_time:"
CB_GREET = "greet:"  # greet:<contact_id>
CB_DONE_GREET = "done:"  # done:<contact_id>
CB_REGENERATE = "regen:"  # regen:<contact_id>

# Редактирование контакта
CB_CONTACT_ACTION = "cact:"  # cact:<contact_id> — выбрать контакт для редактирования из /list
CB_EDIT_FIELD = "efld:"  # efld:<field> — выбрать поле для изменения
CB_SAVE_EDIT = "edit_save"  # завершить редактирование

# Праздники
CB_HOLIDAYS_MENU = "hol_menu"  # открыть меню праздников
CB_HOLIDAY_ADD = "hol_add"  # начать добавление праздника
CB_HOLIDAY_TYPE = "hol_type:"  # hol_type:<fixed|nth|last> — выбор типа даты
CB_HOLIDAY_MONTH = "hol_mon:"  # hol_mon:<1-12>
CB_HOLIDAY_NTH = "hol_nth:"  # hol_nth:<1-5>
CB_HOLIDAY_WEEKDAY = "hol_wd:"  # hol_wd:<0-6>
CB_HOLIDAY_CATEGORY = "hol_cat:"  # hol_cat:<category>
CB_HOLIDAY_SAVE = "hol_save"  # подтвердить создание праздника
CB_HOLIDAY_DELETE = "hol_del:"  # hol_del:<id> — удалить из подменю действий
CB_HOLIDAY_OPEN = "hol_open:"  # hol_open:<id> — открыть подменю действий из списка
CB_HOLIDAY_EDIT_FIELD = "hol_ef:"  # hol_ef:<field> — выбрать поле для изменения
CB_HOLIDAY_LINK = "hol_link:"  # hol_link:<holiday_id> — привязать к контактам
CB_HOLIDAY_LINK_TOGGLE = "hol_lt:"  # hol_lt:<holiday_id>:<contact_id>


# ============================================================================
# Reply (нижние) клавиатуры
# ============================================================================

POPULAR_TZS = [
    "Europe/Moscow",
    "Europe/Kaliningrad",
    "Europe/Samara",
    "Asia/Yekaterinburg",
    "Asia/Omsk",
    "Asia/Krasnoyarsk",
    "Asia/Irkutsk",
    "Asia/Yakutsk",
    "Asia/Vladivostok",
    "Europe/Kiev",
    "Europe/Minsk",
    "Asia/Tashkent",
    "Asia/Almaty",
]


def timezone_keyboard(prefix: str = CB_ONBOARD_TZ) -> InlineKeyboardMarkup:
    """Inline-клавиатура выбора часового пояса (популярные)."""
    buttons = [
        [
            InlineKeyboardButton(
                text=tz.split("/")[-1].replace("_", " "), callback_data=f"{prefix}{tz}"
            )
        ]
        for tz in POPULAR_TZS
    ]
    buttons.append(
        [InlineKeyboardButton(text="✏️ Ввести вручную", callback_data=f"{prefix}__manual")]
    )
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def cancel_keyboard() -> ReplyKeyboardMarkup:
    """Reply-клавиатура с кнопкой отмены."""
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="❌ Отмена")]],
        resize_keyboard=True,
        one_time_keyboard=False,
    )


def skip_or_cancel_keyboard() -> ReplyKeyboardMarkup:
    """Reply-клавиатура: Пропустить / Отмена."""
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="⏭ Пропустить"), KeyboardButton(text="❌ Отмена")]],
        resize_keyboard=True,
    )


def hide_keyboard() -> ReplyKeyboardRemove:
    return ReplyKeyboardRemove()


# ============================================================================
# Главное меню (постоянная reply-клавиатура)
# ============================================================================


def main_menu() -> ReplyKeyboardMarkup:
    """Постоянное главное меню с кнопками управления (всегда видимо)."""
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="➕ Добавить"), KeyboardButton(text="📋 Список")],
            [KeyboardButton(text="🎉 Праздники"), KeyboardButton(text="🗑 Удалить")],
            [KeyboardButton(text="⚙️ Настройки"), KeyboardButton(text="⭐ Premium")],
            [KeyboardButton(text="❓ Помощь")],
        ],
        resize_keyboard=True,
        is_persistent=True,
    )


# Тексты кнопок главного меню — для роутинга
BTN_ADD = "➕ Добавить"
BTN_LIST = "📋 Список"
BTN_HOLIDAYS = "🎉 Праздники"
BTN_DELETE = "🗑 Удалить"
BTN_SETTINGS = "⚙️ Настройки"
BTN_PREMIUM = "⭐ Premium"
BTN_HELP = "❓ Помощь"


# ============================================================================
# Inline-клавиатуры
# ============================================================================


def relation_group_keyboard() -> InlineKeyboardMarkup:
    """Выбор группы родства для шаблонов поздравления."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="👪 Семья", callback_data=f"{CB_RELATION_GROUP}family"),
                InlineKeyboardButton(text="💼 Работа", callback_data=f"{CB_RELATION_GROUP}work"),
            ],
            [
                InlineKeyboardButton(text="🤝 Дружба", callback_data=f"{CB_RELATION_GROUP}friend"),
                InlineKeyboardButton(
                    text="👤 Нейтрально", callback_data=f"{CB_RELATION_GROUP}neutral"
                ),
            ],
        ]
    )


def confirm_add_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ Сохранить", callback_data=CB_CONFIRM_ADD),
                InlineKeyboardButton(text="❌ Отмена", callback_data=CB_CANCEL),
            ]
        ]
    )


def contacts_list_keyboard(contacts: list[ContactDTO]) -> InlineKeyboardMarkup:
    """Inline-клавиатура со списком контактов (для удаления)."""
    buttons = [
        [
            InlineKeyboardButton(
                text=f"🗑 {esc(c.name)} ({fmt_birth_date(c)})",
                callback_data=f"{CB_DELETE}{c.id}",
            )
        ]
        for c in contacts
    ]
    buttons.append([InlineKeyboardButton(text="❌ Отмена", callback_data=CB_CANCEL)])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def premium_keyboard() -> InlineKeyboardMarkup:
    """Клавиатура оплаты Premium."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="⭐ Оплатить Premium (799 Stars)", callback_data=CB_PREMIUM_STARS
                )
            ],
        ]
    )


def settings_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🌍 Часовой пояс", callback_data=f"{CB_SETTINGS}tz")],
            [InlineKeyboardButton(text="🔔 Дни напоминаний", callback_data=f"{CB_SETTINGS}days")],
            [InlineKeyboardButton(text="🕐 Время напоминаний", callback_data=f"{CB_SETTINGS}time")],
        ]
    )


def settings_days_keyboard() -> InlineKeyboardMarkup:
    """Готовые наборы дней напоминаний."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Только в день (0)", callback_data=f"{CB_SETTINGS_DAYS}0")],
            [
                InlineKeyboardButton(
                    text="За 1 день + в день", callback_data=f"{CB_SETTINGS_DAYS}1,0"
                ),
                InlineKeyboardButton(
                    text="За 3 дня + в день", callback_data=f"{CB_SETTINGS_DAYS}3,0"
                ),
            ],
            [
                InlineKeyboardButton(
                    text="За неделю + в день", callback_data=f"{CB_SETTINGS_DAYS}7,0"
                ),
                InlineKeyboardButton(
                    text="Неделя + 1 день + в день", callback_data=f"{CB_SETTINGS_DAYS}7,1,0"
                ),
            ],
        ]
    )


def settings_time_keyboard() -> InlineKeyboardMarkup:
    """Выбор времени напоминаний — только целые часы."""
    hours = [7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22]
    rows: list[list[InlineKeyboardButton]] = []
    # По 4 кнопки в ряд
    for i in range(0, len(hours), 4):
        chunk = hours[i : i + 4]
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"{h:02d}:00", callback_data=f"{CB_SETTINGS_TIME}{h:02d}:00"
                )
                for h in chunk
            ]
        )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def greeting_keyboard(contact_id: int) -> InlineKeyboardMarkup:
    """Клавиатура после напоминания: поздравить/уже поздравил."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🎉 Поздравить", callback_data=f"{CB_GREET}{contact_id}"),
                InlineKeyboardButton(
                    text="✓ Уже поздравил", callback_data=f"{CB_DONE_GREET}{contact_id}"
                ),
            ],
        ]
    )


# ============================================================================
# Список контактов для редактирования (inline-выбор из /list)
# ============================================================================


def edit_select_keyboard(contacts: list[ContactDTO]) -> InlineKeyboardMarkup:
    """Inline-клавиатура выбора контакта для редактирования (под списком /list)."""
    buttons = [
        [
            InlineKeyboardButton(
                text=f"✏️ {esc(c.name)} ({fmt_birth_date(c)})",
                callback_data=f"{CB_CONTACT_ACTION}{c.id}",
            )
        ]
        for c in contacts
    ]
    buttons.append([InlineKeyboardButton(text="❌ Отмена", callback_data=CB_CANCEL)])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


# ============================================================================
# Меню редактирования контакта (по полям)
# ============================================================================

# Человекочитаемые подписи полей и формат отображения значений.
# Порядок = порядок отображения в меню.
EDITABLE_FIELDS: list[tuple[str, str]] = [
    ("name", "👤 Имя"),
    ("birth_md", "🎂 Дата рождения"),
    ("relation", "🤔 Кем приходится"),
    ("relation_group", "🏷 Группа"),
    ("hobbies", "🎯 Увлечения"),
    ("occupation", "💼 Деятельность"),
]

# Маппинг value→label для relation_group
_RELATION_GROUP_LABELS = {
    "family": "👪 Семья",
    "work": "💼 Работа",
    "friend": "🤝 Дружба",
    "neutral": "👤 Нейтрально",
}


def _format_field_value(field: str, contact: ContactDTO) -> str:
    """Форматирует значение поля контакта для отображения в меню редактирования."""
    if field == "name":
        return esc(contact.name)
    if field == "birth_md":
        # birth_md хранится как 'MM-DD', показываем как dd.mm(.yyyy)
        md = contact.birth_md
        day = md[3:5] if len(md) >= 5 else "??"
        month = md[:2] if len(md) >= 2 else "??"
        if contact.birth_year:
            return f"{day}.{month}.{contact.birth_year}"
        return f"{day}.{month}"
    if field == "relation":
        return esc(contact.relation) or "—"
    if field == "relation_group":
        return _RELATION_GROUP_LABELS.get(contact.relation_group or "", "—")
    if field == "hobbies":
        return esc(contact.hobbies) or "—"
    if field == "occupation":
        return esc(contact.occupation) or "—"
    return "—"


def edit_contact_keyboard(contact: ContactDTO) -> InlineKeyboardMarkup:
    """Inline-меню редактирования контакта: текущие значения + кнопки по полям.

    Каждое поле — inline-кнопка со значением. Клик → ввод нового значения.
    Внизу — [✅ Готово] для завершения.
    """
    rows: list[list[InlineKeyboardButton]] = []
    for field, label in EDITABLE_FIELDS:
        value = _format_field_value(field, contact)
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"{label}: {value}",
                    callback_data=f"{CB_EDIT_FIELD}{field}",
                )
            ]
        )
    rows.append([InlineKeyboardButton(text="✅ Готово", callback_data=CB_SAVE_EDIT)])
    return InlineKeyboardMarkup(inline_keyboard=rows)


# ============================================================================
# Праздники — клавиатуры
# ============================================================================

from bot.calendar_utils import MONTH_LABELS_RU, WEEKDAY_LABELS_RU  # noqa: E402
from bot.db.repo import HolidayDTO  # noqa: E402


def holidays_list_keyboard(holidays: list[HolidayDTO]) -> InlineKeyboardMarkup:
    """Список праздников пользователя.

    Клик на праздник — открывает подменю действий (а не удаляет).
    Внизу: «➕ Добавить праздник» и «❌ Закрыть».
    """
    rows: list[list[InlineKeyboardButton]] = []
    for h in holidays:
        status = "✅" if h.is_active else "❌"
        rows.append([
            InlineKeyboardButton(
                text=f"{status} {esc(h.name)}",
                callback_data=f"{CB_HOLIDAY_OPEN}{h.id}",
            )
        ])
    rows.append([InlineKeyboardButton(text="➕ Добавить праздник", callback_data=CB_HOLIDAY_ADD)])
    rows.append([InlineKeyboardButton(text="❌ Закрыть", callback_data=CB_CANCEL)])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def holiday_actions_keyboard(holiday_id: int, is_active: bool) -> InlineKeyboardMarkup:
    """Подменю действий праздника: редактировать / вкл-выкл / привязать / удалить."""
    toggle_text = "❌ Выключить" if is_active else "✅ Включить"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="✏️ Изменить", callback_data=f"{CB_HOLIDAY_EDIT_FIELD}{holiday_id}")],
            [
                InlineKeyboardButton(text=toggle_text, callback_data=f"{CB_HOLIDAY_OPEN}{holiday_id}:toggle"),
                InlineKeyboardButton(text="🔗 К контактам", callback_data=f"{CB_HOLIDAY_LINK}{holiday_id}"),
            ],
            [InlineKeyboardButton(text="🗑 Удалить", callback_data=f"{CB_HOLIDAY_DELETE}{holiday_id}")],
            [InlineKeyboardButton(text="↩️ Назад", callback_data=CB_HOLIDAYS_MENU)],
        ]
    )


def holiday_edit_fields_keyboard(holiday_id: int, holiday: HolidayDTO) -> InlineKeyboardMarkup:
    """Inline-меню выбора поля для редактирования."""
    from bot.calendar_utils import MONTH_LABELS_RU

    # Текущие значения для отображения
    if holiday.rule_type == "fixed":
        date_val = f"{holiday.day} {MONTH_LABELS_RU.get(holiday.month or 0, '')}"
    elif holiday.rule_type == "nth_weekday":
        nth_words = {1: "1-е", 2: "2-е", 3: "3-е", 4: "4-е", 5: "5-е"}
        wd_words = {0: "Пн", 1: "Вт", 2: "Ср", 3: "Чт", 4: "Пт", 5: "Сб", 6: "Вс"}
        date_val = (
            f"{nth_words.get(holiday.nth or 0, holiday.nth)} "
            f"{wd_words.get(holiday.weekday or 0, '')} "
            f"{MONTH_LABELS_RU.get(holiday.month or 0, '')}"
        )
    elif holiday.rule_type == "last_weekday":
        wd_words = {0: "Пн", 1: "Вт", 2: "Ср", 3: "Чт", 4: "Пт", 5: "Сб", 6: "Вс"}
        date_val = (
            f"последнее {wd_words.get(holiday.weekday or 0, '')} "
            f"{MONTH_LABELS_RU.get(holiday.month or 0, '')}"
        )
    else:
        date_val = "—"

    cat_labels = {
        "professional": "💼 Профессиональный",
        "family": "👪 Семейный",
        "personal": "👤 Личный",
    }

    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(
                text=f"👤 Название: {esc(holiday.name)}",
                callback_data=f"{CB_HOLIDAY_EDIT_FIELD}{holiday_id}:name",
            )],
            [InlineKeyboardButton(
                text=f"📅 Дата: {date_val}",
                callback_data=f"{CB_HOLIDAY_EDIT_FIELD}{holiday_id}:date",
            )],
            [InlineKeyboardButton(
                text=f"🏷 Категория: {cat_labels.get(holiday.category, holiday.category)}",
                callback_data=f"{CB_HOLIDAY_EDIT_FIELD}{holiday_id}:category",
            )],
            [InlineKeyboardButton(text="↩️ Назад", callback_data=f"{CB_HOLIDAY_OPEN}{holiday_id}")],
        ]
    )


def holiday_type_keyboard() -> InlineKeyboardMarkup:
    """Выбор типа даты праздника."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📅 Фиксированная дата (28 мая)", callback_data=f"{CB_HOLIDAY_TYPE}fixed")],
        [InlineKeyboardButton(text="🔁 N-й день недели (2-е вс ноября)", callback_data=f"{CB_HOLIDAY_TYPE}nth")],
        [InlineKeyboardButton(text="🔚 Последний день недели (последнее вс марта)", callback_data=f"{CB_HOLIDAY_TYPE}last")],
        [InlineKeyboardButton(text="❌ Отмена", callback_data=CB_CANCEL)],
    ])


def months_keyboard(prefix: str = CB_HOLIDAY_MONTH) -> InlineKeyboardMarkup:
    """Выбор месяца (3 колонки)."""
    rows: list[list[InlineKeyboardButton]] = []
    for i in range(1, 13, 3):
        row = []
        for m in range(i, min(i + 3, 13)):
            label = MONTH_LABELS_RU[m].capitalize()
            row.append(InlineKeyboardButton(text=label, callback_data=f"{prefix}{m}"))
        rows.append(row)
    rows.append([InlineKeyboardButton(text="❌ Отмена", callback_data=CB_CANCEL)])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def nth_keyboard() -> InlineKeyboardMarkup:
    """Выбор номера недели (1-5)."""
    labels = {1: "1-й", 2: "2-й", 3: "3-й", 4: "4-й", 5: "5-й"}
    rows = [
        [InlineKeyboardButton(text=labels[n], callback_data=f"{CB_HOLIDAY_NTH}{n}") for n in range(1, 6)],
        [InlineKeyboardButton(text="❌ Отмена", callback_data=CB_CANCEL)],
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def weekdays_keyboard(prefix: str = CB_HOLIDAY_WEEKDAY) -> InlineKeyboardMarkup:
    """Выбор дня недели (0=Пн ... 6=Вс)."""
    labels = {i: WEEKDAY_LABELS_RU[i].capitalize() for i in range(7)}
    rows = [
        [
            InlineKeyboardButton(text=labels[i], callback_data=f"{prefix}{i}")
            for i in range(0, 7, 2)
        ],
        [
            InlineKeyboardButton(text=labels[i], callback_data=f"{prefix}{i}")
            for i in range(1, 7, 2)
        ],
        [InlineKeyboardButton(text="❌ Отмена", callback_data=CB_CANCEL)],
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def holiday_category_keyboard() -> InlineKeyboardMarkup:
    """Выбор категории праздника."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="💼 Профессиональный", callback_data=f"{CB_HOLIDAY_CATEGORY}professional"),
            InlineKeyboardButton(text="👪 Семейный", callback_data=f"{CB_HOLIDAY_CATEGORY}family"),
        ],
        [
            InlineKeyboardButton(text="👤 Личный", callback_data=f"{CB_HOLIDAY_CATEGORY}personal"),
        ],
        [InlineKeyboardButton(text="❌ Отмена", callback_data=CB_CANCEL)],
    ])


def holiday_confirm_keyboard() -> InlineKeyboardMarkup:
    """Подтверждение создания праздника."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="✅ Сохранить", callback_data=CB_HOLIDAY_SAVE),
            InlineKeyboardButton(text="❌ Отмена", callback_data=CB_CANCEL),
        ],
    ])


def holiday_link_keyboard(
    holiday_id: int,
    contacts: list,
    linked_ids: set[int],
) -> InlineKeyboardMarkup:
    """Привязка праздника к контактам (toggle).

    Args:
        holiday_id: ID праздника.
        contacts: Список ContactDTO.
        linked_ids: Множество ID контактов, уже привязанных.
    """
    rows: list[list[InlineKeyboardButton]] = []
    for c in contacts:
        mark = "✅" if c.id in linked_ids else "⬜"
        rows.append([
            InlineKeyboardButton(
                text=f"{mark} {esc(c.name)}",
                callback_data=f"{CB_HOLIDAY_LINK_TOGGLE}{holiday_id}:{c.id}",
            )
        ])
    rows.append([InlineKeyboardButton(text="✅ Готово", callback_data=CB_SAVE_EDIT)])
    return InlineKeyboardMarkup(inline_keyboard=rows)
