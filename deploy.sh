#!/usr/bin/env bash
# deploy.sh — деплой кода на VPS через rsync/scp + пересборка контейнера.
#
# Использование:
#   ./deploy.sh                          # с дефолтами из .env.deploy
#   ./deploy.sh root@1.2.3.4             # на указанный сервер
#   ./deploy.sh root@1.2.3.4 /opt/app    # сервер + путь
#   ./deploy.sh --no-env                 # НЕ копировать .env (только код)
#   ./deploy.sh --no-build               # только скопировать, без пересборки
#   ./deploy.sh -h|--help                # эта справка
#
# Конвенция имён:
#   Локально на маке:  .env.prod   (секреты продакшена)
#                      .env.deploy (адрес сервера: DEPLOY_USER/HOST/PATH)
#   На сервере:        .env        (docker-compose ссылается на env_file: .env)
#
# Скрипт копирует локальный .env.prod → серверный .env.
#
# .env.deploy и .env.prod не коммитятся (.gitignore).

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# --- Чтение конфига (.env.deploy: DEPLOY_USER/HOST/PATH) ---
if [[ -f .env.deploy ]]; then
    # shellcheck disable=SC1091
    source .env.deploy
fi

# --- Парсинг флагов ---
COPY_ENV=true
DO_BUILD=true
SHOW_HELP=false
PASSTHROUGH_ARGS=()
for arg in "$@"; do
    case "$arg" in
        --no-env)    COPY_ENV=false ;;
        --no-build)  DO_BUILD=false ;;
        -h|--help)   SHOW_HELP=true ;;
        *)           PASSTHROUGH_ARGS+=("$arg") ;;
    esac
done
set -- "${PASSTHROUGH_ARGS[@]:-}"

if $SHOW_HELP; then
    # Выводим шапку скрипта (комментарии до строки 'set -euo'), пропуская shebang
    awk 'NR==1{next} /^set -euo/{exit} /^#/{sub(/^# ?/,""); print}' "$0"
    exit 0
fi

REMOTE="${1:-${DEPLOY_USER:-root}@${DEPLOY_HOST:-}}"
REMOTE_PATH="${2:-${DEPLOY_PATH:-/opt/telegram_hb_bot}}"

if [[ -z "${DEPLOY_HOST:-}" && -z "${1:-}" ]]; then
    echo "❌ Не указан сервер. Пример:"
    echo "   ./deploy.sh root@45.143.1.2.3"
    echo "   или создайте .env.deploy с DEPLOY_HOST=..."
    exit 1
fi

# Если host не вычислен — выйдем с понятной ошибкой
if [[ -z "${REMOTE#*@}" ]]; then
    echo "❌ Не удалось определить host (REMOTE='$REMOTE')."
    exit 1
fi

echo "🚀 Деплой на $REMOTE:$REMOTE_PATH"
echo "   копировать .env: $COPY_ENV"
echo "   пересобирать контейнер: $DO_BUILD"
echo ""

# --- SSH: пробуем ключ, иначе пароль через sshpass ---
SSH_OPTS=(-o BatchMode=yes -o ConnectTimeout=10)
if ssh "${SSH_OPTS[@]}" "$REMOTE" "true" 2>/dev/null; then
    SSH_BASE=(ssh "${SSH_OPTS[@]}")
    RSYNC_RSH="ssh ${SSH_OPTS[*]}"
    SCP_BASE=(scp "${SSH_OPTS[@]}")
    echo "🔐 Подключение по SSH-ключу (без пароля)."
else
    if ! command -v sshpass &>/dev/null; then
        echo "❌ Не могу подключиться по SSH-ключу, а sshpass не установлен."
        echo ""
        echo "Два варианта:"
        echo "  1) Настроить SSH-ключ (один раз):"
        echo "       ssh-copy-id $REMOTE"
        echo "  2) Поставить sshpass (пароль будет вводиться каждый раз):"
        echo "       brew install hudochenkov/sshpass/sshpass"
        exit 1
    fi
    echo "🔐 SSH-ключ не настроен — запрошу пароль (sshpass)."
    read -s -p "Пароль для $REMOTE: " SSHPASS_VAR
    echo
    export SSHPASS="$SSHPASS_VAR"
    SSH_BASE=(sshpass -e ssh -o ConnectTimeout=10)
    RSYNC_RSH="sshpass -e ssh -o ConnectTimeout=10"
    SCP_BASE=(sshpass -e scp -o ConnectTimeout=10)
fi
echo ""

# --- Проверка существования папки проекта на сервере ---
echo "📡 Проверка связи..."
if ! "${SSH_BASE[@]}" "$REMOTE" "test -d '$REMOTE_PATH'"; then
    echo "❌ Папка $REMOTE_PATH не существует на сервере."
    echo "   Создайте её и инициализируйте проект вручную."
    exit 1
fi
echo "   OK"
echo ""

# --- Что копируем (КОД И КОНФИГИ, без секретов) ---
COPY_TARGETS=(
    "bot/"
    "templates/"
    "data/"
    "requirements.txt"
    "pyproject.toml"
    "Dockerfile"
    "docker-compose.yml"
    "docker-compose.prod.yml"
    "Makefile"
)

for t in "${COPY_TARGETS[@]}"; do
    if [[ ! -e "$t" ]]; then
        echo "⚠️  Пропускаю (нет локально): $t"
    fi
done

# --- Выбор метода копирования ---
# macOS по умолчанию поставляет openrsync (/usr/bin/rsync), который глючит
# с --delete и рекурсивным копированием папок. Если это openrsync — лучше scp.
# Полноценный GNU rsync ставится через: brew install rsync
USE_RSYNC=false
if command -v rsync &>/dev/null; then
    RSYNC_VERSION="$(rsync --version 2>/dev/null | head -1)"
    if echo "$RSYNC_VERSION" | grep -qi "openrsync"; then
        echo "⚠️  Найден openrsync (macOS) — он нестабилен, переключаюсь на scp."
        echo "   Для быстрого rsync: brew install rsync"
        USE_RSYNC=false
    elif "${SSH_BASE[@]}" "$REMOTE" "command -v rsync" &>/dev/null; then
        USE_RSYNC=true
    else
        echo "⚠️  rsync есть локально, но отсутствует на сервере — будет scp."
    fi
fi

# --- Копирование кода ---
# --delete разрешён ТОЛЬКО для bot/ (чистим удалённые .py файлы).
# Для data/templates — без --delete (не сносить сертификаты/шаблоты на сервере).
if $USE_RSYNC; then
    echo "📦 Синхронизация через rsync..."
    for t in "${COPY_TARGETS[@]}"; do
        [[ -e "$t" ]] || continue
        delete_flag=""
        if [[ "$t" == "bot/" ]]; then
            delete_flag="--delete --delete-after"
        fi
        echo "   → $t"
        rsync -az $delete_flag \
            --exclude='__pycache__/' \
            --exclude='*.pyc' \
            --exclude='.mypy_cache/' \
            --exclude='.pytest_cache/' \
            --exclude='.ruff_cache/' \
            -e "$RSYNC_RSH" \
            "$t" "$REMOTE:$REMOTE_PATH/"
    done
else
    echo "📦 Копирование через scp..."
    for t in "${COPY_TARGETS[@]}"; do
        [[ -e "$t" ]] || continue
        echo "   → $t"
        "${SCP_BASE[@]}" -r "$t" "$REMOTE:$REMOTE_PATH/"
    done
fi
echo "   код синхронизирован."
echo ""

# --- Проверка критичных путей (Dockerfile упадёт если их нет) ---
echo "🔍 Проверка критичных путей на сервере..."
CRITICAL_PATHS=("bot/" "templates/" "requirements.txt" "Dockerfile" "docker-compose.prod.yml")
MISSING_ON_SERVER=()
for p in "${CRITICAL_PATHS[@]}"; do
    if ! "${SSH_BASE[@]}" "$REMOTE" "test -e '$REMOTE_PATH/$p'"; then
        MISSING_ON_SERVER+=("$p")
    fi
done
if [[ ${#MISSING_ON_SERVER[@]} -gt 0 ]]; then
    echo "❌ На сервере отсутствуют критичные пути (копирование не удалось):"
    for p in "${MISSING_ON_SERVER[@]}"; do
        echo "   - $p"
    done
    exit 1
fi
echo "   OK — все критичные файлы на месте."
echo ""

# --- Деплой .env: локальный .env.prod → серверный .env ---
if $COPY_ENV; then
    if [[ -f .env.prod ]]; then
        echo "🔐 Копирую локальный .env.prod → серверный .env..."
        "${SCP_BASE[@]}" .env.prod "$REMOTE:$REMOTE_PATH/.env"
        echo "   OK"
    else
        echo "⚠️  Нет локального .env.prod — .env на сервере НЕ обновляется."
        echo "   Создайте .env.prod локально, чтобы обновлять секреты автоматически."
    fi
    echo ""
fi

# --- Сборка и перезапуск на сервере ---
if $DO_BUILD; then
    echo "🔨 Пересборка и перезапуск контейнера на сервере..."
    "${SSH_BASE[@]}" "$REMOTE" bash -s <<EOF
set -euo pipefail
cd "$REMOTE_PATH"
docker compose -f docker-compose.prod.yml down
docker compose -f docker-compose.prod.yml build --no-cache
docker compose -f docker-compose.prod.yml up -d
echo ""
echo "📋 Последние 30 строк логов:"
docker compose -f docker-compose.prod.yml logs --tail=30 bot
EOF
    echo ""
    echo "✅ Деплой завершён."
    echo "   Логи в реальном времени:"
    echo "   ssh $REMOTE 'cd $REMOTE_PATH && docker compose -f docker-compose.prod.yml logs -f --tail=50'"
else
    echo "✅ Код скопирован (без пересборки)."
fi
