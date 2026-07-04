"""Orchestriert das eigentliche Monitoring: Konfiguration laden, in einer
Endlosschleife die Website prüfen, bei neuen/früheren Terminen per Telegram
benachrichtigen, und dabei robust mit Fehlern umgehen (ein einzelner
fehlgeschlagener Durchlauf beendet das Skript NICHT, sondern wird geloggt
und beim nächsten Intervall erneut versucht)."""
from __future__ import annotations

import logging
import time

from .config import Config, load_config
from .logging_setup import setup_logging
from .models import Appointment
from .scraper.facade import AppointmentScraper
from .state_store import StateStore
from .telegram_notifier import TelegramNotifier

logger = logging.getLogger("lbv_monitor")


def _seed_baseline_if_needed(config: Config, store: StateStore) -> None:
    """Falls der Nutzer bereits einen Termin hat (LBV_CURRENT_APPOINTMENT_DATE)
    und noch kein Zustand gespeichert ist, wird dieser Termin als Basislinie
    gespeichert. So wird beim ersten Lauf nicht sofort für JEDEN gefundenen
    Termin benachrichtigt, sondern nur für einen, der tatsächlich FRÜHER
    liegt als der bereits vorhandene."""
    if config.current_appointment_date is None:
        return
    if store.load() is not None:
        return
    baseline = Appointment(
        service=config.service_name,
        appointment_date=config.current_appointment_date,
        time=None,
        location=None,
        url=config.start_url,
    )
    store.save(baseline)
    logger.info(
        "Basislinie gesetzt: bereits vorhandener Termin am %s. "
        "Es wird nur bei früheren Terminen benachrichtigt.",
        baseline.appointment_date.isoformat(),
    )


def run_single_check(
    config: Config,
    scraper: AppointmentScraper,
    notifier: TelegramNotifier,
    store: StateStore,
) -> None:
    """Führt genau eine Prüfung durch. Wird von der Endlosschleife aufgerufen,
    kann aber auch isoliert (z.B. aus einem Cron-Job) verwendet werden."""
    appointments = scraper.fetch_appointments()

    if not appointments:
        logger.info("Keine freien Termine für '%s' gefunden.", config.service_name)
        return

    earliest = appointments[0]
    logger.info(
        "Frühester gefundener Termin: %s %s (von %d Kandidat(en)).",
        earliest.appointment_date.isoformat(),
        earliest.time or "",
        len(appointments),
    )

    if store.should_notify(earliest):
        notifier.send_appointment_alert(earliest)
        store.save(earliest)
        logger.info("Benachrichtigung gesendet und Zustand aktualisiert.")
    else:
        logger.debug("Termin bereits zuvor gemeldet - keine erneute Benachrichtigung.")


def run_forever(env_file: str = ".env") -> None:
    config = load_config(env_file)
    setup_logging(config.log_file, config.log_level)

    logger.info("=== LBV-Termin-Monitor gestartet ===")
    logger.info("Dienstleistung: %s", config.service_name)
    logger.info(
        "Prüfintervall: %ds | Scraper-Modus: %s | Headless: %s",
        config.check_interval_seconds,
        config.scraper_mode,
        config.headless,
    )

    scraper = AppointmentScraper(config)
    notifier = TelegramNotifier(
        config.telegram_bot_token,
        config.telegram_chat_id,
        timeout_seconds=config.request_timeout_seconds,
        max_retries=config.max_retries,
        backoff_base_seconds=config.retry_backoff_base_seconds,
    )
    store = StateStore(config.state_file)
    _seed_baseline_if_needed(config, store)

    while True:
        cycle_start = time.monotonic()
        try:
            run_single_check(config, scraper, notifier, store)
        except Exception:
            # Ein fehlgeschlagener Durchlauf (auch nach Ausschöpfen aller
            # Retries) soll den Dauerbetrieb nicht beenden. Der Fehler wird
            # vollständig geloggt, damit die Ursache nachvollziehbar bleibt.
            logger.exception(
                "Prüfung fehlgeschlagen. Nächster Versuch in %ds.",
                config.check_interval_seconds,
            )

        elapsed = time.monotonic() - cycle_start
        sleep_time = max(0.0, config.check_interval_seconds - elapsed)
        time.sleep(sleep_time)
