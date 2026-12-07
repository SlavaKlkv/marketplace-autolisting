# Document fixtures (Этап 3.3)

Минимальные воспроизводимые файлы для проверки детерминированных парсеров CSV/XLSX/DOCX/PPTX/TIFF/WEBP.

## Содержимое

| Путь | Назначение |
| --- | --- |
| `tables/catalog_multisheet.xlsx` | Два листа: Catalog + Prices |
| `tables/pricelist_merged_header.xlsx` | Merged header, формула, скрытая строка и скрытый лист |
| `tables/catalog_only.csv` | Отдельный файл каталога |
| `tables/pricelist_only.csv` | Отдельный прайс (`;`) |
| `tables/semicolon_ragged.csv` | Неровные строки и пустая строка |
| `office/sample.docx` | Заголовок + таблица с порядком body |
| `office/sample.pptx` | Текст, таблица и картинка |
| `images/sample.webp` | Валидный WEBP |
| `images/sample.tiff` | Многокадровый TIFF |
| `images/corrupt.tiff` | Битая сигнатура TIFF → `image_error` |

## Перегенерация

```bash
cd backend
uv run python tests/fixtures/documents/_generate.py
```
