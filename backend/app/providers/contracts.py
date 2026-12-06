"""Provider-independent протоколы моделей, поиска и валютных курсов (разделы 8 и 12.2 ТЗ)."""

from decimal import Decimal
from typing import Any, Protocol


class ModelProvider(Protocol):
    """Контракт текстового LLM-провайдера, не зависящий от конкретного API или runtime."""

    provider_name: str

    def generate_structured(self, *, prompt: str, schema_name: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Генерирует структурированный ответ для последующей серверной валидации."""
        ...


class VisionModelProvider(ModelProvider, Protocol):
    """Специализация `ModelProvider` для мультимодальных запросов со страницами и кропами."""

    def analyze_images(
        self,
        *,
        prompt: str,
        image_bytes_list: list[bytes],
        schema_name: str,
    ) -> dict[str, Any]:
        """Анализирует изображения страниц или товарных кропов по единому контракту."""
        ...


class ExternalSearchProvider(Protocol):
    """Контракт внешнего поиска для безопасного обогащения характеристик (раздел 5.6 ТЗ)."""

    def search(self, *, query: str, limit: int = 5) -> list[dict[str, Any]]:
        """Возвращает структурированных кандидатов источников (URL, заголовок, домен, фрагмент)."""
        ...


class ExternalPageFetcher(Protocol):
    """Контракт ограниченной загрузки и извлечения текста выбранных внешних страниц."""

    def fetch_excerpt(self, *, url: str) -> dict[str, Any]:
        """Возвращает очищенный фрагмент и метаданные разрешённого внешнего источника."""
        ...


class ExchangeRateProvider(Protocol):
    """Контракт провайдера курсов валют для локализованного отображения цен (раздел 12.2 ТЗ)."""

    def get_rate(self, *, base_currency: str, target_currency: str) -> Decimal:
        """Возвращает актуальный курс конвертации между двумя ISO-валютами."""
        ...
