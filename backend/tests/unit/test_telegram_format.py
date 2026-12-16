"""Unit-тесты форматирования и пагинации Telegram."""

from app.channels.telegram.constants import HELP_TEXT, START_TEXT
from app.channels.telegram_format import (
    escape_html,
    format_answer_text,
    format_progress_status_html,
    format_telegram_job_progress_html,
    html_to_plain,
    human_stage_label,
    split_telegram_html,
    telegram_status_heading,
)
from app.channels.telegram_keyboards import build_pagination_rows


def test_start_and_help_texts_split() -> None:
    assert "Marketplace AutoListing" not in START_TEXT
    assert START_TEXT.startswith("Пришлите описание товара сообщением и/или файлом до 20 МБ.")
    assert "Команды: /new · /status · /cancel · /help" in START_TEXT

    assert HELP_TEXT.startswith("<b>Marketplace AutoListing</b>")
    assert "Автоматизация обработки сообщений и файлов" in HELP_TEXT
    assert HELP_TEXT.index("/start — начать") < HELP_TEXT.index("/new — новая задача")
    assert "Команды:" not in HELP_TEXT
    assert "до 20 МБ" not in HELP_TEXT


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


def test_format_telegram_job_progress_mirrors_miniapp_card_ratio() -> None:
    line = format_telegram_job_progress_html(
        workflow_status="GENERATING_CARDS",
        percent=100,
        current_stage="card_content",
        cards_total=1,
        cards_expected=4,
    )
    assert line.startswith("25% · Создание карточек")
    assert "1/4" in line


def test_format_telegram_job_progress_hides_fake_matching_percent() -> None:
    line = format_telegram_job_progress_html(
        workflow_status="MATCHING",
        percent=100,
        current_stage=None,
    )
    assert line == "… · Сопоставление товаров"
    assert "100%" not in line


def test_format_telegram_job_progress_keeps_file_percent() -> None:
    line = format_telegram_job_progress_html(
        workflow_status="PROCESSING",
        percent=42,
        current_stage="catalog_extract",
        files_done=0,
        files_total=1,
    )
    assert line.startswith("42% · Поиск товаров")
    assert "файлы 0/1" in line


def test_format_telegram_job_progress_hides_files_line_for_text_ingest() -> None:
    line = format_telegram_job_progress_html(
        workflow_status="PROCESSING",
        percent=42,
        current_stage="catalog_extract",
        files_done=0,
        files_total=1,
        ingest_kind="text",
    )
    assert line.startswith("42% · Поиск товаров")
    assert "файлы" not in line


def test_telegram_status_heading_by_workflow() -> None:
    assert telegram_status_heading("MATCHING") == "Сопоставляю товары…"
    assert telegram_status_heading("GENERATING_CARDS") == "Собираю карточку…"
    assert telegram_status_heading("PROCESSING") == "Обрабатываю файлы…"
    assert telegram_status_heading("PROCESSING", ingest_kind="text") == "Обрабатываю текст…"
    assert telegram_status_heading("PROCESSING", ingest_kind="file") == "Обрабатываю файлы…"


def test_human_approval_label_maps_pending() -> None:
    from app.channels.telegram_format import human_approval_label

    assert human_approval_label("PENDING") == "На проверке"
    assert human_approval_label("APPROVED") == "Одобрено"
    assert human_approval_label(None) == "—"
