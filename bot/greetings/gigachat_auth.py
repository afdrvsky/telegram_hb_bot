"""Авторизация GigaChat с автообновлением Access Token.

Использует Authorization Key (ключ авторизации из developers.sber.ru),
который передаётся в запросе на получение Access Token.
Access Token живёт 30 минут — этот класс кэширует его и обновляет при истечении.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from typing import Any

import httpx
import structlog

from bot.config import Settings

_log = structlog.get_logger(__name__)

_OAUTH_URL = "https://ngw.devices.sberbank.ru:9443/api/v2/oauth"

# Запас: обновляем за 5 минут до истечения
_TOKEN_REFRESH_MARGIN_SEC = 300


class GigaChatAuth:
    """Управляет Access Token GigaChat с автообновлением."""

    def __init__(self, settings: Settings) -> None:
        self._auth_key = settings.gigachat_authorization_key
        self._scope = settings.gigachat_scope
        self._timeout = settings.gigachat_timeout_sec

        self._token: str | None = None
        self._expires_at: float = 0.0
        self._lock = asyncio.Lock()

    async def get_token(self) -> str | None:
        """Возвращает актуальный Access Token, при необходимости обновляет."""
        if self._token and time.monotonic() < self._expires_at:
            return self._token

        async with self._lock:
            if self._token and time.monotonic() < self._expires_at:
                return self._token
            await self._refresh()
            return self._token

    async def invalidate(self) -> None:
        """Сбрасывает токен (например, при получении 401)."""
        async with self._lock:
            self._token = None
            self._expires_at = 0.0

    async def _refresh(self) -> None:
        """Запрашивает новый Access Token у Сбера."""
        headers = {
            "Authorization": f"Basic {self._auth_key}",
            "RqUID": str(uuid.uuid4()),
            "Content-Type": "application/x-www-form-urlencoded",
        }
        data = {"scope": self._scope}

        ssl_ctx = _build_gigachat_ssl_context()

        try:
            async with httpx.AsyncClient(timeout=self._timeout, verify=ssl_ctx) as client:
                resp = await client.post(_OAUTH_URL, headers=headers, data=data)

                if resp.status_code != 200:
                    _log.warning(
                        "gigachat_oauth_http_error",
                        status=resp.status_code,
                        body=resp.text[:500],
                    )
                    self._token = None
                    self._expires_at = 0.0
                    return

                payload: dict[str, Any] = resp.json()

            self._token = payload.get("access_token")
            expires_in = int(payload.get("expires_in", 1800))
            self._expires_at = time.monotonic() + expires_in - _TOKEN_REFRESH_MARGIN_SEC

            _log.info(
                "gigachat_token_refreshed",
                expires_in=expires_in,
                has_token=bool(self._token),
            )
        except Exception as e:
            _log.warning("gigachat_token_refresh_failed", error=str(e), error_type=type(e).__name__)
            self._token = None
            self._expires_at = 0.0


def _build_gigachat_ssl_context() -> Any:
    """Создаёт SSL-контекст для GigaChat (с сертификатом Минцифры РФ).

    Без сертификата Минцифры SSL-рукопожатие с gigachat.devices.sberbank.ru
    падает с CERTIFICATE_VERIFY_FAILED.
    """
    import ssl

    from bot.config import PROJECT_ROOT

    ca_path = PROJECT_ROOT / "data" / "russian_trusted_root_ca.cer"

    ctx = ssl.create_default_context()
    if ca_path.exists():
        ctx.load_verify_locations(cafile=str(ca_path))
        _log.info("gigachat_ssl_ca_loaded", path=str(ca_path))
    else:
        _log.warning("gigachat_ssl_ca_missing", expected_path=str(ca_path))
    return ctx
