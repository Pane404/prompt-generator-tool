from __future__ import annotations

from datetime import datetime
import logging
from pathlib import Path
import shutil

from app.core import logger as logger_module
from app.core.config import settings


def test_log_event_writes_daily_client_file(monkeypatch):
    log_root = Path(__file__).resolve().parents[1] / "logs" / "test-client-logging"
    shutil.rmtree(log_root, ignore_errors=True)

    monkeypatch.setattr(settings, "LOG_FILE", str(log_root / "app.log"))
    monkeypatch.setattr(settings, "LOG_MAX_BYTES", 1024 * 1024)
    monkeypatch.setattr(settings, "LOG_BACKUP_COUNT", 1)

    test_logger = logging.getLogger("test.client_logging")
    test_logger.handlers = []
    test_logger.propagate = False

    token = logger_module.set_log_client_id("client:abc")
    try:
        logger_module.log_event(
            test_logger,
            logging.INFO,
            "client log check",
            event="unit_test",
            session_id="session-1",
        )
    finally:
        logger_module.reset_log_client_id(token)

    try:
        log_path = log_root / datetime.now().strftime("%Y%m%d") / "client_abc.log"
        assert log_path.exists()
        log_text = log_path.read_text(encoding="utf-8")
        assert "client log check" in log_text
        assert "event=unit_test" in log_text
        assert "client_id=client_abc" in log_text
    finally:
        for key, client_logger in list(logger_module._client_loggers.items()):
            if key[2] != str(log_root):
                continue
            for handler in list(client_logger.handlers):
                handler.close()
                client_logger.removeHandler(handler)
            logger_module._client_loggers.pop(key, None)
        shutil.rmtree(log_root, ignore_errors=True)
