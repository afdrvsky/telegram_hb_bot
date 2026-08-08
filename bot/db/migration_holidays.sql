-- Миграция: добавление таблиц для праздников.
-- Применять на существующей БД, где schema.sql уже выполнен (без раздела holidays).
-- Идемпотентно: все объекты создаются через IF NOT EXISTS.
--
-- На новой БД (где schema.sql применяется целиком) выполнять НЕ нужно —
-- этот скрипт дублирует то, что уже есть в schema.sql.

-- ============================================================================
-- Праздники (каталог пользователя)
-- ============================================================================
CREATE TABLE IF NOT EXISTS holidays (
    id           BIGSERIAL PRIMARY KEY,
    user_id      BIGINT NOT NULL REFERENCES users(telegram_id) ON DELETE CASCADE,
    name         TEXT NOT NULL,
    rule_type    TEXT NOT NULL,
    category     TEXT NOT NULL DEFAULT 'personal',
    month        INT,
    day          INT,
    nth          INT,
    weekday      INT,
    is_active    BOOLEAN NOT NULL DEFAULT TRUE,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT holidays_rule_chk CHECK (
        rule_type IN ('fixed', 'nth_weekday', 'last_weekday')
    ),
    CONSTRAINT holidays_fixed_chk CHECK (
        rule_type <> 'fixed'
        OR (month IS NOT NULL AND day IS NOT NULL)
    ),
    CONSTRAINT holidays_nth_chk CHECK (
        rule_type <> 'nth_weekday'
        OR (month IS NOT NULL AND nth IS NOT NULL AND weekday IS NOT NULL)
    ),
    CONSTRAINT holidays_last_chk CHECK (
        rule_type <> 'last_weekday'
        OR (month IS NOT NULL AND weekday IS NOT NULL)
    ),
    CONSTRAINT holidays_month_chk CHECK (month IS NULL OR (month >= 1 AND month <= 12)),
    CONSTRAINT holidays_day_chk   CHECK (day IS NULL OR (day >= 1 AND day <= 31)),
    CONSTRAINT holidays_nth_chk2  CHECK (nth IS NULL OR (nth >= 1 AND nth <= 5)),
    CONSTRAINT holidays_weekday_chk CHECK (weekday IS NULL OR (weekday >= 0 AND weekday <= 6))
);

CREATE INDEX IF NOT EXISTS idx_holidays_user ON holidays(user_id, is_active);

-- ============================================================================
-- Связь контактов с праздниками (M:N)
-- ============================================================================
CREATE TABLE IF NOT EXISTS contact_holidays (
    contact_id   BIGINT NOT NULL REFERENCES contacts(id) ON DELETE CASCADE,
    holiday_id   BIGINT NOT NULL REFERENCES holidays(id) ON DELETE CASCADE,
    linked_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (contact_id, holiday_id)
);

CREATE INDEX IF NOT EXISTS idx_contact_holidays_contact ON contact_holidays(contact_id);
CREATE INDEX IF NOT EXISTS idx_contact_holidays_holiday ON contact_holidays(holiday_id);
