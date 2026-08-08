# Инструкция по разворачиванию на VPS (Debian)

Подробное пошаговое руководство для разворачивания бота + PostgreSQL на одном VPS.

---

## 1. Базовая настройка VPS

### 1.1. Подключение

```bash
ssh root@<IP_ВАШЕГО_VPS>
```

### 1.2. Обновление системы

```bash
apt update && apt upgrade -y
```

### 1.3. Создание пользователя deploy

```bash
adduser deploy
usermod -aG sudo deploy
```

### 1.4. Настройка SSH-ключа для deploy

**На маке** (если ещё нет ключа):
```bash
ssh-keygen -t ed25519 -C "deploy@vps"
```

Скопировать ключ на сервер:
```bash
ssh-copy-id deploy@<IP_ВАШЕГО_VPS>
```

Проверить, что вход по ключу работает:
```bash
ssh deploy@<IP_ВАШЕГО_VPS>
```

### 1.5. Отключить root-логин по паролю (опционально, для безопасности)

```bash
sudo nano /etc/ssh/sshd_config
```

Установить:
```
PermitRootLogin no
PasswordAuthentication no
```

Перезапустить SSH:
```bash
sudo systemctl restart sshd
```

### 1.6. Настройка файрвола

```bash
sudo apt install -y ufw
sudo ufw default deny incoming
sudo ufw default allow outgoing
sudo ufw allow 22/tcp       # SSH
sudo ufw allow 80/tcp       # HTTP (для webhook/бэкапов, опционально)
sudo ufw allow 443/tcp      # HTTPS (опционально)
sudo ufw enable
```

---

## 2. Установка Docker

### 2.1. Установить Docker

```bash
sudo apt install -y ca-certificates curl gnupg
sudo install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/debian/gpg | sudo gpg --dearmor -o /etc/apt/keyrings/docker.gpg
sudo chmod a+r /etc/apt/keyrings/docker.gpg

echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] \
https://download.docker.com/linux/debian $(. /etc/os-release && echo "$VERSION_CODENAME") stable" | \
sudo tee /etc/apt/sources.list.d/docker.list > /dev/null

sudo apt update
sudo apt install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
```

### 2.2. Добавить deploy в группу docker

```bash
sudo usermod -aG docker deploy
```

Выйти и зайти снова, проверить:
```bash
docker --version
docker compose version
```

---

## 3. Перенос кода на сервер

### 3.1. Создать папку проекта

```bash
sudo mkdir -p /opt/telegram_hb_bot
sudo chown deploy:deploy /opt/telegram_hb_bot
```

### 3.2. Настроить deploy.sh на маке

В файле `.env.deploy` указать IP нового VPS:
```bash
DEPLOY_USER=deploy
DEPLOY_HOST=<IP_ВАШЕГО_VPS>
DEPLOY_PATH=/opt/telegram_hb_bot
```

### 3.3. Деплой с мака

```bash
cd /Users/ruafdac/Developer/telegram_hb_bot
./deploy.sh --no-build
```

Скрипт скопирует код и `.env.prod` на сервер.

---

## 4. Настройка окружения на сервере

### 4.1. Создать `.env` (если не скопирован через deploy.sh)

```bash
ssh deploy@<IP_ВАШЕГО_VPS>
cd /opt/telegram_hb_bot
nano .env
```

Содержимое `.env` для локального PostgreSQL:
```env
# Токен бота от @BotFather
BOT_TOKEN=<BOT_TOKEN>

# Прокси НЕ нужен (VPS в Европе имеет прямой доступ к Telegram API)
TG_PROXY_URL=

# Локальный PostgreSQL (контейнер hb-postgres)
POSTGRES_DSN=postgresql://hb_bot:<POSTGRES_PASSWORD>@postgres:5432/hb_bot
POSTGRES_PASSWORD=<POSTGRES_PASSWORD>
POSTGRES_SSL=disable

# Схему применяем автоматически при старте (локальный PG позволяет DDL)
AUTO_APPLY_SCHEMA=true

# Часовой пояс по умолчанию для новых пользователей
TIMEZONE_DEFAULT=Europe/Moscow

# Монетизация (Telegram Stars)
STARS_PRICE_XTR=799
PREMIUM_PERIOD_DAYS=30
FREE_TIER_CONTACTS_LIMIT=2

# GigaChat — введите ключ от developers.sber.ru (длинная base64-строка)
GIGACHAT_AUTHORIZATION_KEY=
GIGACHAT_MODEL=GigaChat-Pro
GIGACHAT_TIMEOUT_SEC=20
GIGACHAT_MAX_TOKENS=500
GIGACHAT_SCOPE=GIGACHAT_API_PERS
GIGACHAT_REGENERATIONS_LIMIT=3
```

**Важно:** Придумайте сложный `POSTGRES_PASSWORD` (не используйте дефолтный).

---

## 5. Миграция данных из Supabase (если есть данные для переноса)

### 5.1. Экспорт из Supabase

Выполнять **с мака или старого VPS** (где есть доступ к Supabase):

```bash
# Установить клиент PostgreSQL (если не установлен)
# На маке: brew install libpq

# Экспорт данных (таблицы по одной, чтобы избежать конфликта с триггерами)
pg_dump "postgresql://postgres.<PROJECT_REF>:<PASSWORD>-0-eu-west-1.pooler.supabase.com:6543/postgres?sslmode=require" \
  --no-owner --no-acl --data-only \
  -t users -t contacts -t subscriptions -t payments -t greetings_cache \
  -f supabase_data.sql
```

### 5.2. Перенос на новый VPS

```bash
# С мака
scp supabase_data.sql deploy@<IP_ВАШЕГО_VPS>:/opt/telegram_hb_bot/
```

### 5.3. Импорт на новый VPS

```bash
ssh deploy@<IP_ВАШЕГО_VPS>
cd /opt/telegram_hb_bot

# Сначала запустить PostgreSQL (см. раздел 6), затем:
docker exec -i hb-postgres psql -U hb_bot -d hb_bot < supabase_data.sql
```

Если есть ошибки с FK (порядок вставки) — выполнять по таблицам:
```bash
docker exec -i hb-postgres psql -U hb_bot -d hb_bot -c "TRUNCATE users, contacts, subscriptions, payments, greetings_cache CASCADE;"
# затем импорт снова
```

---

## 6. Запуск бота

### 6.1. Сборка и старт

```bash
ssh deploy@<IP_ВАШЕГО_VPS>
cd /opt/telegram_hb_bot

# Запуск бота + локального PostgreSQL (использует .env)
docker compose --profile local --env-file .env up -d --build
```

### 6.2. Проверка логов

```bash
docker compose --profile local logs -f --tail=100 bot
```

**Ожидаемый успешный лог:**
```
[startup] tz_default=Europe/Moscow
[telegram_proxy_disabled]
[db_pool_creating]
[postgres_connecting] auto_apply_schema=True ssl_mode=disable
[postgres_pool_created]
[schema_applied]
[db_connected]
[bot_session_creating]
[scheduler_configured]
[scheduler_started]
[polling_started]
Start polling
Run polling for bot @days_reminder_bot ...
```

### 6.3. Проверка БД

```bash
docker exec -it hb-postgres psql -U hb_bot -d hb_bot -c "\dt"
```

Должны быть таблицы: `users`, `contacts`, `subscriptions`, `payments`, `greetings_cache`.

---

## 7. Автоматические бэкапы БД

### 7.1. Создать скрипт бэкапа

```bash
ssh deploy@<IP_ВАШЕГО_VPS>
sudo mkdir -p /opt/backups
sudo chown deploy:deploy /opt/backups

nano /opt/telegram_hb_bot/backup.sh
```

Содержимое `backup.sh`:
```bash
#!/usr/bin/env bash
# Резервное копирование PostgreSQL. Хранит последние 30 дней.
set -euo pipefail

BACKUP_DIR="/opt/backups"
DATE=$(date +%Y%m%d_%H%M%S)
CONTAINER="hb-postgres"
DB_USER="hb_bot"
DB_NAME="hb_bot"
KEEP_DAYS=30

mkdir -p "$BACKUP_DIR"

echo "[$(date)] Creating backup..."
docker exec "$CONTAINER" pg_dump -U "$DB_USER" "$DB_NAME" | gzip > "$BACKUP_DIR/hb_bot_$DATE.sql.gz"

# Удаление старых бэкапов
find "$BACKUP_DIR" -name "hb_bot_*.sql.gz" -mtime +$KEEP_DAYS -delete
echo "[$(date)] Backup done. Files: $(ls -1 $BACKUP_DIR | wc -l)"
```

Сделать исполняемым:
```bash
chmod +x /opt/telegram_hb_bot/backup.sh
```

### 7.2. Настроить cron

```bash
crontab -e
```

Добавить строку (бэкап каждый день в 03:00):
```
0 3 * * * /opt/telegram_hb_bot/backup.sh >> /opt/backups/backup.log 2>&1
```

### 7.3. Проверить бэкап вручную

```bash
/opt/telegram_hb_bot/backup.sh
ls -la /opt/backups/
```

### 7.4. Восстановление из бэкапа (если потребуется)

```bash
gunzip < /opt/backups/hb_bot_YYYYMMDD_HHMMSS.sql.gz | \
  docker exec -i hb-postgres psql -U hb_bot -d hb_bot
```

---

## 8. Проверка работоспособности

1. Напишите боту в Telegram `/start`.
2. Выберите часовой пояс — бот должен сохранить его и показать главное меню.
3. Добавьте контакт через `/add` — он должен сохраниться.
4. Проверьте `/list` — контакт должен отображаться с inline-кнопкой редактирования.
5. Проверьте логи:
   ```bash
   docker compose --profile local logs --tail=20 bot
   ```

---

## 9. Обновление кода (в будущем)

С мака:
```bash
./deploy.sh
```

Скрипт скопирует код и пересоберёт контейнер.

---

## 10. Полезные команды

| Команда | Описание |
|---|---|
| `docker compose --profile local logs -f bot` | Логи бота (follow) |
| `docker compose --profile local restart bot-local` | Перезапуск бота |
| `docker compose --profile local down` | Остановить всё |
| `docker compose --profile local up -d --build` | Пересобрать и запустить |
| `docker exec -it hb-postgres psql -U hb_bot -d hb_bot` | Войти в psql |
| `docker stats` | Мониторинг ресурсов |
| `/opt/telegram_hb_bot/backup.sh` | Ручной бэкап |
| `df -h` | Свободное место на диске |
| `htop` | Мониторинг процессов (нужно `sudo apt install htop`) |

---

## 11. Диагностика проблем

### Бот не отвечает

1. Проверить, запущены ли контейнеры:
   ```bash
   docker ps
   ```
   Должны быть `hb-bot-local` и `hb-postgres`.

2. Проверить логи:
   ```bash
   docker logs hb-bot-local --tail=50
   ```

3. Проверить доступность Telegram API с VPS:
   ```bash
   curl -m 10 https://api.telegram.org/bot[TOKEN_453015]/getMe
   ```

### БД недоступна

1. Проверить healthcheck:
   ```bash
   docker inspect hb-postgres --format '{{.State.Health.Status}}'
   ```

2. Зайти в psql:
   ```bash
   docker exec -it hb-postgres psql -U hb_bot -d hb_bot -c "SELECT 1;"
   ```

3. Перезапустить PostgreSQL:
   ```bash
   docker compose --profile local restart postgres
   ```

### Мало места на диске

1. Очистить старые образы:
   ```bash
   docker image prune -a -f
   ```

2. Очистить старые бэкапы:
   ```bash
   find /opt/backups -name "hb_bot_*.sql.gz" -mtime +7 -delete
   ```

---

## Чек-лист разворачивания

- [ ] VPS куплен, Debian 12 установлен
- [ ] Пользователь `deploy` создан, SSH-ключ настроен
- [ ] UFW файрвол включен
- [ ] Docker установлен
- [ ] Код скопирован на сервер (`./deploy.sh --no-build`)
- [ ] `.env` настроен (BOT_TOKEN, POSTGRES_PASSWORD, GigaChat-ключ)
- [ ] Контейнеры запущены (`docker compose --profile local up -d --build`)
- [ ] Логи проверены (`polling_started` в логах)
- [ ] Бот отвечает на `/start`
- [ ] Данные мигрированы из Supabase (если нужно)
- [ ] Бэкапы настроены (cron + backup.sh)
- [ ] Ручной бэкап протестирован
