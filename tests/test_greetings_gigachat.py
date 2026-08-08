"""Тесты GigaChatGreeter: парсинг ответа, обработка ошибок, fallback.

Использует respx для мокирования HTTP-вызовов к GigaChat API.
Не делает реальных сетевых запросов.
"""

from __future__ import annotations

from datetime import date

import httpx
import respx

from bot.config import Settings
from bot.db.repo import ContactDTO
from bot.greetings.gigachat import GigaChatGreeter, _build_user_prompt, _extract_text

TODAY = date(2024, 6, 15)
_CHAT_URL = "https://gigachat.devices.sberbank.ru/api/v1/chat/completions"
_OAUTH_URL = "https://ngw.devices.sberbank.ru:9443/api/v2/oauth"


def _contact() -> ContactDTO:
    from datetime import datetime

    return ContactDTO(
        id=1,
        user_id=111,
        name="Иван",
        birth_md="06-15",
        birth_year=1990,
        relation="брат",
        relation_group="family",
        hobbies="футбол",
        occupation="инженер",
        created_at=datetime(2024, 1, 1),
    )


def _make_settings() -> Settings:
    """Создаёт тестовые настройки (минимально валидные)."""
    import os

    os.environ.setdefault("BOT_TOKEN", "[TOKEN_326031]")
    os.environ.setdefault("POSTGRES_DSN", "[SECRET_976138]")
    return Settings(  # type: ignore[call-arg]
        bot_token="[TOKEN_326031]",
        postgres_dsn="[SECRET_976138]",
        gigachat_authorization_key="test_auth_key",
        gigachat_model="GigaChat-Pro",
    )


class TestExtractText:
    def test_valid_response(self) -> None:
        data = {
            "choices": [
                {"message": {"role": "assistant", "content": "Поздравляю с днём рождения!"}}
            ]
        }
        assert _extract_text(data) == "Поздравляю с днём рождения!"

    def test_empty_choices(self) -> None:
        assert _extract_text({"choices": []}) is None

    def test_missing_message(self) -> None:
        assert _extract_text({"choices": [{}]}) is None

    def test_none_content(self) -> None:
        data = {"choices": [{"message": {"content": None}}]}
        assert _extract_text(data) is None

    def test_invalid_type(self) -> None:
        assert _extract_text("not a dict") is None  # type: ignore[arg-type]


class TestBuildUserPrompt:
    def test_includes_name(self) -> None:
        prompt = _build_user_prompt(_contact(), TODAY)
        assert "Иван" in prompt

    def test_includes_relation(self) -> None:
        prompt = _build_user_prompt(_contact(), TODAY)
        assert "брат" in prompt
        assert "family" in prompt

    def test_includes_hobbies(self) -> None:
        prompt = _build_user_prompt(_contact(), TODAY)
        assert "футбол" in prompt

    def test_includes_age(self) -> None:
        # 1990 → 2024 = 34 года
        prompt = _build_user_prompt(_contact(), TODAY)
        assert "34" in prompt

    def test_no_year_shows_ne_ukazan(self) -> None:
        from datetime import datetime

        c = ContactDTO(
            id=2,
            user_id=111,
            name="Тест",
            birth_md="06-15",
            birth_year=None,
            relation=None,
            relation_group=None,
            hobbies=None,
            occupation=None,
            created_at=datetime(2024, 1, 1),
        )
        prompt = _build_user_prompt(c, TODAY)
        assert "не указан" in prompt
        assert "не указаны" in prompt

    def test_user_notes_appended_to_prompt(self) -> None:
        prompt = _build_user_prompt(_contact(), TODAY, user_notes="короче и без работы")
        assert "короче и без работы" in prompt
        assert "Пожелания к поздравлению" in prompt

    def test_empty_user_notes_not_appended(self) -> None:
        prompt = _build_user_prompt(_contact(), TODAY, user_notes="   ")
        assert "Пожелания к поздравлению" not in prompt

    def test_none_user_notes_not_appended(self) -> None:
        prompt = _build_user_prompt(_contact(), TODAY, user_notes=None)
        assert "Пожелания к поздравлению" not in prompt


class TestGigaChatGreeterGenerate:
    @respx.mock
    async def test_successful_generation(self) -> None:
        # Мокаем OAuth-токен
        respx.post(_OAUTH_URL).mock(
            return_value=httpx.Response(
                200,
                json={"access_token": "test_iam_token", "expires_in": 1800},
            )
        )
        # Мокаем chat completions
        long_text = "Дорогой Иван! От всей души поздравляю с днём рождения! " * 3
        respx.post(_CHAT_URL).mock(
            return_value=httpx.Response(
                200,
                json={"choices": [{"message": {"role": "assistant", "content": long_text}}]},
            )
        )

        greeter = GigaChatGreeter(_make_settings())
        result = await greeter.generate(_contact(), TODAY)

        assert result is not None
        assert "Иван" in result
        assert len(result) >= 50

    @respx.mock
    async def test_short_response_returns_none(self) -> None:
        respx.post(_OAUTH_URL).mock(
            return_value=httpx.Response(
                200,
                json={"access_token": "test_token", "expires_in": 1800},
            )
        )
        respx.post(_CHAT_URL).mock(
            return_value=httpx.Response(
                200,
                json={"choices": [{"message": {"content": "С ДР!"}}]},
            )
        )

        greeter = GigaChatGreeter(_make_settings())
        result = await greeter.generate(_contact(), TODAY)
        assert result is None  # слишком коротко

    @respx.mock
    async def test_http_500_returns_none(self) -> None:
        respx.post(_OAUTH_URL).mock(
            return_value=httpx.Response(
                200,
                json={"access_token": "test_token", "expires_in": 1800},
            )
        )
        respx.post(_CHAT_URL).mock(return_value=httpx.Response(500, text="Server error"))

        greeter = GigaChatGreeter(_make_settings())
        result = await greeter.generate(_contact(), TODAY)
        assert result is None

    @respx.mock
    async def test_timeout_returns_none(self) -> None:
        respx.post(_OAUTH_URL).mock(
            return_value=httpx.Response(
                200,
                json={"access_token": "test_token", "expires_in": 1800},
            )
        )
        respx.post(_CHAT_URL).mock(side_effect=httpx.TimeoutException("timed out"))

        greeter = GigaChatGreeter(_make_settings())
        result = await greeter.generate(_contact(), TODAY)
        assert result is None

    @respx.mock
    async def test_no_oauth_token_returns_none(self) -> None:
        # OAuth-эндпоинт недоступен
        respx.post(_OAUTH_URL).mock(return_value=httpx.Response(500))

        greeter = GigaChatGreeter(_make_settings())
        result = await greeter.generate(_contact(), TODAY)
        assert result is None

    @respx.mock
    async def test_oauth_uses_basic_authorization_header(self) -> None:
        """Regression: Sber OAuth требует Basic, не Bearer.

        Ошибка `Can't decode 'Authorization' header` возникала из-за Bearer.
        """
        oauth_route = respx.post(_OAUTH_URL).mock(
            return_value=httpx.Response(
                200,
                json={"access_token": "test_token", "expires_in": 1800},
            )
        )
        respx.post(_CHAT_URL).mock(
            return_value=httpx.Response(
                200,
                json={"choices": [{"message": {"content": "Дорогой Иван! Поздравляю!"}}]},
            )
        )

        greeter = GigaChatGreeter(_make_settings())
        await greeter.generate(_contact(), TODAY)

        auth_header = oauth_route.calls.last.request.headers.get("Authorization", "")
        assert auth_header.startswith("Basic "), (
            f"Expected Basic auth header, got: {auth_header!r}"
        )
