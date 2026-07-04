"""Zentrale Logging-Konfiguration.

Schreibt gleichzeitig:
- farblos/strukturiert in eine Log-Datei (für Langzeitbetrieb & Fehlersuche)
- auf die Konsole (für interaktive Nutzung / Docker-/systemd-Logs via stdout)

Rotierende Dateien verhindern, dass die Log-Datei bei Dauerbetrieb (Cron,
systemd, Docker) unbegrenzt wächst.
"""
from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOG_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"


def setup_logging(log_file: Path, level: str = "INFO") -> logging.Logger:
    """Richtet das Root-Logging für die Anwendung ein und gibt den
    Logger für dieses Projekt zurück."""
    log_file.parent.mkdir(parents=True, exist_ok=True)

    formatter = logging.Formatter(LOG_FORMAT, datefmt=DATE_FORMAT)

    file_handler = RotatingFileHandler(
        log_file, maxBytes=5 * 1024 * 1024, backupCount=5, encoding="utf-8"
    )
    file_handler.setFormatter(formatter)

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)

    logger = logging.getLogger("lbv_monitor")
    logger.setLevel(level)
    logger.handlers.clear()
    logger.addHandler(file_handler)
    logger.addHandler(console_handler)
    logger.propagate = False

    return logger
