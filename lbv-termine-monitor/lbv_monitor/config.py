"""Lädt und validiert die Konfiguration aus der .env-Datei.

Alle Einstellungen werden zentral an einer Stelle eingelesen und in einem
einzigen, unveränderlichen Config-Objekt gebündelt. Das hat zwei Vorteile:
1. Fehlkonfigurationen (z.B. fehlender Telegram-Token) werden sofort beim
   Start erkannt ("fail fast"), statt erst nach Minuten im laufenden Betrieb.
2. Der Rest des Programms muss sich nicht mehr um os.environ / dotenv
   kümmern, sondern bekommt ein simples, typisiertes Objekt.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv

# Harte Grenzen, unabhängig von der Nutzerkonfiguration. Diese verhindern,
# dass das Skript (versehentlich oder absichtlich) die Website mit Anfragen
# überflutet. Die Vorgabe lautet "mindestens alle 5 Minuten", d.h. seltener
# als alle 60 Sekunden wird aus Fairness-/Stabilitätsgründen nicht geprüft.
MIN_CHECK_INTERVAL_SECONDS = 60
RECOMMENDED_MAX_INTERVAL_SECONDS = 300


class ConfigError(RuntimeError):
    """Wird bei fehlender oder ungültiger Konfiguration ausgelöst."""


def _get_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "ja", "on"}


def _get_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw.strip())
    except ValueError as exc:
        raise ConfigError(f"{name}='{raw}' ist keine gültige Ganzzahl.") from exc


def _get_optional_int(name: str) -> Optional[int]:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return None
    try:
        return int(raw.strip())
    except ValueError as exc:
        raise ConfigError(f"{name}='{raw}' ist keine gültige Ganzzahl.") from exc


def _get_optional_date(name: str) -> Optional[date]:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return None
    try:
        return date.fromisoformat(raw.strip())
    except ValueError as exc:
        raise ConfigError(
            f"{name}='{raw}' ist kein gültiges Datum (erwartet: YYYY-MM-DD)."
        ) from exc


@dataclass(frozen=True)
class Config:
    telegram_bot_token: str
    telegram_chat_id: str

    service_name: str
    start_url: str
    kategorie_id: Optional[int]
    dienstleistung_id: Optional[int]
    standort_id: Optional[int]
    current_appointment_date: Optional[date]

    check_interval_seconds: int

    scraper_mode: str  # "auto" | "http" | "browser"
    headless: bool

    request_timeout_seconds: int
    max_retries: int
    retry_backoff_base_seconds: float

    log_level: str
    log_file: Path

    state_file: Path


def load_config(env_file: str = ".env") -> Config:
    """Liest die Konfiguration ein und validiert sie.

    Raises:
        ConfigError: wenn Pflichtfelder fehlen oder Werte ungültig sind.
    """
    load_dotenv(env_file, override=False)

    bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    missing = [
        name
        for name, value in (
            ("TELEGRAM_BOT_TOKEN", bot_token),
            ("TELEGRAM_CHAT_ID", chat_id),
        )
        if not value
    ]
    if missing:
        raise ConfigError(
            "Folgende Pflichtwerte fehlen in der .env-Datei: "
            + ", ".join(missing)
            + ". Siehe .env.example für eine Vorlage."
        )

    scraper_mode = os.getenv("SCRAPER_MODE", "auto").strip().lower()
    if scraper_mode not in {"auto", "http", "browser"}:
        raise ConfigError(
            f"SCRAPER_MODE='{scraper_mode}' ungültig. Erlaubt: auto, http, browser."
        )

    interval = _get_int("CHECK_INTERVAL_SECONDS", RECOMMENDED_MAX_INTERVAL_SECONDS)
    if interval < MIN_CHECK_INTERVAL_SECONDS:
        raise ConfigError(
            f"CHECK_INTERVAL_SECONDS={interval} ist zu niedrig. "
            f"Minimum sind {MIN_CHECK_INTERVAL_SECONDS}s, um die LBV-Website "
            "nicht unnötig zu belasten."
        )

    log_level = os.getenv("LOG_LEVEL", "INFO").strip().upper()

    return Config(
        telegram_bot_token=bot_token,
        telegram_chat_id=chat_id,
        service_name=os.getenv("LBV_SERVICE_NAME", "LBV-Termin").strip(),
        start_url=os.getenv(
            "LBV_START_URL", "https://www.lbv-termine.de/frontend/index.php"
        ).strip(),
        kategorie_id=_get_optional_int("LBV_KATEGORIE_ID"),
        dienstleistung_id=_get_optional_int("LBV_DIENSTLEISTUNG_ID"),
        standort_id=_get_optional_int("LBV_STANDORT_ID"),
        current_appointment_date=_get_optional_date("LBV_CURRENT_APPOINTMENT_DATE"),
        check_interval_seconds=interval,
        scraper_mode=scraper_mode,
        headless=_get_bool("HEADLESS", True),
        request_timeout_seconds=_get_int("REQUEST_TIMEOUT_SECONDS", 30),
        max_retries=_get_int("MAX_RETRIES", 3),
        retry_backoff_base_seconds=float(
            os.getenv("RETRY_BACKOFF_BASE_SECONDS", "2").strip() or 2
        ),
        log_level=log_level,
        log_file=Path(os.getenv("LOG_FILE", "logs/lbv_monitor.log").strip()),
        state_file=Path(os.getenv("STATE_FILE", "data/last_seen.json").strip()),
    )
