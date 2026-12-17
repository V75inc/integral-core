"""Console verbosity for database instrumentation, independent of metrics."""

import logging


def configure_db_operation_logging(level: str) -> None:
    """Keep slow-query warnings while normal query timings are opt-in."""
    logging.getLogger("jvspatial.db.observable").setLevel(level)


class _RequestTargetFilter(logging.Filter):
    """Remove URL queries before HTTP request records reach any handler."""

    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        if not isinstance(args, tuple):
            return True
        if record.name == "uvicorn.access" and len(args) == 5:
            index = 2
        elif (
            record.name == "uvicorn.error" and '"WebSocket %s"' in str(record.msg)
        ) or (record.name == "httpx" and str(record.msg).startswith("HTTP Request: ")):
            index = 1
        else:
            return True
        if len(args) > index:
            target = str(args[index])
            if "?" in target:
                record.args = (
                    *args[:index],
                    target.partition("?")[0],
                    *args[index + 1 :],
                )
        return True


_REQUEST_TARGET_FILTER = _RequestTargetFilter()


def configure_request_logging() -> None:
    """Install the query-string filter on supported HTTP request loggers."""
    for name in ("uvicorn.access", "uvicorn.error", "httpx"):
        logging.getLogger(name).addFilter(_REQUEST_TARGET_FILTER)
