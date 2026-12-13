from __future__ import annotations

import logging

from apriposter.services.log_buffer import RingBufferLogHandler


def test_ring_buffer_log_handler_filters_and_orders() -> None:
    handler = RingBufferLogHandler(maxlen=3)
    logger = logging.getLogger("test.ringbuffer")
    logger.setLevel(logging.DEBUG)
    logger.handlers = [handler]
    logger.propagate = False

    logger.info("info 1")
    logger.warning("warn 2")
    logger.error("err 3")
    logger.info("info 4")

    # Maxlen=3 drops "info 1"; newest first
    all_entries = handler.get_entries(level="ALL")
    assert [e.message for e in all_entries] == ["info 4", "err 3", "warn 2"]

    warn_entries = handler.get_entries(level="WARNING")
    assert [e.message for e in warn_entries] == ["warn 2"]

    err_entries = handler.get_entries(level="ERROR")
    assert [e.message for e in err_entries] == ["err 3"]
