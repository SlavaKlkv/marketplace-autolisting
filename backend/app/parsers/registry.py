"""`ParserRegistry` и контракт `SourceParser` (разделы 8.3 и 15.3 ТЗ)."""

from dataclasses import dataclass, field
from typing import Protocol

from app.errors import AppError, ErrorCategory, UploadErrorCode


@dataclass(frozen=True, slots=True)
class ParsedBlock:
    """Единый нормализованный фрагмент извлечённого содержимого с привязкой к источнику."""

    block_family: str
    block_type: str
    source_locator: str
    raw_content: str
    metadata: dict[str, str] = field(default_factory=dict)


class SourceParser(Protocol):
    """Контракт специализированного парсера для конкретного проверенного MIME-типа."""

    supported_mime_types: tuple[str, ...]

    def parse(self, content: bytes, *, mime_type: str, source_name: str) -> list[ParsedBlock]:
        """Преобразует входной источник в список `ParsedBlock`."""
        ...


class ParserRegistry:
    """Реестр парсеров, выбирающий обработчик строго по проверенному MIME-типу."""

    def __init__(self) -> None:
        self._parsers_by_mime: dict[str, SourceParser] = {}

    def register(self, parser: SourceParser) -> None:
        """Регистрирует парсер для всех поддерживаемых им MIME-типов."""
        for mime_type in parser.supported_mime_types:
            normalized = mime_type.strip().lower()
            self._parsers_by_mime[normalized] = parser

    def resolve(self, mime_type: str) -> SourceParser:
        """Возвращает парсер для проверенного MIME-типа или бросает `UNSUPPORTED_FORMAT`."""
        normalized = mime_type.strip().lower()
        parser = self._parsers_by_mime.get(normalized)
        if parser is None:
            raise AppError(
                code=UploadErrorCode.UNSUPPORTED_FORMAT.value,
                message=f"Формат с MIME-типом '{mime_type}' не поддерживается.",
                category=ErrorCategory.UPLOAD_VALIDATION,
                http_status=415,
                retryable=False,
            )
        return parser

    @property
    def registered_mime_types(self) -> tuple[str, ...]:
        """Возвращает отсортированный список зарегистрированных MIME-типов."""
        return tuple(sorted(self._parsers_by_mime))
