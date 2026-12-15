"""Structured rotating logs in the SyncX data folder (5 files of 2 MB)."""

from __future__ import annotations

import json
import logging
import logging.handlers

from . import paths


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        d = {"t": self.formatTime(record, "%Y-%m-%dT%H:%M:%S"), "lvl": record.levelname,
             "src": record.name, "msg": record.getMessage()}
        if record.exc_info:
            d["exc"] = self.formatException(record.exc_info)
        return json.dumps(d, ensure_ascii=False)


def setup(name: str = "syncx") -> None:
    root = logging.getLogger("syncx")
    if root.handlers:
        return
    root.setLevel(logging.INFO)
    h = logging.handlers.RotatingFileHandler(paths.log_dir() / f"{name}.log", maxBytes=2_000_000,
                                             backupCount=5, encoding="utf-8")
    h.setFormatter(JsonFormatter())
    root.addHandler(h)
