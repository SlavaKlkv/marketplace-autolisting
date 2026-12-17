"""Клавиатуры Telegram-бота: Reply, Inline, WebApp и пагинация списков."""

from __future__ import annotations

from uuid import UUID

from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
    WebAppInfo,
)
from aiogram.utils.keyboard import InlineKeyboardBuilder

from app.channels.telegram_format import truncate_label

CARDS_PAGE_SIZE = 6
CLAR_PAGE_SIZE = 5
EXPORT_PAGE_SIZE = 5

BTN_NEW_JOB = "Новая задача"
BTN_STATUS = "Статус"


def short_job_id(job_id: UUID | str) -> str:
    """Короткий id для callback_data (≤ 64 байт на всю строку)."""
    return str(job_id).replace("-", "")[:8]


def webapp_url(
    base_url: str,
    *,
    job_id: UUID | str | None = None,
    view: str | None = None,
    card_id: UUID | str | None = None,
) -> str:
    """Собирает URL Mini App с контекстом job/view/card."""
    root = base_url.rstrip("/")
    params: list[str] = []
    if job_id is not None:
        params.append(f"job_id={job_id}")
    if view:
        params.append(f"view={view}")
    if card_id is not None:
        params.append(f"card_id={card_id}")
    if not params:
        return root
    return f"{root}?{'&'.join(params)}"


def main_reply_keyboard() -> ReplyKeyboardMarkup:
    """Постоянная Reply-клавиатура: новая задача и статус (без Mini App).

    Вход в Mini App — через Menu Button «App» и контекстные inline-кнопки
    в сообщениях (карточка / загрузка), а не дублем в нижнем меню.
    """
    rows: list[list[KeyboardButton]] = [
        [KeyboardButton(text=BTN_NEW_JOB), KeyboardButton(text=BTN_STATUS)],
    ]
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True, is_persistent=True)


def build_pagination_rows(prefix: str, page: int, total_pages: int) -> list[list[InlineKeyboardButton]]:
    """Строит ряды пагинации: стрелки и нумерацию при total_pages > 2 (канон ent_docs)."""
    if total_pages <= 1:
        return []
    page = max(0, min(page, total_pages - 1))
    rows: list[list[InlineKeyboardButton]] = []
    nav_row: list[InlineKeyboardButton] = []
    if page > 0:
        nav_row.append(InlineKeyboardButton(text="⬅️", callback_data=f"{prefix}:{page - 1}"))
    if page + 1 < total_pages:
        nav_row.append(InlineKeyboardButton(text="➡️", callback_data=f"{prefix}:{page + 1}"))
    if nav_row:
        rows.append(nav_row)
    if total_pages > 2:
        if total_pages <= 7:
            num_row = [
                InlineKeyboardButton(
                    text=f"· {idx + 1} ·" if idx == page else str(idx + 1),
                    callback_data=f"{prefix}:{idx}",
                )
                for idx in range(total_pages)
            ]
        else:
            start = max(1, min(page - 2, total_pages - 6))
            end = min(total_pages - 1, start + 5)
            indices = [0, *range(start, end), total_pages - 1]
            num_row = []
            for idx in indices:
                if idx == page:
                    label = f"· {idx + 1} ·"
                elif idx == 0 and start > 1:
                    label = "1 …"
                elif idx == total_pages - 1 and end < total_pages - 1:
                    label = f"… {total_pages}"
                else:
                    label = str(idx + 1)
                num_row.append(InlineKeyboardButton(text=label, callback_data=f"{prefix}:{idx}"))
        rows.append(num_row)
    return rows


def product_confirm_keyboard(token: str) -> InlineKeyboardMarkup:
    """Один уточняющий вопрос: товар или нет."""
    builder = InlineKeyboardBuilder()
    builder.button(text="Да, оформить карточку", callback_data=f"intent:yes:{token}")
    builder.button(text="Нет", callback_data=f"intent:no:{token}")
    builder.adjust(1)
    return builder.as_markup()


def field_role_keyboard(token: str) -> InlineKeyboardMarkup:
    """Уточнение роли числа: цена, артикул или не учитывать."""
    builder = InlineKeyboardBuilder()
    builder.button(text="Цена", callback_data=f"clarify:field:price:{token}")
    builder.button(text="Артикул", callback_data=f"clarify:field:sku:{token}")
    builder.button(text="Не учитывать", callback_data=f"clarify:field:skip:{token}")
    builder.adjust(2, 1)
    return builder.as_markup()


def pipeline_clarify_keyboard(token: str, labels: list[str]) -> InlineKeyboardMarkup:
    """Кнопки ответа на pipeline-уточнение (индекс варианта в callback)."""
    builder = InlineKeyboardBuilder()
    for idx, label in enumerate(labels[:8]):
        builder.button(text=truncate_label(label, max_len=48), callback_data=f"pcq:{token}:{idx}")
    builder.adjust(1)
    return builder.as_markup()


def miniapp_upload_keyboard(base_url: str, job_id: UUID | str) -> InlineKeyboardMarkup:
    """Кнопка Web App: загрузка файлов в конкретный job."""
    builder = InlineKeyboardBuilder()
    builder.button(
        text="Загрузить файлы",
        web_app=WebAppInfo(url=webapp_url(base_url, job_id=job_id, view="upload")),
    )
    return builder.as_markup()


def status_cancel_keyboard(job_short: str) -> InlineKeyboardMarkup:
    """Кнопка отмены на статусном сообщении."""
    builder = InlineKeyboardBuilder()
    builder.button(text="Отменить", callback_data=f"job:{job_short}:cancel")
    return builder.as_markup()


def cards_list_keyboard(
    *,
    job_short: str,
    items: list[tuple[str, str]],
    page: int,
    total_pages: int,
) -> InlineKeyboardMarkup:
    """Список карточек страницы + пагинация. items: (card_short, label)."""
    rows: list[list[InlineKeyboardButton]] = [
        [InlineKeyboardButton(text=truncate_label(label), callback_data=f"card:{card_short}:open")]
        for card_short, label in items
    ]
    rows.extend(build_pagination_rows(f"job:{job_short}:cards", page, total_pages))
    return InlineKeyboardMarkup(inline_keyboard=rows)


def card_actions_keyboard(
    *,
    card_short: str,
    job_short: str,
    webapp_base: str | None = None,
    job_id: UUID | str | None = None,
    card_id: UUID | str | None = None,
    can_approve: bool = True,
    can_export: bool = False,
    can_publish: bool = False,
) -> InlineKeyboardMarkup:
    """Контекстные действия по карточке — только доступные."""
    rows: list[list[InlineKeyboardButton]] = []
    if can_approve:
        rows.append(
            [
                InlineKeyboardButton(text="Одобрить", callback_data=f"card:{card_short}:approve"),
                InlineKeyboardButton(text="Отклонить", callback_data=f"card:{card_short}:reject"),
            ]
        )
    rows.append(
        [
            InlineKeyboardButton(text="Править", callback_data=f"card:{card_short}:edit"),
            InlineKeyboardButton(text="К списку", callback_data=f"job:{job_short}:cards:0"),
        ]
    )
    extra: list[InlineKeyboardButton] = []
    if can_export:
        extra.append(InlineKeyboardButton(text="Экспорт", callback_data=f"job:{job_short}:export"))
    if can_publish:
        extra.append(
            InlineKeyboardButton(
                text="Опубликовать в магазин",
                callback_data=f"card:{card_short}:publish",
            )
        )
    if extra:
        rows.append(extra)
    if webapp_base and job_id is not None:
        # Подпись — что открываем; иконку Mini App ставит клиент у web_app-кнопки.
        miniapp_label = "Открыть карточку" if card_id is not None else "Открыть задачу"
        rows.append(
            [
                InlineKeyboardButton(
                    text=miniapp_label,
                    web_app=WebAppInfo(
                        url=webapp_url(webapp_base, job_id=job_id, card_id=card_id),
                    ),
                )
            ]
        )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def edit_fields_keyboard(card_short: str) -> InlineKeyboardMarkup:
    """Выбор поля для правки в чате."""
    builder = InlineKeyboardBuilder()
    builder.button(text="Название", callback_data=f"card:{card_short}:edit:title")
    builder.button(text="Цена", callback_data=f"card:{card_short}:edit:price")
    builder.button(text="Описание", callback_data=f"card:{card_short}:edit:description")
    builder.button(text="Свободный текст", callback_data=f"card:{card_short}:edit:free")
    builder.button(text="Отмена", callback_data=f"card:{card_short}:open")
    builder.adjust(2, 2, 1)
    return builder.as_markup()


def read_more_keyboard(token: str) -> InlineKeyboardMarkup:
    """Кнопка «Подробнее» для хвоста длинного HTML."""
    builder = InlineKeyboardBuilder()
    builder.button(text="Подробнее", callback_data=f"nav:more:{token}")
    return builder.as_markup()
