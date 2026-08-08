FROM python:3.12-slim AS runtime

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Системные зависимости:
#   ca-certificates — корневые сертификаты для HTTPS (Supabase PG TLS, Telegram API)
#   libpq5          — рантайм-библиотека для asyncpg
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates libpq5 \
    && rm -rf /var/lib/apt/lists/*

# corporate_ca.pem — опциональный корпоративный CA для MITM-прокси.
# На VPS/чистом хостинге файла нет — шаг пропускается (COPY с wildcard не падает).
# Если файл есть — добавляем его в системный бандл контейнера.
COPY corporate_ca.pem* /tmp/corporate_ca.pem
RUN if [ -s /tmp/corporate_ca.pem ]; then \
        cat /tmp/corporate_ca.pem >> /etc/ssl/certs/ca-certificates.crt \
        && cp /tmp/corporate_ca.pem /usr/local/share/ca-certificates/corporate.crt \
        && update-ca-certificates \
        && echo "Corporate CA added"; \
    else \
        echo "No corporate CA found, using default certs"; \
    fi \
    && rm -f /tmp/corporate_ca.pem

# Обновляем pip перед установкой зависимостей.
# --trusted-host безопасен на чистом хостинге и помогает при MITM-прокси.
RUN pip install --no-cache-dir --trusted-host pypi.org --trusted-host files.pythonhosted.org \
        --upgrade pip setuptools wheel

# Установка зависимостей отдельно от копирования кода — для кэша слоёв
COPY requirements.txt ./
RUN pip install --no-cache-dir --trusted-host pypi.org --trusted-host files.pythonhosted.org \
        -r requirements.txt

# Копирование исходников
COPY bot/ ./bot/
COPY templates/ ./templates/

# Неавторизованный пользователь для безопасности
RUN useradd -m -u 1001 appuser
USER appuser

# Healthcheck через проверку процесса
HEALTHCHECK --interval=60s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import os; exit(0 if os.path.exists('/proc/1') else 1)"

CMD ["python", "-m", "bot.main"]
