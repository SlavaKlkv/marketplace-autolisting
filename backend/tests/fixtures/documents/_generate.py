"""Генератор минимальных бинарных fixtures для Этапа 3.3.

Запуск из `backend/`:

```bash
uv run python tests/fixtures/documents/_generate.py
```
"""

from __future__ import annotations

from io import BytesIO
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def _write_tables() -> None:
    from openpyxl import Workbook

    tables = ROOT / "tables"
    tables.mkdir(parents=True, exist_ok=True)

    # Многолистный каталог + прайс
    catalog = Workbook()
    sheet = catalog.active
    assert sheet is not None
    sheet.title = "Catalog"
    sheet.append(["SKU", "Name", "Color"])
    sheet.append(["A-1", "Widget", "Red"])
    sheet.append(["A-2", "Gadget", "Blue"])
    prices = catalog.create_sheet("Prices")
    prices.append(["SKU", "Price", "Currency"])
    prices.append(["A-1", 10.5, "USD"])
    prices.append(["A-2", 20, "USD"])
    catalog.save(tables / "catalog_multisheet.xlsx")

    # Merged header + формулы + скрытая строка/лист
    merged = Workbook()
    main = merged.active
    assert main is not None
    main.title = "Offer"
    main.merge_cells("A1:C1")
    main["A1"] = "Product Offer Header"
    main["A2"] = "SKU"
    main["B2"] = "Qty"
    main["C2"] = "Total"
    main["A3"] = "X-1"
    main["B3"] = 2
    main["C3"] = "=B3*5"
    main["A4"] = "HIDDEN"
    main["B4"] = 99
    main.row_dimensions[4].hidden = True
    hidden = merged.create_sheet("HiddenPrices")
    hidden.sheet_state = "hidden"
    hidden.append(["SKU", "Price"])
    hidden.append(["X-1", 12])
    merged.save(tables / "pricelist_merged_header.xlsx")

    # Отдельные CSV: каталог и прайс + ragged semicolon
    (tables / "catalog_only.csv").write_text(
        "sku,name,color\nA-1,Widget,Red\nA-2,Gadget,Blue\n",
        encoding="utf-8",
    )
    (tables / "pricelist_only.csv").write_text(
        "sku;price;currency\nA-1;10.5;USD\nA-2;20;USD\n",
        encoding="utf-8",
    )
    (tables / "semicolon_ragged.csv").write_text(
        "sku;name;price\nA-1;Widget;10\nA-2;Gadget\n\nA-3;Extra;30;bonus\n",
        encoding="utf-8",
    )


def _write_office() -> None:
    from docx import Document
    from PIL import Image
    from pptx import Presentation
    from pptx.util import Inches

    office = ROOT / "office"
    office.mkdir(parents=True, exist_ok=True)

    document = Document()
    document.add_heading("Catalog Sample", level=1)
    document.add_paragraph("Intro paragraph before table.")
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "SKU"
    table.cell(0, 1).text = "Name"
    table.cell(1, 0).text = "D-1"
    table.cell(1, 1).text = "Demo"
    document.add_paragraph("Closing paragraph after table.")
    document.save(str(office / "sample.docx"))

    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[5])
    box = slide.shapes.add_textbox(Inches(0.5), Inches(0.5), Inches(4), Inches(1))
    box.text_frame.text = "PPTX Catalog"
    table_shape = slide.shapes.add_table(2, 2, Inches(0.5), Inches(1.5), Inches(4), Inches(1.5)).table
    table_shape.cell(0, 0).text = "SKU"
    table_shape.cell(0, 1).text = "Name"
    table_shape.cell(1, 0).text = "P-1"
    table_shape.cell(1, 1).text = "Item"

    png_buf = BytesIO()
    Image.new("RGB", (32, 24), color=(20, 120, 200)).save(png_buf, format="PNG")
    png_buf.seek(0)
    slide.shapes.add_picture(png_buf, Inches(5), Inches(1), width=Inches(1.5))
    presentation.save(str(office / "sample.pptx"))


def _write_images() -> None:
    from PIL import Image

    images = ROOT / "images"
    images.mkdir(parents=True, exist_ok=True)

    Image.new("RGB", (48, 32), color=(200, 40, 40)).save(images / "sample.webp", format="WEBP")

    frame1 = Image.new("RGB", (40, 30), color=(10, 10, 10))
    frame2 = Image.new("RGB", (40, 30), color=(240, 240, 240))
    frame1.save(
        images / "sample.tiff",
        format="TIFF",
        save_all=True,
        append_images=[frame2],
    )
    (images / "corrupt.tiff").write_bytes(b"II*\x00" + b"\x00" * 8)


def main() -> None:
    _write_tables()
    _write_office()
    _write_images()
    print(f"fixtures written under {ROOT}")


if __name__ == "__main__":
    main()
