"""Unit-тесты форматирования и пагинации Telegram."""

from app.channels.telegram_format import (
    escape_html,
    format_answer_text,
    format_progress_status_html,
    html_to_plain,
    human_stage_label,
    split_telegram_html,
)
from app.channels.telegram_keyboards import build_pagination_rows


def test_escape_html_keeps_quotes() -> None:
    assert escape_html('a <b> & "q"') == 'a &lt;b&gt; &amp; "q"'


def test_split_telegram_html_short() -> None:
    assert split_telegram_html("hello") == ["hello"]


def test_split_telegram_html_respects_limit() -> None:
    parts = split_telegram_html("para1\n\n" + ("x" * 50), limit=20)
    assert len(parts) >= 2
    assert all(len(part) <= 20 for part in parts)


def test_html_to_plain_strips_tags() -> None:
    assert "bold" in html_to_plain("<b>bold</b>")


def test_format_answer_text_heading() -> None:
    html = format_answer_text("# Title\n\nBody")
    assert "<b>" in html
    assert "Body" in html


def test_build_pagination_rows_single_page() -> None:
    assert build_pagination_rows("job:abc:cards", 0, 1) == []


def test_build_pagination_rows_two_pages_arrows_only() -> None:
    rows = build_pagination_rows("job:abc:cards", 0, 2)
    assert len(rows) == 1
    assert rows[0][0].text == "➡️"
    assert rows[0][0].callback_data == "job:abc:cards:1"


def test_build_pagination_rows_many_pages_numbers() -> None:
    rows = build_pagination_rows("job:abc:cards", 1, 4)
    assert len(rows) == 2
    assert any(btn.text.startswith("·") for btn in rows[1])


def test_human_stage_label_maps_pipeline_and_workflow() -> None:
    assert human_stage_label("card_content") == "Создание карточек"
    assert human_stage_label("READY_FOR_REVIEW") == "Готово к проверке"
    assert human_stage_label(None) == "—"
    assert human_stage_label("unknown_stage_xyz") == "unknown_stage_xyz"


def test_format_progress_status_html_uses_human_label() -> None:
    line = format_progress_status_html(percent=100, stage="card_content")
    assert line == "100% · Создание карточек"
    assert "card_content" not in line


def test_human_approval_label_maps_pending() -> None:
    from app.channels.telegram_format import human_approval_label

    assert human_approval_label("PENDING") == "На проверке"
    assert human_approval_label("APPROVED") == "Одобрено"
    assert human_approval_label(None) == "—"
