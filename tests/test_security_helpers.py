"""Тесты хелперов безопасности: esc() и sanitize_text().

Покрывает:
    - экранирование HTML (защита от инъекций в сообщения);
    - ограничение длины свободного ввода (защита от хранилищного DoS).
"""

from __future__ import annotations

from bot.handlers.shared import esc, sanitize_text


class TestEsc:
    def test_escapes_html_tags(self) -> None:
        assert esc("<b>foo</b>") == "&lt;b&gt;foo&lt;/b&gt;"

    def test_escapes_ampersand(self) -> None:
        assert esc("a & b") == "a &amp; b"

    def test_escapes_quotes(self) -> None:
        assert esc('"foo"') == "&quot;foo&quot;"
        assert esc("a'b") == "a&#x27;b"

    def test_none_returns_empty(self) -> None:
        assert esc(None) == ""

    def test_empty_string_returns_empty(self) -> None:
        assert esc("") == ""

    def test_link_injection_neutralized(self) -> None:
        # Пользователь пытается вставить кликабельную ссылку-обманку
        malicious = '<a href="http://evil">Бесплатный Premium</a>'
        escaped = esc(malicious)
        assert "<a href" not in escaped
        assert "&lt;a href" in escaped

    def test_plain_text_unchanged(self) -> None:
        assert esc("Иван Иванов") == "Иван Иванов"


class TestSanitizeText:
    def test_strips_whitespace(self) -> None:
        assert sanitize_text("  hello  ") == "hello"

    def test_none_returns_none(self) -> None:
        assert sanitize_text(None) is None

    def test_empty_returns_none(self) -> None:
        assert sanitize_text("") is None
        assert sanitize_text("   ") is None

    def test_truncates_long_text(self) -> None:
        long_text = "x" * 300
        result = sanitize_text(long_text, max_length=100)
        assert len(result) == 100
        assert result == "x" * 100

    def test_keeps_text_under_limit(self) -> None:
        assert sanitize_text("коротко", max_length=100) == "коротко"

    def test_custom_max_length(self) -> None:
        assert len(sanitize_text("a" * 50, max_length=10)) == 10

    def test_preserves_unicode(self) -> None:
        assert sanitize_text("Привет, мир!", max_length=100) == "Привет, мир!"
