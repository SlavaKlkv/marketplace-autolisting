"""Контекст чата Telegram: активный job, уточнения, хвосты «Подробнее»."""

from __future__ import annotations

from dataclasses import dataclass, field
import secrets
import threading
import time
from uuid import UUID

from app.channels.chat_clarify import ClarificationKind, PendingClarification


@dataclass(frozen=True, slots=True)
class PipelineClarifyPending:
    """Pipeline-уточнение (media/merge), показанное в чате."""

    token: str
    job_id: UUID
    question_id: str
    question_version: int
    answers: tuple[str, ...]


@dataclass
class ChatContext:
    """Состояние диалога одного chat_id."""

    active_job_id: UUID | None = None
    active_card_id: UUID | None = None
    status_message_id: int | None = None
    awaiting_product_confirm: str | None = None  # legacy alias → pending.token
    awaiting_field_edit: str | None = None  # title|price|description|free
    pending_product_text: str | None = None  # legacy alias → pending.text
    pending_clarification: PendingClarification | None = None
    pending_field_hints: dict[str, object] | None = None
    more_parts: dict[str, list[str]] = field(default_factory=dict)
    job_id_by_short: dict[str, UUID] = field(default_factory=dict)
    card_id_by_short: dict[str, UUID] = field(default_factory=dict)
    pipeline_clarify_by_token: dict[str, PipelineClarifyPending] = field(default_factory=dict)
    prompted_pipeline_question_ids: set[str] = field(default_factory=set)
    lock_until: float = 0.0


class ChatSessionStore:
    """In-memory store с per-chat lock (для одного процесса polling-бота)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._by_chat: dict[int, ChatContext] = {}

    def _get_unlocked(self, chat_id: int) -> ChatContext:
        ctx = self._by_chat.get(chat_id)
        if ctx is None:
            ctx = ChatContext()
            self._by_chat[chat_id] = ctx
        return ctx

    def get(self, chat_id: int) -> ChatContext:
        with self._lock:
            return self._get_unlocked(chat_id)

    def try_acquire(self, chat_id: int, *, ttl_s: float = 120.0) -> bool:
        """Один тяжёлый сценарий на чат."""
        with self._lock:
            ctx = self._get_unlocked(chat_id)
            now = time.monotonic()
            if ctx.lock_until > now:
                return False
            ctx.lock_until = now + ttl_s
            return True

    def release(self, chat_id: int) -> None:
        with self._lock:
            self._get_unlocked(chat_id).lock_until = 0.0

    def remember_job(self, chat_id: int, job_id: UUID) -> str:
        from app.channels.telegram_keyboards import short_job_id

        ctx = self.get(chat_id)
        short = short_job_id(job_id)
        ctx.active_job_id = job_id
        ctx.job_id_by_short[short] = job_id
        return short

    def remember_card(self, chat_id: int, card_id: UUID) -> str:
        ctx = self.get(chat_id)
        short = str(card_id).replace("-", "")[:8]
        ctx.active_card_id = card_id
        ctx.card_id_by_short[short] = card_id
        return short

    def resolve_job(self, chat_id: int, short: str) -> UUID | None:
        ctx = self.get(chat_id)
        if short in ctx.job_id_by_short:
            return ctx.job_id_by_short[short]
        if ctx.active_job_id and short_job_matches(ctx.active_job_id, short):
            return ctx.active_job_id
        return None

    def resolve_card(self, chat_id: int, short: str) -> UUID | None:
        ctx = self.get(chat_id)
        found = ctx.card_id_by_short.get(short)
        if found is not None:
            return found
        if ctx.active_card_id and short_job_matches(ctx.active_card_id, short):
            return ctx.active_card_id
        return None

    def stash_more_parts(self, chat_id: int, parts: list[str]) -> str:
        token = secrets.token_hex(4)
        self.get(chat_id).more_parts[token] = parts
        return token

    def pop_more_part(self, chat_id: int, token: str) -> str | None:
        ctx = self.get(chat_id)
        parts = ctx.more_parts.get(token)
        if not parts:
            return None
        next_part = parts.pop(0)
        if not parts:
            ctx.more_parts.pop(token, None)
        return next_part

    def stash_clarification(
        self,
        chat_id: int,
        *,
        kind: ClarificationKind,
        text: str,
        job_id: UUID | None = None,
        ambiguous_token: str | None = None,
    ) -> str:
        """Кладёт уточнение любого kind; возвращает token для callback."""
        token = secrets.token_hex(4)
        pending = PendingClarification(
            kind=kind,
            token=token,
            text=text,
            job_id=job_id,
            ambiguous_token=ambiguous_token,
        )
        ctx = self.get(chat_id)
        ctx.pending_clarification = pending
        # Legacy-поля для старых тестов / product_listing path.
        ctx.awaiting_product_confirm = token
        ctx.pending_product_text = text
        return token

    def take_clarification(self, chat_id: int, token: str) -> PendingClarification | None:
        ctx = self.get(chat_id)
        pending = ctx.pending_clarification
        if pending is None or pending.token != token:
            return None
        ctx.pending_clarification = None
        ctx.awaiting_product_confirm = None
        ctx.pending_product_text = None
        return pending

    def stash_product_confirm(self, chat_id: int, text: str) -> str:
        """Совместимость: уточнение «это описание товара?»."""
        return self.stash_clarification(
            chat_id,
            kind=ClarificationKind.PRODUCT_LISTING,
            text=text,
        )

    def take_product_confirm(self, chat_id: int, token: str) -> str | None:
        """Совместимость: возвращает только текст product_listing-уточнения."""
        pending = self.take_clarification(chat_id, token)
        if pending is None or pending.kind != ClarificationKind.PRODUCT_LISTING:
            return None
        return pending.text

    def store_pending_field_hints(self, chat_id: int, hints: dict[str, object] | None) -> None:
        self.get(chat_id).pending_field_hints = hints

    def take_pending_field_hints(self, chat_id: int) -> dict[str, object] | None:
        ctx = self.get(chat_id)
        hints = ctx.pending_field_hints
        ctx.pending_field_hints = None
        return hints

    def stash_pipeline_clarify(
        self,
        chat_id: int,
        *,
        job_id: UUID,
        question_id: str,
        question_version: int,
        answers: list[str],
    ) -> str | None:
        """Кладёт варианты ответа; None если этот question_id уже показывали в чате."""
        ctx = self.get(chat_id)
        if question_id in ctx.prompted_pipeline_question_ids:
            return None
        token = secrets.token_hex(4)
        ctx.pipeline_clarify_by_token[token] = PipelineClarifyPending(
            token=token,
            job_id=job_id,
            question_id=question_id,
            question_version=question_version,
            answers=tuple(answers),
        )
        ctx.prompted_pipeline_question_ids.add(question_id)
        return token

    def take_pipeline_clarify(self, chat_id: int, token: str) -> PipelineClarifyPending | None:
        ctx = self.get(chat_id)
        pending = ctx.pipeline_clarify_by_token.pop(token, None)
        return pending


def short_job_matches(full_id: UUID, short: str) -> bool:
    return str(full_id).replace("-", "").startswith(short)


# Глобальный store процесса бота
session_store = ChatSessionStore()
