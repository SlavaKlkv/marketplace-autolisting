"""Форматирование сообщений для Telegram Bot API (HTML)."""

from __future__ import annotations

import html
import re

TELEGRAM_MESSAGE_LIMIT = 4096
# Ширина «удобного» пузыря на телефоне (~половина–¾ контентной колонки).
# Короткие title/SKU без подложки сжимают и текст, и inline-клавиатуру в столбик слева.
TELEGRAM_MIN_BUBBLE_WIDTH = 36
# Figure space: ширина цифры; Telegram не схлопывает и обычно не обрезает как trailing ASCII-space.
_FIGURE_SPACE = "\u2007"
_ZWSP = "\u200b"
_TAG_RE = re.compile(r"<[^>]+>")
_MULTISPACE_RE = re.compile(r"[ \t]+\n")
_MARKDOWN_BOLD_RE = re.compile(r"\*\*(?=\S)(.+?\S)\*\*|__(?=\S)(.+?\S)__")
_MARKDOWN_ITALIC_RE = re.compile(r"(?<!\w)\*(?=\S)([^*\n]+?\S)\*(?!\w)|(?<!\w)_(?=\S)([^_\n]+?\S)_(?!\w)")
_MARKDOWN_CODE_RE = re.compile(r"`([^`\n]+)`")
_MARKDOWN_LINK_RE = re.compile(r"\[([^\]\n]+)\]\((https?://[^\s)]+)\)")
_UNORDERED_LIST_ITEM_RE = re.compile(r"^(\s*)(?:[-*•])\s+(.*\S)\s*$")
_ORDERED_LIST_ITEM_RE = re.compile(r"^(\s*)(\d+)[.)]\s+(.*\S)\s*$")
_HEADING_RE = re.compile(r"^#{1,4}\s+(.*\S)\s*$")
_BLOCKQUOTE_RE = re.compile(r"^>\s?(.*)$")
_HR_RE = re.compile(r"^(?:---+|\*\*\*+|___+)\s*$")
_CODE_FENCE_RE = re.compile(r"^```[a-zA-Z0-9_-]*\s*$")


def escape_html(text: str) -> str:
    """Экранирует текст для Telegram HTML без изменения кавычек в атрибутах."""
    return html.escape(text, quote=False)


def ensure_telegram_width(html_text: str, min_width: int = TELEGRAM_MIN_BUBBLE_WIDTH) -> str:
    """Гарантирует минимальную ширину пузыря Telegram по самой длинной строке.

    Клиент считает ширину по контенту: короткий title вроде «111111» и
    «без описания» оставляют карточку и кнопки нестандартно узкими. Подложка из
    figure space дописывается в конец самой длинной строки — не в хвост всего
    сообщения: короткая последняя строка («0/1») + длинный pad переносятся и
    дают высокий «пустой» низ над inline-кнопкой.
    """
    cleaned = html_text.rstrip()
    if not cleaned or min_width <= 0:
        return cleaned
    plain = html_to_plain(cleaned)
    plain_lines = plain.splitlines() or [""]
    longest = max((len(line) for line in plain_lines), default=0)
    if longest >= min_width:
        return cleaned
    pad_len = min_width - longest
    if pad_len <= 0:
        return cleaned
    pad = f"{_ZWSP}{_FIGURE_SPACE * pad_len}{_ZWSP}"
    html_lines = cleaned.split("\n")
    # Индекс самой длинной plain-строки совпадает с HTML-строкой для наших статусов.
    target_idx = max(range(len(plain_lines)), key=lambda i: len(plain_lines[i]))
    if target_idx >= len(html_lines):
        return f"{cleaned}{pad}"
    html_lines[target_idx] = f"{html_lines[target_idx]}{pad}"
    return "\n".join(html_lines)


def format_answer_text(text: str) -> str:
    """Готовит произвольный текст к чтению в Telegram: заголовки, списки, цитаты, код."""
    normalized = text.replace("\r\n", "\n").strip()
    if not normalized:
        return ""
    lines = normalized.split("\n")
    blocks: list[str] = []
    paragraph_lines: list[str] = []
    index = 0

    def flush_paragraph() -> None:
        if paragraph_lines:
            blocks.append(_format_inline("\n".join(paragraph_lines)))
            paragraph_lines.clear()

    while index < len(lines):
        line = lines[index].rstrip()
        trimmed = line.strip()

        if not trimmed:
            flush_paragraph()
            index += 1
            continue

        if _CODE_FENCE_RE.match(trimmed):
            flush_paragraph()
            index += 1
            code_lines: list[str] = []
            while index < len(lines) and not _CODE_FENCE_RE.match(lines[index].strip()):
                code_lines.append(lines[index])
                index += 1
            if index < len(lines):
                index += 1
            blocks.append(f"<pre>{escape_html(chr(10).join(code_lines))}</pre>")
            continue

        heading_match = _HEADING_RE.match(trimmed)
        if heading_match is not None:
            flush_paragraph()
            blocks.append(f"<b>{_format_inline(heading_match.group(1))}</b>")
            index += 1
            continue

        if _HR_RE.match(trimmed):
            flush_paragraph()
            blocks.append("———")
            index += 1
            continue

        if _BLOCKQUOTE_RE.match(trimmed):
            flush_paragraph()
            quote_lines: list[str] = []
            while index < len(lines):
                q_match = _BLOCKQUOTE_RE.match(lines[index].strip())
                if q_match is None:
                    break
                quote_lines.append(q_match.group(1))
                index += 1
            blocks.append(f"<blockquote>{_format_inline(chr(10).join(quote_lines))}</blockquote>")
            continue

        if _match_list_line(line) is not None:
            flush_paragraph()
            list_lines: list[str] = []
            while index < len(lines):
                item = _match_list_line(lines[index].rstrip())
                if item is None:
                    break
                indent_level = min(len(item[0]) // 2, 3)
                prefix = "  " * indent_level
                marker = f"{item[1]}." if item[1] is not None else "•"
                list_lines.append(f"{prefix}{marker} {_format_inline(item[2])}")
                index += 1
            blocks.append("\n".join(list_lines))
            continue

        paragraph_lines.append(line)
        index += 1

    flush_paragraph()
    return "\n\n".join(part for part in blocks if part)


def _match_list_line(line: str) -> tuple[str, str | None, str] | None:
    unordered = _UNORDERED_LIST_ITEM_RE.match(line)
    if unordered is not None:
        return unordered.group(1), None, unordered.group(2)
    ordered = _ORDERED_LIST_ITEM_RE.match(line)
    if ordered is not None:
        return ordered.group(1), ordered.group(2), ordered.group(3)
    return None


def _format_inline_plain(text: str) -> str:
    code_placeholders: list[str] = []

    def replace_code(match: re.Match[str]) -> str:
        code_placeholders.append(f"<code>{escape_html(match.group(1))}</code>")
        return f"\x00CODE{len(code_placeholders) - 1}\x00"

    escaped = escape_html(_MARKDOWN_CODE_RE.sub(replace_code, text))
    escaped = _MARKDOWN_BOLD_RE.sub(lambda m: f"<b>{m.group(1) or m.group(2)}</b>", escaped)
    escaped = _MARKDOWN_ITALIC_RE.sub(lambda m: f"<i>{m.group(1) or m.group(2)}</i>", escaped)
    for idx, code_html in enumerate(code_placeholders):
        escaped = escaped.replace(f"\x00CODE{idx}\x00", code_html)
    return escaped


def _format_inline(text: str) -> str:
    parts: list[str] = []
    cursor = 0
    for match in _MARKDOWN_LINK_RE.finditer(text):
        start, end = match.span()
        if start > cursor:
            parts.append(_format_inline_plain(text[cursor:start]))
        label = _format_inline_plain(match.group(1))
        href = html.escape(match.group(2), quote=True)
        parts.append(f'<a href="{href}">{label}</a>')
        cursor = end
    if cursor < len(text):
        parts.append(_format_inline_plain(text[cursor:]))
    return "".join(parts)


def split_telegram_html(text: str, limit: int = TELEGRAM_MESSAGE_LIMIT) -> list[str]:
    """Делит HTML по абзацам/строкам, не разрывая незакрытые теги без необходимости."""
    cleaned = _MULTISPACE_RE.sub("\n", text.strip())
    if not cleaned:
        return []
    if len(cleaned) <= limit:
        return [cleaned]

    chunks: list[str] = []
    remaining = cleaned
    while remaining:
        if len(remaining) <= limit:
            chunks.append(remaining)
            break
        window = remaining[:limit]
        split_at = _find_split(window)
        if split_at <= 0:
            split_at = _find_split(window, allow_spaces=True)
        if split_at <= 0:
            split_at = limit
        piece = remaining[:split_at].rstrip()
        if not piece:
            piece = remaining[:limit]
            split_at = len(piece)
        chunks.append(piece)
        remaining = remaining[split_at:].lstrip()
    return chunks


def html_to_plain(text: str) -> str:
    """Упрощённый fallback без разметки при ошибке ParseMode."""
    plain = text.replace("<br>", "\n").replace("<br/>", "\n").replace("<br />", "\n")
    plain = re.sub(r"</p>\s*<p>", "\n\n", plain, flags=re.IGNORECASE)
    plain = _TAG_RE.sub("", plain)
    return html.unescape(plain)


def _find_split(window: str, *, allow_spaces: bool = False) -> int:
    if ">" in window and window.rfind("<") > window.rfind(">"):
        window = window[: window.rfind("<")]
    for separator in ("\n\n", "\n"):
        index = window.rfind(separator)
        if index > 0:
            return index + len(separator)
    if allow_spaces:
        index = window.rfind(" ")
        if index > 0:
            return index + 1
    return 0


def truncate_label(text: str, max_len: int = 48) -> str:
    """Обрезает подпись кнопки до лимита Telegram."""
    cleaned = " ".join(text.split())
    if len(cleaned) <= max_len:
        return cleaned
    return cleaned[: max_len - 1].rstrip() + "…"


# Человекочитаемые лейблы этапов пайплайна (как во frontend statuses.ts).
_STAGE_LABELS_RU: dict[str, str] = {
    "source_parse": "Чтение файла",
    "catalog_extract": "Поиск товаров",
    "product_structuring": "Структурирование товаров",
    "product_matching": "Сопоставление товаров",
    "web_enrichment": "Обогащение из сети",
    "card_content": "Создание карточек",
}

_WORKFLOW_LABELS_RU: dict[str, str] = {
    "DRAFT": "Черновик",
    "AWAITING_UPLOAD": "Ожидает загрузки",
    "SCANNING": "Проверка файлов",
    "PROCESSING": "Идёт обработка",
    "RETRYING_FILES": "Повтор файлов",
    "MATCHING": "Сопоставление товаров",
    "WEB_ENRICHMENT": "Обогащение из сети",
    "GENERATING_CARDS": "Создание карточек",
    "PAUSED": "Пауза",
    "AWAITING_CLARIFICATION": "Нужно уточнение",
    "AWAITING_AI_DECISION": "Ожидает решение AI",
    "READY_FOR_REVIEW": "Готово к проверке",
    "PARTIALLY_APPROVED": "Частично одобрено",
    "APPROVED": "Одобрено",
    "EXPORTING": "Экспорт",
    "DONE": "Завершено",
    "FAILED": "Не удалось обработать",
    "CANCELLED": "Отменено",
}


_APPROVAL_LABELS_RU: dict[str, str] = {
    "PENDING": "На проверке",
    "APPROVED": "Одобрено",
    "REJECTED": "Отклонено",
}


def human_stage_label(stage: str | None) -> str:
    """Переводит технический код этапа или workflow в короткую русскую подпись."""
    if not stage:
        return "—"
    key = str(stage).strip()
    if not key:
        return "—"
    return _STAGE_LABELS_RU.get(key) or _WORKFLOW_LABELS_RU.get(key) or key


def human_approval_label(status: str | None) -> str:
    """Человекочитаемый статус согласования карточки (не PENDING/APPROVED)."""
    if not status:
        return "—"
    key = str(status).strip().upper()
    return _APPROVAL_LABELS_RU.get(key) or str(status).strip()


def format_progress_status_html(*, percent: int | float | str, stage: str | None) -> str:
    """Строка прогресса для статус-сообщения: «42% · Создание карточек»."""
    try:
        pct = int(percent)
    except TypeError, ValueError:
        pct = 0
    label = human_stage_label(stage)
    return f"{pct}% · {escape_html(label)}"


_INDETERMINATE_WORKFLOWS = frozenset({"MATCHING", "WEB_ENRICHMENT"})
_CARD_PROGRESS_WORKFLOWS = frozenset({"GENERATING_CARDS", "AWAITING_AI_DECISION"})


def normalize_telegram_ingest_kind(value: object | None) -> str | None:
    """Нормализует вид входа из чата: text | file."""
    if value is None:
        return None
    kind = str(value).strip().lower()
    if kind in {"text", "file"}:
        return kind
    return None


def telegram_status_heading(
    workflow_status: str | None,
    *,
    ingest_kind: object | None = None,
) -> str:
    """Заголовок status-сообщения по этапу пайплайна (как шапка Mini App)."""
    status = (workflow_status or "").strip().upper()
    kind = normalize_telegram_ingest_kind(ingest_kind)
    if status in _CARD_PROGRESS_WORKFLOWS:
        return "Собираю карточку…"
    if status == "MATCHING":
        return "Сопоставляю товары…"
    if status == "WEB_ENRICHMENT":
        return "Обогащаю данные…"
    if status == "RETRYING_FILES":
        return "Повторяю файлы…"
    if status in {"SCANNING", "PROCESSING", "PENDING", "RUNNING"}:
        if kind == "text":
            return "Обрабатываю текст…"
        return "Обрабатываю файлы…"
    if status == "AWAITING_CLARIFICATION":
        return "Нужно уточнение…"
    if status == "PAUSED":
        return "Пауза…"
    return "Собираю карточку…"


def format_telegram_job_progress_html(
    *,
    workflow_status: str,
    percent: int | float | str,
    current_stage: str | None,
    cards_total: int = 0,
    cards_expected: int = 0,
    files_done: int = 0,
    files_total: int = 0,
    retry_files_done: int = 0,
    retry_files_total: int = 0,
    ingest_kind: object | None = None,
) -> str:
    """Прогресс для чата: та же семантика, что у Mini App JobProgressHeader.

    Backend для MATCHING/GENERATING_CARDS отдаёт percent=100 (файловый пайплайн
    завершён). Mini App пересчитывает создание карточек по cards_total/expected и
    прячет бар на MATCHING — здесь зеркалим это в текст статус-сообщения.
    """
    status = (workflow_status or "").strip().upper()
    kind = normalize_telegram_ingest_kind(ingest_kind)
    try:
        raw_percent = int(percent)
    except TypeError, ValueError:
        raw_percent = 0

    if status in _CARD_PROGRESS_WORKFLOWS:
        label = human_stage_label("GENERATING_CARDS")
        if cards_expected > 0:
            pct = min(100, max(0, round(100 * cards_total / cards_expected)))
            return f"{pct}% · {escape_html(label)}\n<code>{cards_total}/{cards_expected}</code>"
        return f"… · {escape_html(label)}"

    if status in _INDETERMINATE_WORKFLOWS:
        return f"… · {escape_html(human_stage_label(status))}"

    if status == "RETRYING_FILES":
        line = f"{raw_percent}% · {escape_html(human_stage_label(status))}"
        if retry_files_total > 0:
            line += f"\nфайлы {retry_files_done}/{retry_files_total}"
        return line

    stage_key = current_stage or status
    line = f"{raw_percent}% · {escape_html(human_stage_label(stage_key))}"
    # Текст из чата кладётся как один .txt — не пишем «файлы N/M».
    if status in {"PROCESSING", "SCANNING"} and files_total > 0 and kind != "text":
        line += f"\nфайлы {files_done}/{files_total}"
    return line
