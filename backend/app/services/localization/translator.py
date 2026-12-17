"""Переводчики текста для локализации."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Protocol

from app.agents.card_content.generators import LOCALE_LANGUAGE_NAMES
from app.providers.contracts import ModelProvider


class TextTranslator(Protocol):
    """Переводчик текста; результат проходит проверку сохранения чисел."""

    def translate(self, *, text: str, source_language: str, target_language: str) -> str:
        """Переводит текст на целевой язык."""
        ...


class ProviderTextTranslator:
    """Переводчик поверх `ModelProvider` (структурированный ответ `{"text": ...}`)."""

    def __init__(self, provider: ModelProvider) -> None:
        self._provider = provider

    def translate(self, *, text: str, source_language: str, target_language: str) -> str:
        target_name = LOCALE_LANGUAGE_NAMES.get(target_language, target_language)
        raw = self._provider.generate_structured(
            prompt=(
                f"Переведи текст с {source_language} на {target_name} точно, "
                "не добавляя и не меняя числа и характеристики. "
                "Названия брендов, моделей/артикулов, кодов и устоявшиеся термины, которые должны "
                "оставаться на английском или языке оригинала, не переводи. "
                'Верни JSON-объект вида {"text": "<перевод>"}.'
            ),
            schema_name="TranslationResult",
            payload={"text": text, "source_language": source_language, "target_language": target_language},
        )
        translated = raw.get("text")
        if not isinstance(translated, str):
            raise ValueError("Некорректный ответ переводчика")
        return translated

    def translate_batch(
        self,
        *,
        items: Mapping[str, str],
        target_language: str,
        source_languages: Mapping[str, str] | None = None,
    ) -> dict[str, str]:
        """Переводит словарь текстовых полей на целевой язык за один запрос к модели."""
        if not items:
            return {}
        target_name = LOCALE_LANGUAGE_NAMES.get(target_language, target_language)
        payload: dict[str, object] = {"items": dict(items), "target_language": target_language}
        if source_languages:
            # Язык исходного значения помогает модели не вернуть текст без перевода
            # (например, русское описание, ошибочно записанное в en-локаль).
            payload["source_languages"] = {
                key: LOCALE_LANGUAGE_NAMES.get(lang, lang) for key, lang in source_languages.items()
            }
        raw = self._provider.generate_structured(
            prompt=(
                f"Переведи все значения словаря items на {target_name} точно, "
                "не добавляя и не меняя ключи, числа и характеристики. "
                "Если в source_languages указан язык значения, переводи именно с него; "
                "если значение уже на целевом языке, верни его без изменений. "
                "Названия брендов, моделей/артикулов, кодов и устоявшиеся термины, которые должны "
                "оставаться на английском или языке оригинала, не переводи. "
                'Верни JSON-объект вида {"items": {"<key>": "<перевод>", ...}}.'
            ),
            schema_name="BatchTranslationResult",
            payload=payload,
        )
        translated_items = raw.get("items")
        if not isinstance(translated_items, Mapping):
            raise ValueError("Некорректный ответ пакетного переводчика")
        return {str(k): str(v) for k, v in translated_items.items() if isinstance(v, str)}
