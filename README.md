# 🎂 Telegram-бот «Напоминалка о днях рождения»

Бот помогает не забыть поздравить близких, друзей и коллег вовремя и
генерирует готовое поздравление с учётом имени, степени родства, увлечений
и (если указан год рождения) возраста.

## Возможности

- **Добавление контактов**: имя, дата рождения (`ДД.ММ` или `ДД.ММ.ГГГГ`),
  кем приходится (свободный текст), увлечения, род деятельности (опционально).
- **Гибкие напоминания**: пользователь сам выбирает, за сколько дней напоминать
  и в какое время (с учётом своего часового пояса).
- **Готовые поздравления**: шаблонные тексты с учётом группы (семья/работа/
  дружба/нейтрально), увлечений и круглых дат (юбилеев).
- **Монетизация (freemium)**:
  - **Free** — до 2 контактов.
  - **Premium** — безлимит контактов, **799 ⭐ Telegram Stars** (≈ 7$) на 30 дней.
  - Оплата прямо в Telegram через **Telegram Stars**, без внешних ссылок.

## Стек

- **Python 3.12 + aiogram 3.x** (long polling)
- **PostgreSQL** (Supabase free tier или любой внешний/локальный Postgres)
- **asyncpg** — асинхронный драйвер PG
- **APScheduler** — in-process планировщик напоминаний
- **Docker + docker-compose** для деплоя
- **Тесты**: pytest + pytest-asyncio (38 тестов, ruff, mypy)

---

## 🚀 Быстрый старт (деплой на VPS)

### 1. Создайте бота в Telegram

1. Откройте [@BotFather](https://t.me/BotFather).
2. Команда `/newbot` → задайте имя и username.
3. Скопируйте **токен** (например, `123456789:ABCdefGhi...`).

### 2. Создайте БД на Supabase (бесплатно)

1. Зарегистрируйтесь на [supabase.com](https://supabase.com).
2. **New Project** → задайте пароль для пользователя `postgres`.
3. После создания откройте **Project Settings → Database → Connection string**.
4. Скопируйте URL вида:
   ```
   postgresql://postgres:<ВАШ_ПАРОЛЬ>@db.<project-ref>.supabase.co:5432/postgres
   ```
5. Откройте **SQL Editor** в Supabase и выполните содержимое файла
   [`bot/db/schema.sql`](bot/db/schema.sql) — это создаст таблицы.

> Альтернатива: любой локальный PostgreSQL (см. `docker-compose.yml`,
> раскомментируйте секцию `postgres`).

### 3. Арендуйте VPS

Подойдёт любой российский VPS с Ubuntu 22.04/24.04, 1 vCPU / 1 GB RAM:
- [Timeweb Cloud](https://timeweb.cloud)
- [Beget](https://beget.com)
- [Aeza](https://aeza.net)
- [VDSina](https://vdsina.com)

Стоимость — от ~150–300 ₽/мес.

### 4. Установите Docker на VPS

```bash
ssh root@<IP_ВАШЕГО_VPS>
apt update && apt install -y curl git
curl -fsSL https://get.docker.com | sh
systemctl enable --now docker
```

### 5. Разверните бота

```bash
# Клонируем репозиторий
git clone <URL_ВАШЕГО_РЕПОЗИТОРИЯ> telegram_hb_bot
cd telegram_hb_bot

# Копируем шаблон конфигурации
cp .env.prod.example .env.prod

# Редактируем .env.prod — вписываем токен и DSN PostgreSQL
nano .env.prod
```

В `.env` заполните минимум:
```env
BOT_TOKEN=<токен от BotFather>
POSTGRES_DSN=postgresql://postgres:<пароль>@db.<ref>.supabase.co:5432/postgres
POSTGRES_SSL=require
AUTO_APPLY_SCHEMA=true
```

Запуск:
```bash
docker compose up -d --build
docker compose logs -f bot
```

Проверьте, что в логах появились строки `db_connected`, `scheduler_started`,
`polling_started`.

### 6. Проверка

- Откройте бота в Telegram.
- Команда `/start` → выбор часового пояса → готово.
- `/add` → добавьте тестовый контакт.
- `/list` → список ближайших дней рождения.
- `/premium` → экран оплаты Premium.

---

## 🧑‍💻 Локальная разработка

### Требования

- Python 3.12+
- Локальный PostgreSQL 16 (или Supabase)

### Установка

```bash
git clone <URL> telegram_hb_bot
cd telegram_hb_bot
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

### Тесты

Тесты требуют локальный PostgreSQL. На macOS:
```bash
brew install postgresql@16
brew services start postgresql@16
createuser testuser --superuser
```

Запуск:
```bash
export TEST_PG_HOST=127.0.0.1 \
       TEST_PG_PORT=5432 \
       TEST_PG_USER=testuser \
       TEST_PG_PASSWORD=... \
       TEST_PG_DB=postgres
pytest -q
ruff check .
mypy bot
```

---

## 💳 Монетизация: Telegram Stars

- Команда `/premium` показывает invoice на **799 ⭐** (≈ 7$).
- Оплата проходит нативно в Telegram через `bot.send_invoice()`.
- После оплаты срабатывает `successful_payment` → подписка активируется
  на 30 дней.
- При истечении подписки:
  - новые контакты добавить нельзя;
  - существующие сверх лимита остаются видимыми;
  - в напоминаниях появляется баннер с предложением продлить Premium.
- За 3 дня до истечения бот присылает напоминание о продлении.

### Изменить цену

В `.env`:
```env
STARS_PRICE_XTR=799        # 799 Stars ≈ 7$
PREMIUM_PERIOD_DAYS=30     # длительность подписки
FREE_TIER_CONTACTS_LIMIT=2  # лимит на бесплатном тарифе
```

---

## 📂 Структура проекта

```
telegram_hb_bot/
├── bot/
│   ├── main.py              # точка входа: polling + scheduler
│   ├── config.py            # настройки из .env (pydantic-settings)
│   ├── logging_setup.py     # structlog
│   ├── db/
│   │   ├── schema.sql       # DDL таблиц
│   │   ├── pool.py          # asyncpg.create_pool
│   │   └── repo.py          # репозитории (Users, Contacts, Subscriptions, Payments)
│   ├── fsm/states.py        # FSM-состояния диалогов
│   ├── handlers/            # aiogram-хендлеры
│   │   ├── start.py         # /start, онбординг
│   │   ├── contacts.py      # /add, /list, /delete
│   │   ├── settings.py      # /settings
│   │   ├── premium.py       # /premium, Stars invoice
│   │   └── callbacks.py     # «Поздравить» / «Уже поздравил»
│   ├── payments/
│   │   ├── base.py          # интерфейс PaymentProvider
│   │   ├── stars.py         # Telegram Stars
│   │   └── service.py       # оркестратор платежей и подписки
│   ├── services/access.py   # проверка лимитов Free/Premium
│   ├── scheduler.py         # APScheduler: daily_dispatch + subscription_check
│   ├── greetings/
│   │   ├── base.py          # интерфейс Greeter
│   │   ├── templates.py     # шаблонный генератор (fallback)
│   │   ├── gigachat_auth.py # OAuth-авторизация GigaChat
│   │   ├── gigachat.py      # LLM-генератор GigaChat
│   │   ├── service.py       # оркестратор: кэш → LLM → шаблон
│   │   └── factory.py       # выбор генератора по конфигурации
│   └── keyboards.py         # reply/inline клавиатуры
├── templates/
│   └── greetings.yaml       # шаблоны поздравлений по группам
├── tests/                   # pytest (70 тестов)
├── Dockerfile
├── docker-compose.yml
├── pyproject.toml           # ruff, mypy, pytest
├── requirements.txt
└── .env.example
```

---

## 🔧 Команды бота

| Команда    | Описание                                              |
|------------|-------------------------------------------------------|
| `/start`   | Онбординг, выбор часового пояса                       |
| `/add`     | Добавить контакт (имя, дата, родство, увлечения)      |
| `/list`    | Список контактов и ближайших дней рождения            |
| `/delete`  | Удалить контакт                                       |
| `/settings`| Изменить часовой пояс, дни и время напоминаний        |
| `/premium` | Оформить Premium через Telegram Stars                 |
| `/help`    | Справка по командам                                   |

---

## 🤖 GigaChat: генерация поздравлений через ИИ (опционально)

По умолчанию бот использует YAML-шаблоны (`templates/greetings.yaml`).
Для более персонализированных поздравлений можно подключить **GigaChat**
(нейросеть Сбера) — **бесплатно** для разработки.

### Регистрация и получение ключей

1. Зайдите на [developers.sber.ru](https://developers.sber.ru) и войдите
   через Сбербанк ID или зарегистрируйтесь.
2. Создайте проект → выберите **GigaChat API**.
3. В разделе API-ключей создайте новый ключ → получите **Client ID** и
   **Client Secret**.
4. Скопируйте их в `.env`:

```env
GIGACHAT_CLIENT_ID=<ваш_client_id>
GIGACHAT_CLIENT_SECRET=<ваш_client_secret>
GIGACHAT_MODEL=GigaChat-Pro
```

Если поля пустые — бот автоматически работает на шаблонах (без ИИ).

### Сертификат Минцифры РФ

GigaChat API использует сертификат Минцифры РФ. Скачайте корневой сертификат:

```bash
mkdir -p data
curl -o data/russian_trusted_root_ca.cer \
  https://gu-st.ru/content/lither/russian_trusted_root_ca.cer
```

Бот автоматически подхватит этот файл при наличии. Без него GigaChat-вызовы
могут падать с SSL-ошибкой.

### Как это работает

1. При нажатии «🎉 Поздравить» бот сначала проверяет **кэш** (один контакт =
   одно поздравление в день). При повторном нажатии — берётся из кэша мгновенно.
2. Если кэша нет — бот обращается к GigaChat, генерирует поздравление (~2–3 сек)
   с учётом имени, возраста, увлечений и степени родства, и кэширует результат.
3. Под поздравлением появляется кнопка **«🎲 Ещё вариант»** — генерирует новый
   текст через ИИ (до 3 раз в день на контакт).
4. Если GigaChat недоступен/ошибся — бот автоматически откатывается на шаблон.
   Пользователь не видит ошибок.

### Управление лимитами

```env
GIGACHAT_REGENERATIONS_LIMIT=3   # лимит «Ещё вариант» на контакт/день
GIGACHAT_MAX_TOKENS=500          # длина ответа
GIGACHAT_TIMEOUT_SEC=20          # таймаут запроса
```

---

## 🆘 Устранение неполадок

**Бот не стартует, ошибка подключения к БД**
- Проверьте `POSTGRES_DSN` в `.env`.
- Для Supabase обязателен `POSTGRES_SSL=require`.
- Убедитесь, что IP VPS не заблокирован Supabase (Dashboard → Settings → Database → Network Restrictions).

**Напоминания не приходят**
- Проверьте, что в `/settings` выбран правильный часовой пояс.
- `daily_dispatch` запускается каждые 15 минут — подождите до 15 минут после
  времени напоминания.
- В логе (`docker compose logs bot`) ищите `daily_dispatch_done`.

**Оплата Stars не проходит**
- Убедитесь, что у пользователя достаточно Stars (покупаются в Telegram через Fragment).
- Stars должны быть включены для бота: [@BotFather](https://t.me/BotFather) →
  `/mybots` → ваш бот → **Payments** → Telegram Stars.

---

## 📜 Лицензия

MIT
