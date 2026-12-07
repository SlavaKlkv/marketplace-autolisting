"""Unit-тесты детерминированных SourceParser и маршрутизации."""

from pathlib import Path

import pytest

from app.errors import AppError
from app.parsers.csv_parser import CsvParser, decode_csv_bytes
from app.parsers.factory import build_parser_registry
from app.parsers.fingerprint import page_content_fingerprint
from app.parsers.image import ImageParser
from app.parsers.limits import ParserResourceLimits
from app.parsers.routing import choose_extraction_route
from app.parsers.txt import TxtParser
from app.parsers.zip_guard import open_safe_zip
from app.schemas.enums import ExtractionRoute
from app.services.catalog_profile import load_profile_file


@pytest.fixture
def limits() -> ParserResourceLimits:
    return ParserResourceLimits(max_file_size_bytes=1024 * 1024, max_pdf_pages=10)


def test_txt_and_csv_parsers(limits: ParserResourceLimits) -> None:
    """TXT и CSV сохраняют локаторы и исходный порядок."""
    txt_blocks = TxtParser(limits).parse(b"hello", mime_type="text/plain", source_name="a.txt")
    assert txt_blocks[0].source_locator.endswith("chars:0-5")

    csv_bytes = b"name,price\nA,10\nB,20\n"
    csv_blocks = CsvParser(limits).parse(csv_bytes, mime_type="text/csv", source_name="p.csv")
    assert any(b.source_locator.endswith("row=1:col=0") and b.raw_content == "A" for b in csv_blocks)


def test_csv_rejects_ambiguous_encoding_without_explicit_flag(limits: ParserResourceLimits) -> None:
    """GBK/GB18030 не угадываются без явного encoding."""
    with pytest.raises(AppError):
        decode_csv_bytes("价格".encode("gbk"))


def test_image_parser_signature(limits: ParserResourceLimits) -> None:
    """JPEG-сигнатура распознаётся; битые байты дают изолированный image_error."""
    content = b"\xff\xd8\xff" + b"\x00" * 16
    blocks = ImageParser(limits).parse(content, mime_type="image/jpeg", source_name="x.jpg")
    assert blocks[0].metadata["signature"] == "jpeg"
    assert blocks[0].metadata["extraction_route"] == "OCR_LAYOUT"
    assert blocks[0].block_type == "image_error"
    assert blocks[0].metadata["isolated"] == "true"


def test_zip_guard_rejects_too_many_members(limits: ParserResourceLimits, tmp_path: Path) -> None:
    """ZIP с чрезмерным числом членов отклоняется."""
    import zipfile

    tiny = ParserResourceLimits(
        max_file_size_bytes=limits.max_file_size_bytes,
        max_pdf_pages=1,
        max_zip_members=2,
    )
    path = tmp_path / "bomb.zip"
    with zipfile.ZipFile(path, "w") as archive:
        for index in range(5):
            archive.writestr(f"f{index}.txt", "x")
    with pytest.raises(AppError):
        open_safe_zip(path.read_bytes(), tiny)


def test_routing_and_fingerprint() -> None:
    """Маршрутизация 5.2.6 и page fingerprint детерминированы."""
    assert choose_extraction_route(mime_type="text/csv", has_text_layer=False) == ExtractionRoute.DETERMINISTIC
    assert choose_extraction_route(mime_type="application/pdf", has_text_layer=False) == ExtractionRoute.OCR_LAYOUT
    assert choose_extraction_route(mime_type="image/png", has_text_layer=False) == ExtractionRoute.OCR_LAYOUT
    fp1 = page_content_fingerprint(text="abc")
    fp2 = page_content_fingerprint(text="abc")
    assert fp1 == fp2
    assert fp1 != page_content_fingerprint(text="abd")


def test_default_catalog_profile_file() -> None:
    """Дефолтный YAML CatalogProfile валидируется контрактом."""
    path = Path(__file__).resolve().parents[1] / "fixtures" / "catalog_profiles" / "default.yaml"
    contract = load_profile_file(path)
    assert contract.code == "default"
    assert contract.config["prefers_deterministic"] is True


def test_factory_registers_mvp_mimes() -> None:
    """ParserRegistry содержит MIME всех форматов MVP."""
    registry = build_parser_registry()
    mimes = set(registry.registered_mime_types)
    assert "application/pdf" in mimes
    assert "text/csv" in mimes
    assert "image/png" in mimes
    assert "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" in mimes
