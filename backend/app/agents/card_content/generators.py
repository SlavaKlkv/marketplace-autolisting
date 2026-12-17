from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from app.agents.card_content.constants import (
    ATTRIBUTE_KEYS,
    BULLET_KEYS,
    DEFAULT_FACT_ORIGIN,
    FACT_LABELS,
    GENERATED_TEXT_FIELDS,
    ORIGIN_DETERMINISTIC,
    ORIGIN_GENERATED,
)
from app.domain.card_fingerprint import to_jsonable
from app.providers.contracts import ModelProvider
from app.services.content_profile import ContentProfileContract

LOCALE_LANGUAGE_NAMES: dict[str, str] = {
    "ru": "русском языке (ru)",
    "en": "английском языке (en)",
    "zh-CN": "упрощённом китайском языке (zh-CN)",
}


_VERBATIM_FACT_BY_FIELD: dict[str, str] = {
    "title": "title",
    "description": "description",
    "short_description": "short_description",
    "bullets": "bullets",
}


def _same_fact_value(value: Any, fact: Any) -> bool:
    """Сравнивает значение поля с фактом: строки — без краевых пробелов."""
    if isinstance(value, str) and isinstance(fact, str):
        return value.strip() == fact.strip()
    return value == fact


def template_field_origin(field: str, value: Any, facts: Mapping[str, Any]) -> str:
    """Происхождение текста, собранного без модели: дословный факт или правило шаблона."""
    fact_key = _VERBATIM_FACT_BY_FIELD.get(field)
    if fact_key is not None and fact_key in facts and _same_fact_value(value, facts[fact_key]):
        return DEFAULT_FACT_ORIGIN
    return ORIGIN_DETERMINISTIC


def reconcile_generated_text_origins(
    origins: Mapping[str, str],
    *,
    fields: Mapping[str, Any],
    facts: Mapping[str, Any],
    profile: ContentProfileContract,
    locale: str = "ru",
) -> dict[str, str]:
    """Заменяет `GENERATED` на источник шаблона, если сохранённый текст совпадает со сборкой без модели."""
    updated = dict(origins)
    pending = [name for name in GENERATED_TEXT_FIELDS if name in fields and updated.get(name) == ORIGIN_GENERATED]
    if not pending or not isinstance(facts, Mapping):
        return updated
    cleaned = clean_facts(facts)
    rendered = DeterministicCardGenerator().generate(
        facts=cleaned,
        fields=pending,
        profile=profile,
        locale=locale,
    )
    for name in pending:
        if name not in rendered or rendered[name] != fields[name]:
            continue
        updated[name] = template_field_origin(name, fields[name], cleaned)
    return updated


def clean_facts(facts: Mapping[str, Any]) -> dict[str, Any]:
    """JSON-совместимые факты без пустых значений."""
    cleaned: dict[str, Any] = {}
    for key, value in facts.items():
        normalized = to_jsonable(value)
        if normalized is None or (isinstance(normalized, str) and not normalized.strip()):
            continue
        cleaned[str(key)] = normalized.strip() if isinstance(normalized, str) else normalized
    return cleaned


def truncate(text: str, limit: int) -> str:
    """Обрезка по границе слова до `limit` символов."""
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0].rstrip(" ,;:.-")
    return cut or text[:limit]


def label(key: str, locale: str) -> str:
    """Локализованная подпись факта (при неизвестной локали — русская, затем ключ)."""
    labels = FACT_LABELS.get(key, {})
    return labels.get(locale) or labels.get("ru") or key


_NON_ATTRIBUTE_FACT_KEYS: frozenset[str] = frozenset(
    {
        "title",
        "description",
        "source_context",
        "ambiguities",
        "price",
        "currency",
        "sku",
        "source_product_code",
        "model_code",
        "gtin",
        "category",
        "language",
        "sheet_role_hint",
    }
)


def _is_card_attribute_key(key: str) -> bool:
    """Отсекает служебные ключи пайплайна (`_sheet_role` и т.п.) от атрибутов карточки."""
    return not key.startswith("_") and key not in _NON_ATTRIBUTE_FACT_KEYS


def attributes_from_facts(facts: Mapping[str, Any]) -> dict[str, str]:
    """Атрибуты карточки берутся из подтверждённых фактов дословно, включая произвольные поля."""
    result: dict[str, str] = {}
    for key in ATTRIBUTE_KEYS:
        if key in facts and str(facts[key]).strip():
            result[key] = str(facts[key])
    for key, value in facts.items():
        if key in result or not _is_card_attribute_key(key) or value is None:
            continue
        text = str(value).strip()
        if text:
            result[key] = text
    return result


class DeterministicCardGenerator:
    """Шаблонный генератор без LLM: собирает текст из фактов, сохраняя их значения дословно."""

    @staticmethod
    def _compose_title(facts: Mapping[str, Any], used: list[str]) -> str:
        """Название из title с добавлением бренда/модели, если их нет; иначе из бренда и модели."""
        title_fact = facts.get("title")
        brand = facts.get("brand")
        model_code = facts.get("model_code")
        if title_fact is not None and str(title_fact).strip():
            title = str(title_fact).strip()
            used.append("title")
            if brand is not None and str(brand).strip():
                brand_text = str(brand).strip()
                if brand_text.lower() not in title.lower():
                    title = f"{brand_text} {title}".strip()
                    used.append("brand")
            if model_code is not None and str(model_code).strip():
                code_text = str(model_code).strip()
                if code_text.lower() not in title.lower():
                    title = f"{title} {code_text}".strip()
                    used.append("model_code")
            return title
        title_parts: list[str] = []
        for key in ("brand", "model_code"):
            value = facts.get(key)
            if value is not None and str(value).strip() and str(value) not in title_parts:
                title_parts.append(str(value).strip())
                used.append(key)
        return " ".join(title_parts)

    def generate(
        self,
        *,
        facts: dict[str, Any],
        fields: Sequence[str],
        profile: ContentProfileContract,
        locale: str,
        task_instructions: str | None = None,
    ) -> dict[str, Any]:
        del task_instructions
        limits = profile.config.limits
        out: dict[str, Any] = {"used_facts": []}
        used: list[str] = out["used_facts"]
        # Не дублируем бренд, если он уже есть в title («Catalog» + «Catalog page 1»).
        title = truncate(self._compose_title(facts, used), limits.title_max_length)
        if "title" in fields and title:
            out["title"] = title
        specs = [f"{label(key, locale)}: {facts[key]}" for key in BULLET_KEYS if key in facts]
        if "short_description" in fields and title:
            out["short_description"] = truncate("; ".join([title, *specs[:2]]), limits.short_description_max_length)
        if "description" in fields:
            source_description = facts.get("description")
            if source_description is not None:
                out["description"] = truncate(str(source_description), limits.description_max_length)
                used.append("description")
            elif specs:
                # Без факта описания собираем его из характеристик; заголовок не повторяем —
                # описание необязательное поле и дубль заголовка ему не нужен.
                out["description"] = truncate("\n".join(specs), limits.description_max_length)
        if "bullets" in fields and specs:
            out["bullets"] = [truncate(item, limits.bullet_max_length) for item in specs[: limits.bullets_max]]
            used.extend(key for key in BULLET_KEYS if key in facts)
        out["used_facts"] = sorted(set(used))
        return out


class ProviderCardGenerator:
    """Генератор на `ModelProvider`: промпт ограничивает ответ фактами, схема валидируется агентом."""

    def __init__(self, provider: ModelProvider) -> None:
        self._provider = provider
        self.calls = 0

    @property
    def provider(self) -> ModelProvider:
        """Возвращает провайдер генерации текста."""
        return self._provider

    def generate(
        self,
        *,
        facts: dict[str, Any],
        fields: Sequence[str],
        profile: ContentProfileContract,
        locale: str,
        task_instructions: str | None = None,
    ) -> dict[str, Any]:
        self.calls += 1
        instructions = (task_instructions or "").strip()
        language_name = LOCALE_LANGUAGE_NAMES.get(locale, locale)
        prompt_parts = [
            (
                f"Сгенерируй поля товарной карточки для маркетплейсов ({', '.join(fields)}) строго на {language_name} "
                "ТОЛЬКО из переданных подтверждённых фактов. "
                "Если исходные факты на другом языке, ОБЯЗАТЕЛЬНО переведи все текстовые значения "
                f"на {language_name}, не допуская смешения языков и непереведённых нарицательных слов "
                "из исходного текста. "
                "На языке оригинала оставляй только устоявшиеся технические аббревиатуры/стандарты "
                "и, там где это уместно, названия брендов и коды моделей. "
                "Пиши в нейтральном информативном стиле без рекламных штампов, кликбейта и капса. "
                "Не добавляй чисел, характеристик и утверждений, которых нет в фактах; не пиши "
                "вычисленных чисел (например, «комплект из N предметов»), если этого числа нет в фактах. "
                "Если в фактах передано техническое поле source_context, используй полезные детали из него "
                "для обогащения названия и описания, не копируя его дословно и не перенося в характеристики."
            )
        ]
        if "title" in fields:
            prompt_parts.append(
                "Поле title — только чистое, лаконичное и понятное покупателю название товара для маркетплейсов "
                "(ориентир 25–75 символов). Укажи тип товара и при необходимости 1–2 ключевых "
                "отличительных признака (назначение или материал). "
                "НЕ включай в title бренд (brand), артикул, код модели (model_code), SKU и габариты — "
                "они уже выведены в отдельных полях карточки. "
                "Не оставляй непереведённые общие слова из исходного названия "
                "(указывай только переведённый тип товара и ключевые признаки без кода модели и иностранных слов)."
            )
        if "description" in fields:
            prompt_parts.append(
                "Поле description — один связный, естественный абзац для покупателя на витрине "
                "маркетплейса: раскрой назначение, материалы, комплектацию и ключевые особенности "
                "без канцелярита («товар относится к категории…», «поставляется под артикулом…»). "
                "Не растягивай текст искусственно: если фактов мало, достаточно 1–2 ёмких предложений. "
                "Без тавтологии: каждый факт (материал, элемент комплектации, цвет) упоминай ровно один раз, "
                "не повторяй его в соседних предложениях. "
                "НЕ дублируй в description габариты и размеры, которые уже целиком указаны в поле dimensions "
                "характеристик карточки, и не дублируй в нём артикул и код категории. "
                "Если в исходных фактах приведены габариты дополнительных частей комплекта, которых нет в dimensions, "
                "сохрани их в тексте. "
                "Если в фактах поле description представляет собой сырой список размеров и компонентов, "
                "не переводи его дословно строками: переработай в связный абзац, сохранив состав комплекта, "
                "материалы и недостающие в dimensions габариты. "
                "НЕ описывай фон съёмки, белый/студийный фон, кадр, файл или формат фото и не расшифровывай "
                "логотипы по буквам («буква b», «логотип в виде буквы…»). Пиши как карточку товара, "
                "а не как подпись к изображению; сцены и фон из исходных фактов отбрасывай."
            )
        prompt = "\n".join(prompt_parts)
        request_payload: dict[str, Any] = {
            "facts": facts,
            "fields": list(fields),
            "locale": locale,
            "tone": profile.config.tone,
            "limits": profile.config.limits.model_dump(),
        }
        if instructions:
            prompt += f" Учитывай пожелания пользователя к оформлению и формулировкам: {instructions}"
            request_payload["task_instructions"] = instructions
        return self._provider.generate_structured(
            prompt=prompt,
            schema_name="GeneratedCardFields",
            payload=request_payload,
        )
