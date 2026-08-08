"""Тесты GreetingService: стратегия кэш → LLM → fallback + лимит регенераций."""

from __future__ import annotations

from datetime import UTC, date, datetime
from unittest.mock import AsyncMock, MagicMock

from bot.db.repo import ContactDTO, GreetingCacheDTO
from bot.greetings.service import GreetingService

TODAY = date(2024, 6, 15)


def _contact(cid: int = 1) -> ContactDTO:
    from datetime import datetime

    return ContactDTO(
        id=cid,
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


def _make_service(
    cache_return: GreetingCacheDTO | None = None,
    llm_return: str | None = None,
    use_llm: bool = True,
    regenerations_limit: int = 3,
) -> tuple[GreetingService, AsyncMock, AsyncMock]:
    """Создаёт сервис с моками кэша и LLM.

    Args:
        use_llm: Если True — LLM активен (даже если возвращает None = «ошибка»).
                 Если False — LLM полностью отключён.
    """
    cache_repo = AsyncMock()
    cache_repo.get = AsyncMock(return_value=cache_return)
    cache_repo.save = AsyncMock(return_value=None)
    cache_repo.invalidate = AsyncMock(return_value=None)
    cache_repo.increment_regenerations = AsyncMock(return_value=1)

    llm = AsyncMock()
    llm.generate = AsyncMock(return_value=llm_return)

    template = MagicMock()
    template.generate = MagicMock(return_value="Шаблонное поздравление для {name}")

    service = GreetingService.__new__(GreetingService)
    service._cache = cache_repo  # type: ignore[attr-defined]
    service._llm = llm if use_llm else None  # type: ignore[attr-defined]
    service._templates = template  # type: ignore[attr-defined]
    service._regenerations_limit = regenerations_limit  # type: ignore[attr-defined]
    import asyncio

    service._regenerate_lock = asyncio.Lock()  # type: ignore[attr-defined]

    return service, cache_repo, llm


class TestGreetingServiceGet:
    async def test_cache_hit_returns_cached(self) -> None:
        cached = GreetingCacheDTO(
            contact_id=1,
            for_date=TODAY,
            source="llm",
            text="Кэшированное поздравление",
            regenerations=0,
            created_at=datetime.now(UTC),
        )
        service, cache_repo, llm = _make_service(cache_return=cached, llm_return=None)

        result = await service.get(_contact(), TODAY)

        assert result == "Кэшированное поздравление"
        cache_repo.get.assert_called_once()
        llm.generate.assert_not_called()

    async def test_cache_miss_llm_success(self) -> None:
        service, cache_repo, llm = _make_service(
            cache_return=None,
            llm_return="LLM поздравление!",
        )

        result = await service.get(_contact(), TODAY)

        assert result == "LLM поздравление!"
        llm.generate.assert_called_once()
        cache_repo.save.assert_called_once_with(1, TODAY, "llm", "LLM поздравление!")

    async def test_cache_miss_llm_error_fallback_to_template(self) -> None:
        service, cache_repo, llm = _make_service(
            cache_return=None,
            llm_return=None,  # LLM «вернул» None = ошибка
            use_llm=True,     # но LLM активен
        )

        result = await service.get(_contact(), TODAY)

        assert "Шаблонное" in result
        llm.generate.assert_called_once()
        cache_repo.save.assert_called_once()
        # Должен сохранить с source='template'
        saved_args = cache_repo.save.call_args
        assert saved_args.args[2] == "template"

    async def test_no_llm_uses_template(self) -> None:
        service, cache_repo, llm = _make_service(
            cache_return=None,
            llm_return=None,
            use_llm=False,  # LLM полностью отключён
        )

        result = await service.get(_contact(), TODAY)

        assert "Шаблонное" in result
        cache_repo.save.assert_called_once()


class TestGreetingServiceRegenerate:
    async def test_regenerate_success(self) -> None:
        cached = GreetingCacheDTO(
            contact_id=1,
            for_date=TODAY,
            source="llm",
            text="Старый текст",
            regenerations=1,
            created_at=datetime.now(UTC),
        )
        service, cache_repo, llm = _make_service(
            cache_return=cached,
            llm_return="Новый LLM текст!",
        )

        result = await service.regenerate(_contact(), TODAY)

        assert result == "Новый LLM текст!"
        cache_repo.invalidate.assert_called_once_with(1, TODAY)
        cache_repo.increment_regenerations.assert_called_once_with(1, TODAY)

    async def test_regenerate_limit_reached(self) -> None:
        cached = GreetingCacheDTO(
            contact_id=1,
            for_date=TODAY,
            source="llm",
            text="Текст",
            regenerations=3,  # лимит исчерпан
            created_at=datetime.now(UTC),
        )
        service, cache_repo, llm = _make_service(
            cache_return=cached,
            llm_return="Не должно вызваться",
            regenerations_limit=3,
        )

        result = await service.regenerate(_contact(), TODAY)

        assert result is None  # лимит достигнут
        llm.generate.assert_not_called()

    async def test_can_regenerate_true_when_below_limit(self) -> None:
        cached = GreetingCacheDTO(
            contact_id=1,
            for_date=TODAY,
            source="llm",
            text="Текст",
            regenerations=2,
            created_at=datetime.now(UTC),
        )
        service, _, _ = _make_service(cache_return=cached, regenerations_limit=3)
        assert await service.can_regenerate(1, TODAY) is True

    async def test_can_regenerate_false_at_limit(self) -> None:
        cached = GreetingCacheDTO(
            contact_id=1,
            for_date=TODAY,
            source="llm",
            text="Текст",
            regenerations=3,
            created_at=datetime.now(UTC),
        )
        service, _, _ = _make_service(cache_return=cached, regenerations_limit=3)
        assert await service.can_regenerate(1, TODAY) is False

    async def test_can_regenerate_true_when_no_cache(self) -> None:
        service, _, _ = _make_service(cache_return=None, regenerations_limit=3)
        assert await service.can_regenerate(1, TODAY) is True


class TestLLMAvailability:
    def test_is_llm_available_true(self) -> None:
        service, _, _ = _make_service(llm_return="text")
        assert service.is_llm_available is True

    def test_is_llm_available_false(self) -> None:
        service, _, _ = _make_service(llm_return=None, use_llm=False)
        assert service.is_llm_available is False
