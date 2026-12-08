"""Ordinary access logs report paths and status without query values."""

import logging

import pytest

from app.logging_config import configure_request_logging


@pytest.mark.parametrize(
    ("name", "fmt", "args"),
    [
        (
            "uvicorn.access",
            '%s - "%s %s HTTP/%s" %d',
            ("client", "GET", "/file?x=fixture", "1.1", 200),
        ),
        (
            "uvicorn.error",
            '%s - "WebSocket %s" [accepted]',
            ("client", "/events?x=fixture"),
        ),
        (
            "httpx",
            'HTTP Request: %s %s "%s %d %s"',
            ("GET", "http://example.invalid/file?x=fixture", "HTTP/1.1", 200, "OK"),
        ),
    ],
)
def test_request_target_omits_query(name, fmt, args):
    configure_request_logging()
    logger = logging.getLogger(name)
    record = logger.makeRecord(name, logging.INFO, __file__, 1, fmt, args, None)
    assert logger.filter(record)
    assert "/" in record.getMessage()
    assert "fixture" not in record.getMessage()
