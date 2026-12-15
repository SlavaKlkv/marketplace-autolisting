"""Тесты реестра парсеров, маршрутизации Celery, OutboxDispatcher и TelegramAdapter."""

import asyncio
import threading
from unittest.mock import AsyncMock

from aiogram.types import MenuButtonWebApp
import pytest

from app.channels.telegram_bot import build_dispatcher, configure_bot_menu_button, run_bot
from app.config import Settings
from app.errors import AppError
from app.parsers.registry import ParsedBlock, ParserRegistry
from app.workers.celery_app import QUEUE_CATALOG_PROCESSING, celery_app
from app.workers.outbox_dispatcher import run_dispatcher_loop
from app.workers.tasks import process_document_stage, reconcile_stale_stage_runs


class _DummyTxtParser:
    supported_mime_types: tuple[str, ...] = ("text/plain",)

    def parse(self, content: bytes, *, mime_type: str, source_name: str) -> list[ParsedBlock]:
        return [
            ParsedBlock(
                block_family="text",
                block_type="paragraph",
                source_locator=f"{source_name}:0-{len(content)}",
                raw_content=content.decode("utf-8"),
                metadata={"mime_type": mime_type},
            )
        ]


def test_parser_registry_resolves_and_rejects_unsupported() -> None:
    """Проверяет выбор парсера по MIME и отказ для неподдерживаемого формата."""
    registry = ParserRegistry()
    registry.register(_DummyTxtParser())

    assert registry.registered_mime_types == ("text/plain",)
    parser = registry.resolve(" TEXT/PLAIN ")
    blocks = parser.parse(b"hello", mime_type="text/plain", source_name="notes.txt")
    assert len(blocks) == 1
    assert blocks[0].raw_content == "hello"

    with pytest.raises(AppError) as exc_info:
        registry.resolve("application/x-msdownload")
    assert exc_info.value.code == "UNSUPPORTED_FORMAT"
    assert exc_info.value.http_status == 415


def test_celery_queues_and_stub_tasks() -> None:
    """Проверяет маршрутизацию очередей Celery и задачи каркаса."""
    routes = celery_app.conf.task_routes
    assert routes["app.workers.tasks.process_document_stage"]["queue"] == QUEUE_CATALOG_PROCESSING
    assert celery_app.conf.worker_prefetch_multiplier == 1

    assert process_document_stage.name == "app.workers.tasks.process_document_stage"
    assert reconcile_stale_stage_runs.name == "app.workers.tasks.reconcile_stale_stage_runs"


def test_outbox_dispatcher_stops_on_event() -> None:
    """Проверяет управляемую остановку цикла OutboxDispatcher."""
    stop_event = threading.Event()
    stop_event.set()
    run_dispatcher_loop(poll_interval_seconds=0.01, stop_event=stop_event)


async def test_telegram_bot_idle_when_token_missing() -> None:
    """Проверяет безопасное ожидание TelegramAdapter без токена (без crash-loop)."""
    settings = Settings(telegram_bot_token="", telegram_mode="disabled")
    dispatcher = build_dispatcher(settings)
    assert dispatcher is not None

    stop_event = asyncio.Event()
    stop_event.set()
    await run_bot(settings=settings, stop_event=stop_event)


def test_telegram_bot_registers_chat_first_handlers() -> None:
    """Dispatcher регистрирует команды, текст, media и callback-роуты."""
    settings = Settings(
        telegram_bot_token="123:ABC",
        telegram_webapp_url="https://example.trycloudflare.com",
        telegram_mode="polling",
    )
    dispatcher = build_dispatcher(settings)
    message_handlers = sum(len(router.message.handlers) for router in dispatcher.sub_routers)
    callback_handlers = sum(len(router.callback_query.handlers) for router in dispatcher.sub_routers)
    assert message_handlers >= 5
    assert callback_handlers >= 3


async def test_configure_bot_menu_button_sets_webapp_for_https() -> None:
    """Для HTTPS URL бот устанавливает кнопку меню Web App."""
    bot = AsyncMock()
    settings = Settings(
        telegram_bot_token="123:ABC",
        telegram_webapp_url="https://example.trycloudflare.com",
        telegram_mode="polling",
    )
    await configure_bot_menu_button(bot, settings)
    bot.set_chat_menu_button.assert_awaited_once()
    kwargs = bot.set_chat_menu_button.await_args.kwargs
    assert isinstance(kwargs["menu_button"], MenuButtonWebApp)
    assert kwargs["menu_button"].text == "Open"
    assert kwargs["menu_button"].web_app.url == "https://example.trycloudflare.com"


async def test_configure_bot_menu_button_sets_per_chat_when_chat_id_given() -> None:
    """С chat_id бот ставит и default, и чатовую кнопку Open."""
    bot = AsyncMock()
    settings = Settings(
        telegram_bot_token="123:ABC",
        telegram_webapp_url="https://example.trycloudflare.com",
        telegram_mode="polling",
    )
    await configure_bot_menu_button(bot, settings, chat_id=42)
    assert bot.set_chat_menu_button.await_count == 2
    default_call, chat_call = bot.set_chat_menu_button.await_args_list
    assert "chat_id" not in default_call.kwargs
    assert chat_call.kwargs["chat_id"] == 42
    assert chat_call.kwargs["menu_button"].text == "Open"


async def test_configure_bot_menu_button_skips_non_https() -> None:
    """Для локального HTTP URL установка кнопки меню пропускается."""
    bot = AsyncMock()
    settings = Settings(
        telegram_bot_token="123:ABC",
        telegram_webapp_url="http://localhost:5173",
        telegram_mode="polling",
    )
    await configure_bot_menu_button(bot, settings)
    bot.set_chat_menu_button.assert_not_awaited()
