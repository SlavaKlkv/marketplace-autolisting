"""Тесты checksum и spreadsheet-safe CSV (защита от formula injection)."""

import csv
from decimal import Decimal
import io

import pytest

from app.export.checksum import sha256_hex, verify_sha256
from app.export.mapping import ListingMapping, parse_mapping
from app.export.service import ExportService, csv_safe
from app.models import ProcessingJob
from tests.unit.stage6.conftest import make_card


def test_sha256_known_vector_and_verify() -> None:
    """SHA-256 стабилен и сверяется независимо от регистра hex."""
    digest = sha256_hex(b"abc")
    assert digest == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    assert verify_sha256(b"abc", digest.upper())
    assert not verify_sha256(b"abd", digest)


@pytest.mark.parametrize("prefix", ["=", "+", "-", "@", "\t", "\r", "\n"])
def test_csv_safe_prefixes_formula_triggers(prefix: str) -> None:
    """Опасные первые символы нейтрализуются апострофом."""
    assert csv_safe(f"{prefix}SUM(A1)") == f"'{prefix}SUM(A1)"


def test_csv_safe_leading_spaces_and_safe_values() -> None:
    """Пробелы перед триггером не обходят защиту; обычные значения не меняются."""
    assert csv_safe('  =HYPERLINK("http://evil")') == '\'  =HYPERLINK("http://evil")'
    assert csv_safe("Drill 500W") == "Drill 500W"
    assert csv_safe("a=b") == "a=b"
    assert csv_safe("") == ""
    assert csv_safe(None) == ""
    assert csv_safe(True) == "true"
    assert csv_safe(False) == "false"
    assert csv_safe(-5) == "-5"
    assert csv_safe(Decimal("-1.50")) == "-1.50"
    assert csv_safe(2.5) == "2.5"


def test_exported_csv_neutralizes_malicious_cells(job: ProcessingJob, mapping: ListingMapping) -> None:
    """В итоговом CSV ни одна ячейка не начинается с формульного символа."""
    evil = make_card(
        title='=cmd|" /C calc"!A0',
        extra_payload={"brand_name": "@SUM(1+1)", "manufacturer_model_code": "+1-1", "gtin": "-2"},
    )
    csv_artifact = next(a for a in ExportService().build_artifacts(job, [evil], mapping) if a.format == "CSV")
    text = csv_artifact.content.decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(text, newline="")))
    assert len(rows) == 2
    for row in rows:
        for cell in row:
            assert not cell.lstrip(" ").startswith(("=", "+", "-", "@", "\t", "\r", "\n")), cell
    header, data = rows
    assert data[header.index("title")].startswith("'=cmd")
    assert data[header.index("brand")] == "'@SUM(1+1)"


def test_csv_header_is_safe_for_hostile_mapping_targets(job: ProcessingJob) -> None:
    """Даже имена колонок из mapping проходят csv_safe."""
    mapping = parse_mapping(
        {
            "code": "hostile",
            "version": "1",
            "adapter_key": "woocommerce",
            "marketplace_id": "WOOCOMMERCE",
            "fields": [{"target": "=evil", "source": "payload.brand_name"}],
        }
    )
    built = ExportService().build_artifacts(job, [make_card()], mapping)
    header = next(a for a in built if a.format == "CSV").content.decode("utf-8-sig").splitlines()[0]
    assert "'=evil" in header.split(",")


def test_csv_has_bom_crlf_and_quotes_commas(job: ProcessingJob, mapping: ListingMapping) -> None:
    """CSV: UTF-8 BOM для Excel, CRLF, корректное квотирование запятых и кавычек."""
    card = make_card(title='Drill, "pro"')
    content = next(a for a in ExportService().build_artifacts(job, [card], mapping) if a.format == "CSV").content
    assert content.startswith(b"\xef\xbb\xbf")
    assert b"\r\n" in content
    parsed = list(csv.reader(io.StringIO(content.decode("utf-8-sig"), newline="")))
    assert parsed[1][parsed[0].index("title")] == 'Drill, "pro"'
