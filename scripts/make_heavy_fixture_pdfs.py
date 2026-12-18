"""Генератор тяжёлых синтетических PDF-каталогов для проверки лимитов.

Каждый файл: ровно 500 страниц (лимит `MAX_PDF_PAGES=500`, проверка строгая `>`),
размер ≤ `MAX_FILE_SIZE_MIB=256`, и ~70% страниц несут товарную фотографию.

Страница = один товар. Текст страницы построен как блок «Поле: значение», который
детерминированный экстрактор (`CatalogExtractionAgent.extract_labeled_rows`) собирает
в полноценную карточку: title, SKU, модель, бренд, цена, валюта, характеристики,
GTIN и описание. Это тот же формат, что применяется к реальным прайс-листам, поэтому
материал годится для проверки пайплайна карточек, а не только для проверки лимитов.

Пример запуска (из корня репозитория):

    backend/.venv/bin/python scripts/make_heavy_fixture_pdfs.py out-dir

Генератор детерминирован (фиксированные seed'ы) и не требует сети.
"""

from __future__ import annotations

import argparse
import io
import random
from dataclasses import dataclass
from pathlib import Path

import pymupdf
from PIL import Image, ImageDraw, ImageFont

# Лимиты пайплайна (см. backend/app/config.py): 500 страниц и 256 МиБ.
PAGES_PER_FILE = 500
IMAGE_PAGE_SHARE = 0.70
MAX_FILE_MIB = 256
# Запас, чтобы итог гарантированно остался ниже жёсткого лимита 256 МиБ.
TARGET_MIB_CEILING = 254.0

PAGE_W, PAGE_H = 595.28, 841.89
IMAGE_W, IMAGE_H = 1024, 1365  # 3:4, как ждёт карточка товара
# Arial Unicode первым: Hiragino при вставке через MuPDF подменяет ASCII hyphen
# на soft hyphen и пробелы на неразрывные, что портит текстовый слой SKU/моделей.
FONT_CANDIDATES = (
    "/Library/Fonts/Arial Unicode.ttf",
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
)

# Категории: (код, название RU, название EN, наборы характеристик).
CATEGORIES: tuple[tuple[str, str, str], ...] = (
    ("BATH", "Ванная мебель", "Wall-hung vanity cabinet"),
    ("LGT", "Освещение", "LED track light"),
    ("FUR", "Мебель", "Upholstered lounge chair"),
    ("TIL", "Плитка", "Porcelain floor tile"),
    ("HW", "Сантехническая фурнитура", "Shower mixing valve"),
)

SUBJECTS: dict[str, tuple[str, ...]] = {
    "BATH": ("тумба подвесная", "шкаф зеркальный", "пенал", "раковина-тумба", "колонна"),
    "LGT": ("трековый светильник LED", "накладной светильник", "бра", "люстра", "спот"),
    "FUR": ("кресло с обивкой", "диван-кровать", "стул обеденный", "столик журнальный", "пуф"),
    "TIL": ("керамогранит", "плитка настенная", "мозаика", "ступень", "плинтус"),
    "HW": ("смеситель душевой", "термостатический клапан", "гигиенический душ", "лейка", "держатель"),
}
MATERIALS = ("MDF", "aluminium", "porcelain", "fabric", "brass", "stainless steel", "solid oak")
COLORS = ("graphite", "oak", "sand", "matte white", "brushed steel", "black", "concrete grey")


def _load_font_path() -> str:
    """Путь к загружаемому Unicode-шрифту (кириллица в текстовом слое PDF)."""
    for candidate in FONT_CANDIDATES:
        if Path(candidate).exists():
            return candidate
    raise FileNotFoundError("Не найден Unicode-шрифт для генерации текста PDF")


def _load_font(size: int) -> ImageFont.FreeTypeFont:
    """Загружает Unicode-шрифт для подписей на изображении (кириллица + латиница)."""
    return ImageFont.truetype(_load_font_path(), size)


def _lcg(seed: int) -> int:
    """Детерминированный линейный генератор (без внешних зависимостей)."""
    return (seed * 1103515245 + 12345) & 0x7FFFFFFF


@dataclass(slots=True)
class Sample:
    """Данные одного товара для генерации страницы."""

    sku: str
    model: str
    title_en: str
    title_ru: str
    brand: str
    category_ru: str
    price: str
    currency: str
    width_mm: int
    height_mm: int
    depth_mm: int
    material: str
    color: str
    gtin: str
    description: str


def _make_sample(doc_index: int, page_index: int) -> Sample:
    """Подбирает товар для страницы по детерминированному seed'у."""
    seed = _lcg(doc_index * 1000 + page_index + 1)
    code, cat_ru, cat_en = CATEGORIES[seed % len(CATEGORIES)]
    subject = SUBJECTS[code][(seed // 13) % 5]
    title_en = f"{cat_en} — {subject}"
    title_ru = f"{cat_ru} — {subject}"
    sku = f"{code}-{doc_index:02d}-{page_index + 1:04d}"
    model = f"QX-{code}-{doc_index:02d}{page_index + 1:04d}"
    price_cents = 5000 + seed % 150000
    material = MATERIALS[seed % len(MATERIALS)]
    color = COLORS[(seed // 7) % len(COLORS)]
    return Sample(
        sku=sku,
        model=model,
        title_en=title_en,
        title_ru=title_ru,
        brand="QIXIN",
        category_ru=cat_ru,
        price=f"{price_cents / 100:.2f}",
        currency="USD",
        width_mm=400 + seed % 900,
        height_mm=300 + (seed // 3) % 700,
        depth_mm=200 + (seed // 11) % 500,
        material=material,
        color=color,
        gtin=f"069{seed % 100000000:08d}{page_index:04d}",
        description=(
            f"{cat_en} from the QIXIN synthetic check corpus. "
            f"{material} on {color} finish, one carton per unit, orders from 10 pcs."
        ),
    )


def _make_photo(sample: Sample, quality: int) -> bytes:
    """Рисует «товарную фотографию» 3:4 и возвращает её JPEG-байты.

    Каждая подпись уникальна по SKU, поэтому JPEG'и не схлопываются в один объект
    PDF и файл набирает целевой вес. Пропорции не зависят от размера холста.
    """
    img = Image.new("RGB", (IMAGE_W, IMAGE_H), (248, 246, 242))
    draw = ImageDraw.Draw(img)
    scale = IMAGE_W / 1024.0
    font_big = _load_font(max(12, int(52 * scale)))
    font_mid = _load_font(max(10, int(34 * scale)))
    font_small = _load_font(max(8, int(24 * scale)))

    def px(value: int) -> int:
        return int(value * scale)

    # Рамка кадра и условный «объект» на однотонном фоне (студийная карточка 3:4).
    draw.rectangle([px(24), px(24), IMAGE_W - px(24), IMAGE_H - px(24)], outline=(196, 190, 180), width=max(1, px(8)))
    seed = _lcg(len(sample.sku) * 31 + sum(ord(ch) for ch in sample.sku))
    body = (128 + seed % 96, 120 + seed % 40, 96 + seed % 30)
    draw.rounded_rectangle(
        [px(180), px(420), IMAGE_W - px(180), IMAGE_H - px(320)],
        radius=px(48),
        fill=body,
        outline=(60, 60, 60),
        width=max(1, px(6)),
    )
    draw.rectangle(
        [px(260), px(560), IMAGE_W - px(260), px(760)],
        fill=(220, 214, 204),
        outline=(90, 90, 90),
        width=max(1, px(4)),
    )

    draw.text((px(64), px(60)), "QIXIN · SYNTHETIC CHECK CORPUS", fill=(40, 40, 40), font=font_small)
    draw.text((px(64), px(118)), sample.title_en[:42], fill=(20, 20, 20), font=font_mid)
    draw.text((px(64), px(170)), f"SKU {sample.sku}", fill=(70, 70, 70), font=font_mid)
    draw.text(
        (px(64), px(226)),
        f"{sample.width_mm} × {sample.height_mm} × {sample.depth_mm} mm",
        fill=(90, 90, 90),
        font=font_small,
    )
    draw.text((px(64), IMAGE_H - px(180)), sample.model, fill=(30, 30, 30), font=font_big)
    draw.text(
        (px(64), IMAGE_H - px(110)),
        f"{sample.color} / {sample.material}",
        fill=(70, 70, 70),
        font=font_small,
    )

    # Лёгкая текстура-шум делает изображение похожим на фото и даёт реальный вес
    # JPEG (~730 КБ). Без неё плоские фигуры жмутся в ~95 КБ и файл не набирает лимит.
    img = _texture(img, seed)

    buffer = io.BytesIO()
    img.save(buffer, format="JPEG", quality=quality, subsampling=0, optimize=False)
    return buffer.getvalue()


# Параметры шумовой текстуры под целевые ~730 КБ на кадр при JPEG q88.
_NOISE_ALPHA = 0.45
_NOISE_SPREAD = 38


def _texture(img: Image.Image, seed: int) -> Image.Image:
    """Детерминированная цветная шумовая текстура (быстро, без numpy).

    `random.Random(seed).randbytes` даёт поток байт на C-скорости; через `Image.point`
    он сжимается в узкий диапазон вокруг 128 и полупрозрачно накладывается на кадр.
    seed разный на каждый SKU — разные картинки не схлопываются в один объект PDF.
    """
    width, height = img.size
    raw = random.Random(seed).randbytes(width * height * 3)
    noise = Image.frombytes("RGB", img.size, raw)
    low, high = 128 - _NOISE_SPREAD, 128 + _NOISE_SPREAD
    lut = [low + (value * (high - low)) // 255 for value in range(256)]
    noise = noise.point(lut * 3)
    return Image.blend(img, noise, _NOISE_ALPHA)


def _page_text(sample: Sample, page_index: int, doc_index: int) -> str:
    """Текст страницы в формате «Поле: значение» для детерминированного извлечения карточек."""
    return "\n".join(
        (
            "Synthetic supplier price list — test data, not a real catalog",
            f"Title: {sample.title_en}",
            f"Title (RU): {sample.title_ru}",
            f"SKU: {sample.sku}",
            f"Model: {sample.model}",
            f"Brand: {sample.brand}",
            f"Category: {sample.category_ru}",
            f"Price: {sample.currency} {sample.price} / piece",
            f"Dimensions: {sample.width_mm} x {sample.height_mm} x {sample.depth_mm} mm",
            f"Material: {sample.material}",
            f"Colour: {sample.color}",
            f"GTIN: {sample.gtin}",
            f"Description: {sample.description}",
            f"Page: {page_index + 1} of {PAGES_PER_FILE} · document {doc_index + 1}",
        )
    )


def _insert_page(
    doc: pymupdf.Document,
    sample: Sample,
    *,
    page_index: int,
    doc_index: int,
    photo: bytes | None,
) -> None:
    """Добавляет страницу каталога: заголовок, поля товара и (опционально) фото."""
    page = doc.new_page(width=PAGE_W, height=PAGE_H)
    # Встроенный Unicode-шрифт нужен для кириллицы в текстовом слое (Helvetica дал бы '?').
    page.insert_font(fontname="F0", fontfile=_load_font_path())
    page.insert_text(
        (36, 48),
        "QIXIN · synthetic supplier catalog (check corpus)",
        fontname="F0",
        fontsize=11,
    )
    text = _page_text(sample, page_index, doc_index).replace("\u00a0", " ").replace("\u00ad", "-")
    page.insert_textbox(
        pymupdf.Rect(36, 62, PAGE_W - 36, 300),
        text,
        fontname="F0",
        fontsize=10,
        lineheight=1.35,
    )
    if photo is not None:
        page.insert_image(pymupdf.Rect(48, 300, PAGE_W - 48, 760), stream=photo)


def _image_page_indexes(page_count: int, share: float) -> set[int]:
    """Индексы страниц с изображением: равномерно разнесены по документу, их доля ≈ share."""
    want = round(page_count * share)
    stride = page_count / want if want else 1.0
    chosen: set[int] = set()
    cursor = 0.0
    while len(chosen) < want and cursor < page_count:
        chosen.add(int(cursor))
        cursor += stride
    return chosen


def _build_one(doc_index: int, quality: int) -> tuple[bytes, int, int]:
    """Собирает один PDF: возвращает байты, число страниц и число страниц с фото."""
    doc = pymupdf.open()
    image_pages = _image_page_indexes(PAGES_PER_FILE, IMAGE_PAGE_SHARE)
    for page_index in range(PAGES_PER_FILE):
        sample = _make_sample(doc_index, page_index)
        photo = _make_photo(sample, quality) if page_index in image_pages else None
        _insert_page(doc, sample, page_index=page_index, doc_index=doc_index, photo=photo)
    buffer = io.BytesIO()
    doc.save(buffer, deflate=True, garbage=3)
    doc.close()
    return buffer.getvalue(), PAGES_PER_FILE, len(image_pages)


def _tune_quality(doc_index: int, ceiling_bytes: int) -> tuple[bytes, int, int, int]:
    """Подбирает качество JPEG так, чтобы файл был максимально близок к лимиту, но ниже него.

    Шаг в 1: разница q87 → q88 составляет ~22 МБ на 500 страницах, поэтому грубый шаг
    (4) промахивается на десятки мегабайт. Начинаем с любимого q88 и спускаемся.
    """
    last: tuple[bytes, int, int, int] | None = None
    for quality in range(88, 39, -1):
        data, pages, image_pages = _build_one(doc_index, quality)
        last = (data, pages, image_pages, quality)
        if len(data) <= ceiling_bytes:
            return last
    assert last is not None
    return last


def main() -> None:
    parser = argparse.ArgumentParser(description="Сгенерировать тяжёлые синтетические PDF-каталоги.")
    parser.add_argument("out_dir", type=Path, help="Каталог для записи PDF.")
    parser.add_argument("--count", type=int, default=20, help="Число файлов (по умолчанию 20).")
    parser.add_argument("--start", type=int, default=0, help="Первый индекс документа (0-based).")
    parser.add_argument("--jobs", type=int, default=1, help="Сколько файлов генерировать параллельно.")
    args = parser.parse_args()

    out_dir: Path = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    # Жёсткий лимит пайплайна — MAX_FILE_MIB; держим потолок чуть ниже него.
    ceiling = int(min(TARGET_MIB_CEILING, MAX_FILE_MIB - 2.0) * 1024 * 1024)

    indexes = list(range(args.start, args.start + args.count))
    if args.jobs > 1:
        from concurrent.futures import ProcessPoolExecutor

        with ProcessPoolExecutor(max_workers=args.jobs) as pool:
            list(pool.map(_write_one, [(out_dir, i, ceiling) for i in indexes]))
    else:
        for doc_index in indexes:
            _write_one((out_dir, doc_index, ceiling))


def _write_one(task: tuple[Path, int, int]) -> None:
    """Генерирует один файл и записывает его в `out_dir`."""
    out_dir, doc_index, ceiling = task
    data, pages, image_pages, quality = _tune_quality(doc_index, ceiling)
    name = f"QIXIN-check-corpus-{doc_index + 1:02d}-{pages}p.pdf"
    target = out_dir / name
    target.write_bytes(data)
    size_mib = len(data) / 1024 / 1024
    print(
        f"{name}: {size_mib:.1f} MiB, pages={pages}, image_pages={image_pages} "
        f"({image_pages / pages:.0%}), jpeg_quality={quality}, bytes={len(data)}",
        flush=True,
    )


if __name__ == "__main__":
    main()
