"""Нарезка фото товаров по `box_2d` и сопоставление с комплектациями."""

from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
import re
from typing import Any
from uuid import UUID

from PIL import Image, ImageOps

from app.models import Product, ProductVariant

_MIN_CROP_SIDE_PX = 40
_AUTO_ATTACH_CONFIDENCE = 0.70
_CODE_NORM_RE = re.compile(r"[^a-zа-яё0-9]+", re.IGNORECASE)
_SERIES_PREFIX_RE = re.compile(r"^([a-zа-яё]*\d{2,})[-_/]", re.IGNORECASE)

# Пороги отсева текстовых/коллажных кропов: доля «чернил» (пикселей, контрастных
# локальному фону) и доля почти белых пикселей в кропе.
_TEXT_CROP_MIN_INK_RATIO = 0.03
_TEXT_CROP_MAX_INK_RATIO = 0.45
_WHITE_BACKGROUND_RATIO = 0.35

# Зона фото в карточке — портрет 3:4 (высота = ширина * 4 / 3), фото показывается
# целиком через object-fit: contain. Кропы на однотонном фоне дополняем до 3:4,
# чтобы товар не упирался в край зоны и вокруг оставался фон.
_CARD_ASPECT_W = 3
_CARD_ASPECT_H = 4


@dataclass(frozen=True, slots=True)
class RegionMatchResult:
    """Результат сопоставления вырезанного региона с товарами и вариантами задачи."""

    product_ids: tuple[UUID, ...]
    variant_ids: dict[UUID, UUID | None]
    reason: str
    needs_clarification: bool


def _norm(value: str | None) -> str:
    if not value:
        return ""
    return _CODE_NORM_RE.sub("", value.strip().lower())


def _series_prefix(value: str | None) -> str:
    if not value:
        return ""
    match = _SERIES_PREFIX_RE.match(value.strip())
    return _norm(match.group(1)) if match else ""


def crop_image_region(
    image_bytes: bytes,
    box_2d: list[int] | tuple[int, int, int, int],
    *,
    padding_ratio: float = 0.015,
) -> bytes | None:
    """Вырезает прямоугольник `box_2d=[ymin, xmin, ymax, xmax]` (0..1000) из изображения."""
    if len(box_2d) != 4:
        return None
    ymin, xmin, ymax, xmax = (max(0, min(1000, int(v))) for v in box_2d)
    if ymax <= ymin or xmax <= xmin:
        return None

    with Image.open(BytesIO(image_bytes)) as opened:
        img = ImageOps.exif_transpose(opened).convert("RGB")
        width, height = img.size
        left = int(width * xmin / 1000.0)
        top = int(height * ymin / 1000.0)
        right = int(width * xmax / 1000.0)
        bottom = int(height * ymax / 1000.0)

        pad_x = int((right - left) * padding_ratio)
        pad_y = int((bottom - top) * padding_ratio)
        left = max(0, left - pad_x)
        top = max(0, top - pad_y)
        right = min(width, right + pad_x)
        bottom = min(height, bottom + pad_y)

        if (right - left) < _MIN_CROP_SIDE_PX or (bottom - top) < _MIN_CROP_SIDE_PX:
            return None

        cropped = img.crop((left, top, right, bottom))
        buf = BytesIO()
        cropped.save(buf, format="JPEG", quality=92, optimize=True)
        return buf.getvalue()


def _ink_and_white_ratio(image: Image.Image) -> tuple[float, float]:
    """Возвращает (доля контрастных пикселей, доля почти белых пикселей) для оценки кропа."""
    small = image.convert("L")
    width, height = small.size
    long_side = max(width, height)
    if long_side > 256:
        scale = 256 / long_side
        small = small.resize((max(1, int(width * scale)), max(1, int(height * scale))))
    pixels = list(small.tobytes())
    total = max(1, len(pixels))
    if not pixels:
        return 0.0, 0.0
    # Медиана как оценка фона: не зависит от светлой или тёмной страницы.
    ordered = sorted(pixels)
    background = ordered[len(ordered) // 2]
    tail = ordered[-max(1, len(ordered) // 10) :]
    contrast_span = int(sum(tail) / len(tail)) - background
    threshold = max(18, contrast_span // 3)
    ink = sum(1 for value in pixels if abs(value - background) > threshold)
    white = sum(1 for value in pixels if value >= 242)
    return ink / total, white / total


def looks_like_text_crop(image_bytes: bytes) -> bool:
    """True, если кроп больше похож на текстовый блок/коллаж, чем на фотографию товара.

    Эвристика идёт поверх промпта: VLM иногда отдаёт `box_2d` на колонку с подписями
    или на колонку целиком, где фото приклеено к тексту. Такой кроп нельзя ставить
    главным фото карточки.
    """
    try:
        with Image.open(BytesIO(image_bytes)) as opened:
            rgb = ImageOps.exif_transpose(opened).convert("RGB")
            ink_ratio, white_ratio = _ink_and_white_ratio(rgb)
    except Exception:  # noqa: BLE001
        return False
    if ink_ratio < _TEXT_CROP_MIN_INK_RATIO:
        # Пустое светлое поле/рамка — не фото товара.
        return white_ratio >= _WHITE_BACKGROUND_RATIO
    # Много светлого фона и мало контрастных «чернил» = страница каталога/коллаж с текстом.
    return white_ratio >= _TEXT_CROP_MIN_INK_RATIO and ink_ratio < _TEXT_CROP_MAX_INK_RATIO and white_ratio > 0.5


def _row_is_sparse(row: bytes) -> bool:
    """True, если строка пикселей почти однотонная (поле/отступ), а не часть фото."""
    return (max(row) - min(row)) < 16


def trim_text_margins(image_bytes: bytes) -> bytes | None:
    """Плотно обрезает светлые поля и текстовые/пустые края вокруг фотографии товара.

    Возвращает None, если после обрезки остаётся слишком маленькая область или
    обрезать нечего (исходник полностью «фото»).
    """
    try:
        with Image.open(BytesIO(image_bytes)) as opened:
            rgb = ImageOps.exif_transpose(opened).convert("RGB")
    except Exception:  # noqa: BLE001
        return None

    width, height = rgb.size
    if width < _MIN_CROP_SIDE_PX or height < _MIN_CROP_SIDE_PX:
        return None
    gray = rgb.convert("L")
    gray_bytes = gray.tobytes()

    def _row_blank(y: int) -> bool:
        start = y * width
        return _row_is_sparse(gray_bytes[start : start + width])

    def _column_blank(x: int) -> bool:
        column = bytes(gray_bytes[y * width + x] for y in range(height))
        return _row_is_sparse(column)

    # Обрезаем края, пока они однотонные (белые/серые поля или полосы полей вокруг файла).
    top = 0
    while top < height - _MIN_CROP_SIDE_PX and _row_blank(top):
        top += 1
    bottom = height
    while bottom - top > _MIN_CROP_SIDE_PX and _row_blank(bottom - 1):
        bottom -= 1
    left = 0
    while left < width - _MIN_CROP_SIDE_PX and _column_blank(left):
        left += 1
    right = width
    while right - left > _MIN_CROP_SIDE_PX and _column_blank(right - 1):
        right -= 1

    if (left, top, right, bottom) == (0, 0, width, height):
        return None
    if (right - left) < _MIN_CROP_SIDE_PX or (bottom - top) < _MIN_CROP_SIDE_PX:
        return None
    trimmed = rgb.crop((left, top, right, bottom))
    trimmed_ink, _ = _ink_and_white_ratio(trimmed)
    if trimmed_ink < _TEXT_CROP_MIN_INK_RATIO:
        # После обрезки нет содержимого — это было однотонное поле, оставляем исходник.
        return None
    buf = BytesIO()
    trimmed.save(buf, format="JPEG", quality=92, optimize=True)
    return buf.getvalue()


def _pixel_rgb(rgb: Image.Image, xy: tuple[int, int]) -> tuple[int, int, int]:
    """RGB пикселя в безопасной для типов форме (PIL возвращает union-тип)."""
    raw = rgb.getpixel(xy)
    if not isinstance(raw, tuple) or len(raw) < 3:
        return 0, 0, 0
    return int(raw[0]), int(raw[1]), int(raw[2])


def _border_color(rgb: Image.Image) -> tuple[int, int, int]:
    """Цвет однотонного фона фото: берём первый пиксель угла (после JPEG-кодирования
    медиана рамки может отличаться на 1–2 уровня и давать видимый стык)."""
    return _pixel_rgb(rgb, (0, 0))


def _border_is_uniform(rgb: Image.Image, border: tuple[int, int, int], tolerance: int = 12) -> bool:
    """True, если вся рамка близка к цвету фона (однотонные поля со всех сторон)."""
    width, height = rgb.size
    step = max(1, min(width, height) // 64)
    for x in range(0, width, step):
        for px in (_pixel_rgb(rgb, (x, 0)), _pixel_rgb(rgb, (x, height - 1))):
            if any(abs(px[i] - border[i]) > tolerance for i in range(3)):
                return False
    for y in range(0, height, step):
        for px in (_pixel_rgb(rgb, (0, y)), _pixel_rgb(rgb, (width - 1, y))):
            if any(abs(px[i] - border[i]) > tolerance for i in range(3)):
                return False
    return True


def pad_to_card_aspect(image_bytes: bytes) -> bytes | None:
    """Дополняет кроп на однотонном фоне до карточного 3:4, сохраняя товар целиком.

    Возвращает None, если кроп уже 3:4, фон неоднородный (сцена/коллаж) или
    расширять нечего. Товар не масштабируется и не обрезается: вокруг него
    добавляется фон того же цвета, что и рамка исходного кропа.
    """
    try:
        with Image.open(BytesIO(image_bytes)) as opened:
            rgb = ImageOps.exif_transpose(opened).convert("RGB")
    except Exception:  # noqa: BLE001
        return None

    width, height = rgb.size
    if width < _MIN_CROP_SIDE_PX or height < _MIN_CROP_SIDE_PX:
        return None
    target_ratio = _CARD_ASPECT_W / _CARD_ASPECT_H
    current_ratio = width / height
    if abs(current_ratio - target_ratio) < 0.01:
        return None
    border = _border_color(rgb)
    if not _border_is_uniform(rgb, border):
        return None

    if current_ratio > target_ratio:
        new_width, new_height = width, int(round(width * _CARD_ASPECT_H / _CARD_ASPECT_W))
    else:
        new_width, new_height = int(round(height * _CARD_ASPECT_W / _CARD_ASPECT_H)), height
    if new_width < width or new_height < height:
        return None

    # Цвет дополнения берём из угла: после JPEG медиана рамки может отличаться от
    # фактического пикселя фона, и на стыке была бы видна полоса.
    canvas = Image.new("RGB", (new_width, new_height), _pixel_rgb(rgb, (0, 0)))
    canvas.paste(rgb, ((new_width - width) // 2, (new_height - height) // 2))
    buf = BytesIO()
    canvas.save(buf, format="JPEG", quality=92, optimize=True)
    return buf.getvalue()


def crop_is_card_ready(image_bytes: bytes) -> bool:
    """True, если у кропа однотонный однородный фон (товар на студийном фоне).

    Для такого фото карточка рисует зону 3:4 с `object-fit: contain`: кроп, уже
    вытянутый по краю 3:4, выглядит как «фон обрезан» до полос поверх/снизу.
    """
    try:
        with Image.open(BytesIO(image_bytes)) as opened:
            rgb = ImageOps.exif_transpose(opened).convert("RGB")
    except Exception:  # noqa: BLE001
        return False
    if rgb.width < _MIN_CROP_SIDE_PX or rgb.height < _MIN_CROP_SIDE_PX:
        return False
    return _border_is_uniform(rgb, _border_color(rgb))


def _match_variant_for_product(
    variant_hint: str,
    variants: list[ProductVariant],
) -> UUID | None:
    """Подбирает конкретную комплектацию (`variant_id`) по текстовой подсказке VLM."""
    if not variant_hint or not variants:
        return None
    hint_tokens = {tok for tok in re.findall(r"[a-zа-яё0-9]+", variant_hint.lower()) if len(tok) >= 2}
    if not hint_tokens:
        return None

    best_id: UUID | None = None
    best_hits = 0
    tie = False
    for variant in variants:
        haystack_parts = [
            variant.source_product_code or "",
            variant.title_raw or "",
            variant.color or "",
            variant.material or "",
            variant.configuration or "",
            " ".join(str(v) for v in (variant.dimensions or {}).values()),
            " ".join(str(v) for v in (variant.attributes or {}).values()),
        ]
        variant_tokens = {
            tok for tok in re.findall(r"[a-zа-яё0-9]+", " ".join(haystack_parts).lower()) if len(tok) >= 2
        }
        hits = len(hint_tokens & variant_tokens)
        if hits > best_hits:
            best_hits = hits
            best_id = variant.id
            tie = False
        elif hits == best_hits and hits > 0:
            tie = True
    return None if tie or best_hits == 0 else best_id


_SUMMARY_STOPWORDS = frozenset(
    {"catalog", "thumbnail", "photo", "image", "the", "of", "on", "with", "and", "a", "an", "in", "for"}
)
_SUMMARY_MIN_MATCH_SCORE = 0.6
_SUMMARY_MIN_TOKENS = 2


def _summary_tokens(value: str | None) -> set[str]:
    """Значимые слова для сопоставления visual_summary региона с товаром."""
    if not value:
        return set()
    words = re.findall(r"[a-zа-яё0-9]+", value.lower())
    return {word for word in words if len(word) >= 2 and word not in _SUMMARY_STOPWORDS}


def product_summary_tokens(product: Product) -> set[str]:
    """Токены товара для сопоставления с visual_summary региона (title и description)."""
    attributes = product.attributes if isinstance(product.attributes, dict) else {}
    parts = [
        product.title_raw or "",
        product.title_normalized or "",
        str(attributes.get("description") or ""),
    ]
    tokens: set[str] = set()
    for part in parts:
        tokens |= _summary_tokens(part)
    return tokens


def _summary_match_score(summary_tokens: set[str], product_tokens: set[str]) -> float:
    """Доля слов summary, найденных в товаре (0..1); нужно минимум _SUMMARY_MIN_TOKENS общих."""
    if not summary_tokens or not product_tokens:
        return 0.0
    overlap = summary_tokens & product_tokens
    if len(overlap) < _SUMMARY_MIN_TOKENS:
        return 0.0
    return len(overlap) / len(summary_tokens)


def match_region_to_products(
    region: dict[str, Any],
    products: list[Product],
    variants_by_product: dict[UUID, list[ProductVariant]] | None = None,
    preferred_product_ids: tuple[UUID, ...] | list[UUID] | None = None,
    page_product_ids: tuple[UUID, ...] | list[UUID] | None = None,
) -> RegionMatchResult:
    """Сопоставляет вырезанный регион со всеми товарами и комплектациями задачи.

    `preferred_product_ids` — товары, распознанные из того же документа-изображения
    (коллажа). Если у региона нет кодов/серии (у фото ракурсов их обычно нет), а в
    задаче несколько товаров, регион относится к товару своего документа, а не уходит
    в уточнение.

    `page_product_ids` — товары, распознанные с той же страницы PDF, что и регион.
    Для каталога без кодов у товаров это сужает выбор до товаров страницы вместо
    всех товаров задачи (иначе уточнение получает десятки вариантов).
    """
    if not products:
        return RegionMatchResult((), {}, "no_products", False)

    confidence = float(region.get("confidence") or 0.0)
    raw_codes = region.get("product_codes") or []
    norm_codes = [_norm(str(c)) for c in raw_codes if _norm(str(c))]
    variant_hint = str(region.get("variant_hint") or "").strip()
    variants_map = variants_by_product or {}

    exact_matches: list[Product] = []
    series_matches: list[Product] = []

    for product in products:
        p_codes = {
            _norm(product.source_product_code),
            _norm(product.manufacturer_model_code),
        }
        p_codes.discard("")
        p_title = _norm(product.title_raw)
        p_series = {
            _series_prefix(product.source_product_code),
            _series_prefix(product.manufacturer_model_code),
        }
        p_series.discard("")

        if any(code in p_codes or (len(code) >= 3 and code in p_title) for code in norm_codes):
            exact_matches.append(product)
        elif any(code in p_series for code in norm_codes):
            series_matches.append(product)

    summary = str(region.get("visual_summary") or "").strip()
    summary_tokens = _summary_tokens(summary)
    matched = exact_matches or series_matches
    if not matched and summary_tokens:
        # VLM даёт один visual_summary на регион и тот же текст в title/description товара:
        # сопоставляем регион с конкретным товаром страницы, а не отдаём его всем сразу.
        best_product: Product | None = None
        best_score = 0.0
        tie = False
        for product in products:
            score = _summary_match_score(summary_tokens, product_summary_tokens(product))
            if score > best_score:
                best_score, best_product, tie = score, product, False
            elif score == best_score and score > 0:
                tie = True
        if best_product is not None and best_score >= _SUMMARY_MIN_MATCH_SCORE and not tie:
            matched = [best_product]
    if not matched and len(products) == 1 and confidence >= _AUTO_ATTACH_CONFIDENCE:
        matched = [products[0]]
    if not matched and preferred_product_ids:
        preferred_set = set(preferred_product_ids)
        matched = [item for item in products if item.id in preferred_set]
    if not matched and page_product_ids and len(page_product_ids) == 1:
        # Один товар на странице — регион однозначно его, без уточнения.
        page_set = set(page_product_ids)
        matched = [item for item in products if item.id in page_set]

    if not matched:
        return RegionMatchResult((), {}, "unmatched_region", True)

    if confidence < _AUTO_ATTACH_CONFIDENCE:
        return RegionMatchResult(
            tuple(item.id for item in matched),
            {},
            "low_confidence",
            True,
        )

    variant_ids = {item.id: _match_variant_for_product(variant_hint, variants_map.get(item.id, [])) for item in matched}
    return RegionMatchResult(
        product_ids=tuple(item.id for item in matched),
        variant_ids=variant_ids,
        reason="exact_or_series_match",
        needs_clarification=False,
    )
