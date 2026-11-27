import logging
from contextlib import contextmanager
from logging.handlers import RotatingFileHandler
from pathlib import Path

log = logging.getLogger(__name__)


def _keep_access_record(record):
    args = record.args
    if isinstance(args, tuple) and len(args) == 5:
        _, method, target, _, status = args
        return not (method == "GET" and isinstance(target, str) and target.partition("?")[0] in {
            "/admin/import-status", "/admin/integrations-status",
        }
                    and isinstance(status, int) and 200 <= status < 300)
    return True


@contextmanager
def backend_log_file(data_dir: Path):
    access_log = logging.getLogger("uvicorn.access")
    access_log.addFilter(_keep_access_record)
    try:
        with _rotating_file(data_dir):
            yield
    finally:
        access_log.removeFilter(_keep_access_record)


@contextmanager
def _rotating_file(data_dir: Path):
    path = data_dir / "logs" / "backend.log"
    try:
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        handler = RotatingFileHandler(path, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8")
    except OSError:
        log.exception("Не удалось открыть файл журнала %s. Запись продолжается в консоль.", path)
        yield
        return

    handler.setLevel(logging.INFO)
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    handler.addFilter(lambda record: not getattr(record, "console_only", False))

    loggers = [logging.getLogger()]
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        server_log = logging.getLogger(name)
        if not server_log.propagate:
            loggers.append(server_log)
    for logger in loggers:
        logger.addHandler(handler)
    try:
        yield
    finally:
        for logger in loggers:
            logger.removeHandler(handler)
        handler.close()
