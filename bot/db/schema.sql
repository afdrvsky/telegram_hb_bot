-- Схема БД для Telegram-бота «Напоминалка о днях рождения»
--
-- Применение:
--   1. Локальная разработка (локальный PostgreSQL): AUTO_APPLY_SCHEMA=true.
--   2. Supabase (production): AUTO_APPLY_SCHEMA=false + выполнить этот файл
--      один раз через SQL Editor в Supabase Dashboard. Причина: Supavisor
--      (session pooler) блокирует DDL-операции (CREATE FUNCTION, CREATE TRIGGER).

-- ============================================================================
-- Пользователи бота
-- ============================================================================
CREATE TABLE IF NOT EXISTS users (
    telegram_id    BIGINT PRIMARY KEY,
    timezone       TEXT NOT NULL,                              -- IANA tz, напр. 'Europe/Moscow'
    reminder_days  INT[] NOT NULL DEFAULT '{7,0}',             -- за сколько дней напоминать
    reminder_time  TIME NOT NULL DEFAULT '09:00',              -- локальное время напоминания
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ============================================================================
-- Контакты (именинники)
-- ============================================================================
CREATE TABLE IF NOT EXISTS contacts (
    id              BIGSERIAL PRIMARY KEY,
    user_id         BIGINT NOT NULL REFERENCES users(telegram_id) ON DELETE CASCADE,
    name            TEXT NOT NULL,
    birth_md        CHAR(5) NOT NULL,                          -- 'MM-DD' (для ежегодных совпадений)
    birth_year      INT,                                       -- nullable: год неизвестен
    relation        TEXT,                                      -- свободный ввод
    relation_group  TEXT,                                      -- 'family'|'work'|'friend'|'neutral'
    hobbies         TEXT,                                      -- свободный текст
    occupation      TEXT,                                      -- опционально
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT contacts_relation_group_chk CHECK (
        relation_group IN ('family', 'work', 'friend', 'neutral')
    ),
    CONSTRAINT contacts_birth_md_chk CHECK (birth_md ~ '^\d{2}-\d{2}$')
);

CREATE INDEX IF NOT EXISTS idx_contacts_user_md  ON contacts(user_id, birth_md);
CREATE INDEX IF NOT EXISTS idx_contacts_birth_md ON contacts(birth_md);

-- ============================================================================
-- Подписки (монетизация)
-- ============================================================================
CREATE TABLE IF NOT EXISTS subscriptions (
    user_id          BIGINT PRIMARY KEY REFERENCES users(telegram_id) ON DELETE CASCADE,
    tier             TEXT NOT NULL DEFAULT 'free',             -- 'free' | 'premium'
    premium_until    TIMESTAMPTZ,                              -- NULL = нет активной Premium
    provider         TEXT,                                     -- 'stars' | 'yookassa' | NULL
    last_payment_id  TEXT,                                     -- id последнего платежа для идемпотентности
    notified_expiring BOOLEAN NOT NULL DEFAULT FALSE,         -- флаг «уже уведомили об истечении»
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT subscriptions_tier_chk CHECK (tier IN ('free', 'premium'))
);

-- ============================================================================
-- История платежей
-- ============================================================================
CREATE TABLE IF NOT EXISTS payments (
    id                   BIGSERIAL PRIMARY KEY,
    user_id              BIGINT NOT NULL REFERENCES users(telegram_id) ON DELETE CASCADE,
    provider             TEXT NOT NULL,                        -- 'stars' | 'yookassa'
    provider_payment_id  TEXT NOT NULL,                        -- id платежа у провайдера
    amount               NUMERIC(10, 2) NOT NULL,
    currency             TEXT NOT NULL,                        -- 'XTR' | 'RUB' | 'USD'
    status               TEXT NOT NULL,                        -- 'pending' | 'succeeded' | 'canceled'
    period_days          INT NOT NULL DEFAULT 30,
    created_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
    completed_at         TIMESTAMPTZ,
    UNIQUE(provider, provider_payment_id)                      -- идемпотентность
);

CREATE INDEX IF NOT EXISTS idx_payments_user ON payments(user_id, created_at DESC);

-- ============================================================================
-- Кэш сгенерированных поздравлений (1 контакт = 1 поздравление в день)
-- ============================================================================
CREATE TABLE IF NOT EXISTS greetings_cache (
    contact_id     BIGINT NOT NULL REFERENCES contacts(id) ON DELETE CASCADE,
    for_date       DATE NOT NULL,
    source         TEXT NOT NULL,             -- 'llm' | 'template'
    text           TEXT NOT NULL,
    regenerations  INT NOT NULL DEFAULT 0,    -- сколько раз нажимали «Ещё вариант»
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (contact_id, for_date)
);

-- ============================================================================
-- Праздники (каталог пользователя)
-- ============================================================================
-- Поддерживаются три rule_type:
--   'fixed'        — ежегодно в один и тот же день (28.05). Поля: month, day.
--   'nth_weekday'  — N-й день недели месяца («второе воскресенье ноября»). Поля: month, nth, weekday.
--   'last_weekday' — последний день недели месяца («последнее воскресенье марта»). Поля: month, weekday.
-- Дни недели: 0=понедельник ... 6=воскресенье (Python convention).
CREATE TABLE IF NOT EXISTS holidays (
    id           BIGSERIAL PRIMARY KEY,
    user_id      BIGINT NOT NULL REFERENCES users(telegram_id) ON DELETE CASCADE,
    name         TEXT NOT NULL,                              -- «День матери», «День рождения»
    rule_type    TEXT NOT NULL,                              -- 'fixed' | 'nth_weekday' | 'last_weekday'
    category     TEXT NOT NULL DEFAULT 'personal',           -- 'birthday' | 'professional' | 'family' | 'personal'
    month        INT,                                        -- 1-12 (для всех типов)
    day          INT,                                        -- 1-31 (для 'fixed')
    nth          INT,                                        -- 1-5 (для 'nth_weekday')
    weekday      INT,                                        -- 0-6 (для 'nth_weekday' и 'last_weekday')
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

-- ============================================================================
-- Триггер: обновление updated_at в subscriptions
-- ============================================================================
CREATE OR REPLACE FUNCTION fn_subscriptions_touch() RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at := now();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_subscriptions_touch ON subscriptions;
CREATE TRIGGER trg_subscriptions_touch
    BEFORE UPDATE ON subscriptions
    FOR EACH ROW
    EXECUTE FUNCTION fn_subscriptions_touch();
