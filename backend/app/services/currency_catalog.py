"""Справочник валют: YAML под configs/currencies, загрузка с диска на запрос."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, ConfigDict, Field, field_validator
import yaml

if TYPE_CHECKING:
    from app.config import Settings


class CurrencyEntry(BaseModel):
    """Одна валюта ISO 4217 в справочнике."""

    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=3, max_length=3)
    minor_units: int = Field(default=2, ge=0, le=4)
    enabled: bool = True
    aliases: list[str] = Field(default_factory=list)

    @field_validator("code")
    @classmethod
    def _upper_code(cls, value: str) -> str:
        return value.strip().upper()


class MarketplaceCurrencyRules(BaseModel):
    """Allowlist валют цены для адаптера площадки; пустой список = все enabled."""

    model_config = ConfigDict(extra="forbid")

    supported_currencies: list[str] = Field(default_factory=list)

    @field_validator("supported_currencies")
    @classmethod
    def _upper_codes(cls, value: list[str]) -> list[str]:
        return [item.strip().upper() for item in value if item.strip()]


class CurrencyCatalog(BaseModel):
    """Типизированный справочник валют приложения."""

    model_config = ConfigDict(extra="forbid")

    code: str = "default"
    version: str = "1"
    currencies: list[CurrencyEntry] = Field(default_factory=list)
    locale_defaults: dict[str, str] = Field(default_factory=dict)
    marketplaces: dict[str, MarketplaceCurrencyRules] = Field(default_factory=dict)

    def _by_code(self) -> dict[str, CurrencyEntry]:
        return {entry.code: entry for entry in self.currencies}

    def is_known(self, code: str) -> bool:
        """Код есть в справочнике (включая disabled)."""
        return code.strip().upper() in self._by_code()

    def is_enabled(self, code: str) -> bool:
        """Валюта включена для UI/FX targets."""
        entry = self._by_code().get(code.strip().upper())
        return entry is not None and entry.enabled

    def minor_units(self, code: str) -> int:
        """Число знаков после запятой; неизвестный код → 2."""
        entry = self._by_code().get(code.strip().upper())
        return entry.minor_units if entry is not None else 2

    def enabled_codes(self) -> list[str]:
        """Список включённых ISO-кодов в порядке файла."""
        return [entry.code for entry in self.currencies if entry.enabled]

    def aliases_map(self) -> dict[str, str]:
        """Символ/текст → ISO-код (ключи в верхнем регистре)."""
        mapping: dict[str, str] = {}
        for entry in self.currencies:
            for alias in entry.aliases:
                key = alias.strip().upper()
                if key:
                    mapping[key] = entry.code
        return mapping

    def locale_currency(self, locale: str) -> str | None:
        """Валюта отображения для локали UI."""
        raw = self.locale_defaults.get(locale)
        return raw.strip().upper() if raw else None

    def marketplace_supported(self, adapter_key: str, code: str) -> bool:
        """Разрешена ли валюта цены для адаптера (пусто allowlist → все enabled)."""
        normalized = code.strip().upper()
        if not self.is_enabled(normalized):
            return False
        rules = self.marketplaces.get(adapter_key)
        if rules is None or not rules.supported_currencies:
            return True
        return normalized in rules.supported_currencies


def _builtin_catalog() -> CurrencyCatalog:
    """Встроенный фолбэк, если YAML недоступен (порядок = configs/currencies/default.yaml)."""
    aliases = {
        "USD": ["$"],
        "EUR": ["€"],
        "CNY": ["¥", "元", "￥"],
        "RUB": ["₽", "РУБ", "РУБ.", "Р."],
        "KZT": ["₸"],
        "GBP": ["£"],
    }
    # Порядок и minor_units совпадают с YAML-каталогом.
    specs: list[tuple[str, int]] = [
        ("USD", 2),
        ("EUR", 2),
        ("CNY", 2),
        ("RUB", 2),
        ("KZT", 2),
        ("GBP", 2),
        ("SGD", 2),
        ("HKD", 2),
        ("AED", 2),
        ("TRY", 2),
        ("INR", 2),
        ("JPY", 0),
        ("KRW", 0),
        ("CAD", 2),
        ("AUD", 2),
    ]
    entries = [
        CurrencyEntry(code=code, minor_units=units, enabled=True, aliases=aliases.get(code, []))
        for code, units in specs
    ]
    return CurrencyCatalog(
        code="default",
        version="builtin",
        currencies=entries,
        locale_defaults={"ru": "RUB", "en": "USD", "zh-CN": "CNY"},
        marketplaces={"woocommerce": MarketplaceCurrencyRules(supported_currencies=[])},
    )


def load_currency_catalog_file(path: Path) -> CurrencyCatalog:
    """Читает и валидирует YAML/JSON справочник валют."""
    raw_text = path.read_text(encoding="utf-8")
    if path.suffix.lower() in {".yaml", ".yml"}:
        data: Any = yaml.safe_load(raw_text)
    else:
        import json

        data = json.loads(raw_text)
    if not isinstance(data, dict):
        raise ValueError(f"Справочник валют {path} должен быть объектом JSON/YAML")
    catalog = CurrencyCatalog.model_validate(data)
    if not catalog.currencies:
        raise ValueError(f"Справочник валют {path} не содержит currencies")
    return catalog


def resolve_currency_catalog(directory: Path, code: str = "default") -> CurrencyCatalog:
    """Ищет файл `{code}.yaml|.yml|.json` в каталоге; иначе — встроенный справочник."""
    if directory.is_dir():
        for suffix in (".yaml", ".yml", ".json"):
            path = directory / f"{code}{suffix}"
            if path.is_file():
                return load_currency_catalog_file(path)
        for path in sorted(directory.glob("*")):
            if path.suffix.lower() not in {".yaml", ".yml", ".json"}:
                continue
            catalog = load_currency_catalog_file(path)
            if catalog.code == code:
                return catalog
    return _builtin_catalog()


def resolve_currency_catalog_for_settings(settings: Settings) -> CurrencyCatalog:
    """Активный справочник: settings.dir → /app/configs → repo configs → builtin."""
    repo_root = Path(__file__).resolve().parents[3]
    for directory in (
        Path(settings.currencies_dir),
        Path("/app/configs/currencies"),
        repo_root / "configs" / "currencies",
    ):
        if directory.is_dir():
            return resolve_currency_catalog(directory, settings.currency_catalog_code)
    return _builtin_catalog()


@lru_cache(maxsize=1)
def get_currency_catalog() -> CurrencyCatalog:
    """Кэш на процесс: /app/configs → repo configs → builtin (для domain-слоя без Settings).

    В runtime API/воркеров предпочтителен `resolve_currency_catalog_for_settings`.
    Кэш сбрасывается через `get_currency_catalog.cache_clear()` в тестах.
    """
    for directory in (
        Path("/app/configs/currencies"),
        Path(__file__).resolve().parents[3] / "configs" / "currencies",
    ):
        if directory.is_dir():
            return resolve_currency_catalog(directory, "default")
    return _builtin_catalog()
