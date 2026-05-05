from __future__ import annotations

from contextvars import ContextVar, Token
from datetime import datetime
import hashlib
import logging
import re
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path
from threading import Lock
from typing import Any


_logger: logging.Logger | None = None
_client_id_context: ContextVar[str | None] = ContextVar("prompt_generator_client_id", default=None)
_client_loggers: dict[tuple[str, str, str], logging.Logger] = {}
_client_loggers_lock = Lock()
_CLIENT_ID_PATTERN = re.compile(r"[^A-Za-z0-9_.-]+")


def normalize_client_id(value: Any) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    normalized = _CLIENT_ID_PATTERN.sub("_", text).strip("._-")
    return normalized[:80] or None


def set_log_client_id(client_id: Any) -> Token[str | None]:
    return _client_id_context.set(normalize_client_id(client_id))


def reset_log_client_id(token: Token[str | None]) -> None:
    _client_id_context.reset(token)


def get_log_client_id() -> str | None:
    return _client_id_context.get()


def _normalize_field(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return f"{value:.2f}"
    return str(value)


def format_log_fields(**fields: Any) -> str:
    parts: list[str] = []
    for key, value in fields.items():
        if value is None:
            continue
        parts.append(f"{key}={_normalize_field(value)}")
    return " ".join(parts)


def log_event(logger: logging.Logger, level: int, message: str, **fields: Any) -> None:
    fields = dict(fields)
    client_id = normalize_client_id(fields.get("client_id")) or get_log_client_id()
    if client_id:
        fields["client_id"] = client_id

    suffix = format_log_fields(**fields)
    if suffix:
        logger.log(level, "%s | %s", message, suffix)
    else:
        logger.log(level, message)

    if client_id:
        client_logger = _get_client_file_logger(client_id)
        if suffix:
            client_logger.log(level, "%s | %s", message, suffix)
        else:
            client_logger.log(level, message)


def _resolve_log_path(log_file: str) -> Path:
    path = Path(log_file)
    if path.is_absolute():
        return path
    backend_dir = Path(__file__).resolve().parents[2]
    return backend_dir / path


def _get_client_file_logger(client_id: str) -> logging.Logger:
    from app.core.config import settings

    date_segment = datetime.now().strftime("%Y%m%d")
    base_log_path = _resolve_log_path(settings.LOG_FILE)
    key = (date_segment, client_id, str(base_log_path.parent))

    with _client_loggers_lock:
        cached_logger = _client_loggers.get(key)
        if cached_logger:
            return cached_logger

        path_token = hashlib.sha1(str(base_log_path.parent).encode("utf-8")).hexdigest()[:10]
        logger_name = f"prompt_generator.client.{date_segment}.{path_token}.{client_id}"
        client_logger = logging.getLogger(logger_name)
        client_logger.setLevel(getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO))
        client_logger.propagate = False

        if not client_logger.handlers:
            formatter = logging.Formatter(
                "%(asctime)s | %(levelname)s | %(name)s | %(message)s",
                datefmt="%Y-%m-%d %H:%M:%S",
            )
            client_dir = base_log_path.parent / date_segment
            client_dir.mkdir(parents=True, exist_ok=True)
            file_handler = RotatingFileHandler(
                client_dir / f"{client_id}.log",
                maxBytes=settings.LOG_MAX_BYTES,
                backupCount=settings.LOG_BACKUP_COUNT,
                encoding="utf-8",
            )
            file_handler.setLevel(getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO))
            file_handler.setFormatter(formatter)
            client_logger.addHandler(file_handler)

        _client_loggers[key] = client_logger
        return client_logger


def setup_logger(
    log_level: str = "INFO",
    log_file: str = "logs/app.log",
    log_max_bytes: int = 5 * 1024 * 1024,
    log_backup_count: int = 3,
) -> logging.Logger:
    """Configure application logging."""

    logger = logging.getLogger("prompt_generator")
    logger.setLevel(getattr(logging, log_level.upper(), logging.INFO))
    logger.propagate = False

    if logger.handlers:
        return logger

    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(getattr(logging, log_level.upper(), logging.INFO))
    console_handler.setFormatter(formatter)

    log_path = _resolve_log_path(log_file)
    log_path.parent.mkdir(parents=True, exist_ok=True)

    file_handler = RotatingFileHandler(
        log_path,
        maxBytes=log_max_bytes,
        backupCount=log_backup_count,
        encoding="utf-8",
    )
    file_handler.setLevel(getattr(logging, log_level.upper(), logging.INFO))
    file_handler.setFormatter(formatter)

    logger.addHandler(console_handler)
    logger.addHandler(file_handler)
    return logger


def get_logger() -> logging.Logger:
    """Initialize the application logger lazily."""

    global _logger
    if _logger is None:
        from app.core.config import settings

        _logger = setup_logger(
            log_level=settings.LOG_LEVEL,
            log_file=settings.LOG_FILE,
            log_max_bytes=settings.LOG_MAX_BYTES,
            log_backup_count=settings.LOG_BACKUP_COUNT,
        )
    return _logger


logger = get_logger()
