"""Каркас диспетчера Transactional Outbox (раздел 13 ТЗ)."""

import logging
import signal
import threading

logger = logging.getLogger(__name__)


def run_dispatcher_loop(poll_interval_seconds: float = 2.0, stop_event: threading.Event | None = None) -> None:
    """Цикл опроса таблицы `outbox_events` с корректной обработкой сигнала завершения."""
    event = stop_event or threading.Event()

    def _handle_stop(_signum: int, _frame: object) -> None:
        event.set()

    if threading.current_thread() is threading.main_thread():
        signal.signal(signal.SIGINT, _handle_stop)
        signal.signal(signal.SIGTERM, _handle_stop)

    logger.info("OutboxDispatcher запущен (интервал опроса %.1f с).", poll_interval_seconds)
    while not event.is_set():
        # TODO(Этап 2): выборка pending-событий с арендой и публикация в RabbitMQ с publisher confirms
        event.wait(timeout=poll_interval_seconds)
    logger.info("OutboxDispatcher остановлен.")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    run_dispatcher_loop()
