"""Unit-покрытие session/send/keyboards/notifier/card_ops для chat-first Telegram."""

from __future__ import annotations

from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any, cast
from uuid import uuid4

from aiogram.exceptions import TelegramBadRequest
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.channels.chat_card_ops import (
    apply_freeform_edit,
    cards_page,
    job_status_html,
    list_job_cards,
    preview_card,
)
from app.channels.chat_intent import TextIntent, classify_text
from app.channels.telegram_format import (
    ensure_telegram_width,
    format_answer_text,
    split_telegram_html,
    truncate_label,
)
from app.channels.telegram_keyboards import (
    BTN_NEW_JOB,
    BTN_STATUS,
    build_pagination_rows,
    card_actions_keyboard,
    cards_list_keyboard,
    edit_fields_keyboard,
    main_reply_keyboard,
    product_confirm_keyboard,
    read_more_keyboard,
    short_job_id,
    status_cancel_keyboard,
    webapp_url,
)
from app.channels.telegram_notifier import bind_telegram_status, extract_listing_links, maybe_notify_from_worker
from app.channels.telegram_send import delete_message_quiet, safe_edit_html, send_html, send_photo_html
from app.channels.telegram_session import ChatSessionStore, short_job_matches
from app.config import Settings
from app.errors import AppError
from app.models import Base, ProcessingJob, ProductCard
from app.schemas.enums import ApprovalStatus, ProcessingOutcome, WorkflowStatus


@pytest.fixture
def session() -> Iterator[Session]:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    with factory() as db:
        yield db
    engine.dispose()


def test_classify_command_and_empty() -> None:
    assert classify_text("/status") == TextIntent.COMMAND
    assert classify_text("   ") == TextIntent.NOISE
    assert classify_text("коротко") == TextIntent.NOISE
    long_ambiguous = "это довольно длинное сообщение без явных признаков товара и sku"
    assert classify_text(long_ambiguous) == TextIntent.AMBIGUOUS


def test_format_markdown_blocks_and_truncate() -> None:
    html = format_answer_text(
        "# H\n\n```\ncode\n```\n\n---\n\n> quote\n\n- a\n1. b\n\n**bold** and `x` and [l](https://ex.com)"
    )
    assert "<pre>" in html
    assert "<blockquote>" in html
    assert "<b>" in html
    assert truncate_label("a" * 80, max_len=20).endswith("…")
    assert split_telegram_html("") == []
    assert len(split_telegram_html("word " * 30, limit=40)) >= 2


def test_keyboards_and_webapp_url() -> None:
    job_id = uuid4()
    card_id = uuid4()
    assert webapp_url("https://app.example/") == "https://app.example"
    assert "card_id=" in webapp_url("https://app.example", job_id=job_id, card_id=card_id)
    reply = main_reply_keyboard()
    flat_reply = [btn.text for row in reply.keyboard for btn in row]
    assert flat_reply == [BTN_NEW_JOB, BTN_STATUS]
    assert all(btn.web_app is None for row in reply.keyboard for btn in row)
    assert product_confirm_keyboard("tok").inline_keyboard
    assert status_cancel_keyboard("abcd1234").inline_keyboard
    assert edit_fields_keyboard("cardshort").inline_keyboard
    assert read_more_keyboard("abcd").inline_keyboard
    markup = cards_list_keyboard(
        job_short="jobshort",
        items=[("c1", "Title one"), ("c2", "Title two")],
        page=0,
        total_pages=3,
    )
    assert len(markup.inline_keyboard) >= 2
    actions = card_actions_keyboard(
        card_short="c1",
        job_short="j1",
        webapp_base="https://app.example",
        job_id=job_id,
        card_id=card_id,
        can_export=True,
        can_publish=True,
    )
    flat = [btn.text for row in actions.inline_keyboard for btn in row]
    assert "Экспорт" in flat and "Опубликовать в магазин" in flat
    assert "Открыть карточку" in flat
    assert "Открыть в Mini App" not in flat
    card_btn = next(btn for row in actions.inline_keyboard for btn in row if btn.text == "Открыть карточку")
    assert card_btn.web_app is not None
    assert f"card_id={card_id}" in card_btn.web_app.url
    assert short_job_id(job_id) == str(job_id).replace("-", "")[:8]


def test_ensure_telegram_width_pads_short_html() -> None:
    short = "<b>111111</b>\nSKU: <code>111111</code> · Цена: —\nСтатус: На проверке\n\n<i>без описания</i>"
    padded = ensure_telegram_width(short)
    # Подложка на самой длинной строке — без отдельной пустой строки и без pad на коротком хвосте.
    assert "\n\u2007" not in padded
    assert "\u2007" in padded
    assert "Цена: —\u200b" in padded
    assert "Статус: На проверке" in padded
    assert padded.endswith("<i>без описания</i>")
    assert ensure_telegram_width(padded) == padded
    long_line = "<b>" + ("Товар " * 12).strip() + "</b>"
    assert ensure_telegram_width(long_line) == long_line


def test_ensure_telegram_width_pads_longest_line_not_short_tail() -> None:
    """Короткий хвост «0/1» не должен получать pad — иначе перенос даёт пустой низ."""
    status = "<i>Собираю карточку…</i>\n0% · Создание карточек\n<code>0/1</code>"
    padded = ensure_telegram_width(status)
    assert padded.endswith("</code>")
    assert "\u2007" in padded
    assert "Создание карточек\u200b" in padded
    assert "\u2007" not in padded.split("\n")[-1]


def test_pagination_clamp_and_many_pages() -> None:
    rows = build_pagination_rows("job:x:cards", 99, 10)
    assert rows
    # last page: only left arrow among nav
    assert any(btn.text == "⬅️" for btn in rows[0])
    assert not any(btn.text == "➡️" for btn in rows[0])


@pytest.mark.asyncio
async def test_send_html_and_safe_edit_fallbacks() -> None:
    class FakeBot:
        def __init__(self) -> None:
            self.calls = 0
            self._fail_html = True

        async def send_message(self, **kwargs: object) -> SimpleNamespace:
            if kwargs.get("parse_mode") is not None and self._fail_html:
                self._fail_html = False
                raise TelegramBadRequest(method=cast(Any, "sendMessage"), message="can't parse entities")
            return SimpleNamespace(message_id=7)

        async def edit_message_text(self, **kwargs: object) -> bool:
            self.calls += 1
            if self.calls == 1:
                raise TelegramBadRequest(method=cast(Any, "editMessageText"), message="can't parse entities")
            if self.calls == 2:
                return True
            raise TelegramBadRequest(method=cast(Any, "editMessageText"), message="message is not modified")

    bot = FakeBot()
    msg = await send_html(bot, "<b>hi</b>", chat_id=1)  # type: ignore[arg-type]
    assert msg.message_id == 7
    assert await safe_edit_html(bot, chat_id=1, message_id=2, text="<b>x</b>") is None  # type: ignore[arg-type]
    assert await safe_edit_html(bot, chat_id=1, message_id=2, text="same") is None  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_send_photo_html_short_caption_and_overflow() -> None:
    class FakeBot:
        def __init__(self) -> None:
            self.photos: list[dict[str, object]] = []
            self.messages: list[dict[str, object]] = []

        async def send_photo(self, **kwargs: object) -> SimpleNamespace:
            self.photos.append(kwargs)
            return SimpleNamespace(message_id=11)

        async def send_message(self, **kwargs: object) -> SimpleNamespace:
            self.messages.append(kwargs)
            return SimpleNamespace(message_id=12)

        async def delete_message(self, **kwargs: object) -> bool:
            raise TelegramBadRequest(method=cast(Any, "deleteMessage"), message="message to delete not found")

    bot = FakeBot()
    short = await send_photo_html(
        bot,  # type: ignore[arg-type]
        photo=b"jpeg-bytes",
        caption_html="<b>фото</b>",
        chat_id=1,
    )
    assert short.message_id == 11
    assert bot.photos[0]["caption"] == "<b>фото</b>"
    assert not bot.messages

    long_caption = "<b>" + ("x" * 1100) + "</b>"
    overflow = await send_photo_html(
        bot,  # type: ignore[arg-type]
        photo=b"jpeg-bytes",
        caption_html=long_caption,
        chat_id=1,
    )
    assert overflow.message_id == 11
    assert bot.photos[1].get("caption") is None
    assert bot.messages and "xxxx" in str(bot.messages[0]["text"])
    await delete_message_quiet(bot, chat_id=1, message_id=99)  # type: ignore[arg-type]


def test_session_store_lock_and_more_parts() -> None:
    store = ChatSessionStore()
    chat_id = 42
    job_id = uuid4()
    card_id = uuid4()
    assert store.try_acquire(chat_id) is True
    assert store.try_acquire(chat_id) is False
    store.release(chat_id)
    assert store.try_acquire(chat_id) is True
    store.release(chat_id)

    short = store.remember_job(chat_id, job_id)
    assert store.resolve_job(chat_id, short) == job_id
    assert short_job_matches(job_id, short)
    card_short = store.remember_card(chat_id, card_id)
    assert store.resolve_card(chat_id, card_short) == card_id
    assert store.resolve_job(chat_id, "deadbeef") is None
    assert store.resolve_card(chat_id, "deadbeef") is None

    token = store.stash_more_parts(chat_id, ["a", "b"])
    assert store.pop_more_part(chat_id, token) == "a"
    assert store.pop_more_part(chat_id, token) == "b"
    assert store.pop_more_part(chat_id, token) is None

    confirm = store.stash_product_confirm(chat_id, "текст товара")
    assert store.take_product_confirm(chat_id, "wrong") is None
    assert store.take_product_confirm(chat_id, confirm) == "текст товара"


def test_bind_status_and_extract_links(session: Session) -> None:
    job = ProcessingJob(
        external_user_id="1",
        channel="telegram",
        telegram_update_id=501,
        workflow_status=WorkflowStatus.PROCESSING.value,
        processing_outcome=ProcessingOutcome.IN_PROGRESS.value,
        enrichment_settings_snapshot={},
        settings_snapshot={},
    )
    session.add(job)
    session.commit()
    bind_telegram_status(job, chat_id=99, status_message_id=12)
    session.commit()
    session.refresh(job)
    assert job.settings_snapshot["telegram_chat_id"] == 99
    assert extract_listing_links(SimpleNamespace(listing_url="https://a", admin_url="https://b")) == (
        "https://a",
        "https://b",
    )
    assert extract_listing_links({"listing_url": "https://c", "admin_url": None})[0] == "https://c"
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    maybe_notify_from_worker(settings, session, job.id)
    maybe_notify_from_worker(settings, session, uuid4())


def test_cards_page_and_preview(session: Session) -> None:
    job = ProcessingJob(
        external_user_id="1",
        channel="telegram",
        telegram_update_id=502,
        workflow_status=WorkflowStatus.READY_FOR_REVIEW.value,
        processing_outcome=ProcessingOutcome.IN_PROGRESS.value,
        enrichment_settings_snapshot={},
        settings_snapshot={},
    )
    session.add(job)
    session.flush()
    empty = cards_page(session, job.id, 0)
    assert empty.total_cards == 0
    assert list_job_cards(session, job.id) == []

    for idx in range(7):
        card = ProductCard(
            processing_job_id=job.id,
            card_id=uuid4(),
            version=1,
            is_latest=True,
            fingerprint=f"fp-{idx}",
            approval_status=ApprovalStatus.PENDING.value,
            payload={
                "facts": {
                    "title": f"Товар {idx}",
                    "sku": f"SKU-{idx}",
                    "price": 10 + idx,
                    "currency": "USD",
                    "description": ("длинное описание " * 30) if idx == 0 else "short",
                }
            },
        )
        session.add(card)
    session.commit()

    page0 = cards_page(session, job.id, 0)
    assert page0.total_cards == 7
    assert page0.total_pages == 2
    assert len(page0.items) == 6
    page1 = cards_page(session, job.id, 5)
    assert page1.page == 1
    assert "стр." in page1.header_html

    first_id = page0.items[0][2]
    preview = preview_card(session, first_id)
    assert "Товар" in preview.html
    assert "На проверке" in preview.html
    assert "PENDING" not in preview.html
    assert " · v1" not in preview.html
    assert preview.approval_status == ApprovalStatus.PENDING.value

    short_card = ProductCard(
        processing_job_id=job.id,
        card_id=uuid4(),
        version=2,
        is_latest=True,
        fingerprint="fp-short",
        approval_status=ApprovalStatus.PENDING.value,
        payload={"facts": {"title": "111111", "sku": "111111", "description": ""}},
    )
    session.add(short_card)
    session.commit()
    short_preview = preview_card(session, short_card.card_id, notice="Правка применена.")
    assert short_preview.html.startswith("Правка применена.")
    assert "111111" in short_preview.html
    assert "SKU: <code>111111</code>" in short_preview.html
    assert "Цена: —" in short_preview.html
    assert "На проверке" in short_preview.html
    assert "\n\u2007" not in short_preview.html
    assert "\u2007" in short_preview.html
    assert f"· v{short_card.version}" not in short_preview.html
    assert str(short_card.card_id).replace("-", "")[:8] not in short_preview.html

    status_html = job_status_html(session, job)
    assert "Статус задачи" in status_html


def _seed_editable_card(session: Session) -> ProductCard:
    job = ProcessingJob(
        external_user_id="1",
        channel="telegram",
        telegram_update_id=503,
        workflow_status=WorkflowStatus.READY_FOR_REVIEW.value,
        processing_outcome=ProcessingOutcome.IN_PROGRESS.value,
        enrichment_settings_snapshot={},
        settings_snapshot={},
    )
    session.add(job)
    session.flush()
    card = ProductCard(
        processing_job_id=job.id,
        card_id=uuid4(),
        version=1,
        is_latest=True,
        fingerprint="fp-edit-seed",
        approval_status=ApprovalStatus.PENDING.value,
        payload={
            "facts": {"title": "111111", "sku": "111111", "currency": "USD"},
            "fields": {"title": "111111"},
            "price": None,
        },
    )
    session.add(card)
    session.commit()
    return card


def test_preview_prefers_fields_description_over_facts(session: Session) -> None:
    from sqlalchemy.orm.attributes import flag_modified

    card = _seed_editable_card(session)
    card.payload = {
        "facts": {**(card.payload.get("facts") or {}), "description": ""},
        "fields": {**(card.payload.get("fields") or {}), "description": "Ручное описание из чата"},
        "price": None,
    }
    flag_modified(card, "payload")
    session.commit()
    preview = preview_card(session, card.card_id)
    assert "Ручное описание из чата" in preview.html
    assert "без описания" not in preview.html


def test_apply_freeform_edit_saves_description_directly(session: Session) -> None:
    from app.services import card_versioning as versioning

    card = _seed_editable_card(session)
    apply_freeform_edit(session, card.card_id, "Добавленное описание", target_field="description")
    preview = preview_card(session, card.card_id)
    assert "Добавленное описание" in preview.html
    latest = versioning.get_latest_card(session, card.card_id)
    assert latest.payload["fields"]["description"] == "Добавленное описание"


def test_apply_freeform_edit_saves_price_directly(session: Session) -> None:
    from app.services import card_versioning as versioning

    card = _seed_editable_card(session)
    apply_freeform_edit(session, card.card_id, "200", target_field="price")
    preview = preview_card(session, card.card_id)
    assert "Цена: 200 USD" in preview.html
    latest = versioning.get_latest_card(session, card.card_id)
    assert latest.payload["price"] == {"amount": "200", "currency": "USD"}


def test_apply_freeform_edit_price_requires_currency_when_missing(session: Session) -> None:
    from sqlalchemy.orm.attributes import flag_modified

    card = _seed_editable_card(session)
    card.payload = {
        "facts": {"title": "111111", "sku": "111111"},
        "fields": {"title": "111111"},
        "price": None,
    }
    flag_modified(card, "payload")
    session.commit()
    with pytest.raises(AppError) as err:
        apply_freeform_edit(session, card.card_id, "200", target_field="price")
    assert err.value.code == "INVALID_PRICE"
